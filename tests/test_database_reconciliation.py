"""Reconciliation must detect equal-count corruption and preserve database state."""

import copy
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid

import mysql.connector

from pipeline import load_pilot as loader
from pipeline import reconcile_pilot as reconcile
from pipeline.mysql_connection import connect_project_database
import test_database_pilot as pilot_tests
from test_database_schema import execute_file

ROOT = Path(__file__).resolve().parents[1]


def synthetic_snapshot(scope, items):
    snapshot = {'server': {'database_name': 'test', 'version': '8.4.11'}, 'runs': [],
                'sources': [], 'staging': [], 'facts': [], 'quality': [], 'rejected': [],
                'global_table_counts': {}}
    runs, seen = [], set()
    source_id = 0
    for run_id, selected in [(1, items[:1]), (2, items)]:
        snapshot['runs'].append(dict(run_id=run_id,status='success',finished_at=datetime(2026,11,8),
            error_message=None,pipeline_name='phase4_pilot_load',scope_sha256=scope.sha256,scope_version=scope.scope_version))
        batches=[]
        for item in selected:
            source_id+=1
            batch,meta,records=item['batch'],item['metadata'],item['records']
            tokens=sorted({r['source_last_update'] for r in records if r['source_last_update'] is not None})
            snapshot['sources'].append(dict(source_file_id=source_id,run_id=run_id,file_path=item['raw_path'],
                payload_sha256=meta['payload_sha256'],endpoint=meta['endpoint'],retrieved_at=item['retrieved_at'],
                raw_row_count=len(records),http_status=200,request_parameters=json.dumps(meta['request']),
                source_last_update=tokens[0],response_size_bytes=None))
            inserted=unchanged=0
            for number,row in enumerate(records,1):
                key=tuple(row[k] for k in loader.KEY_FIELDS)
                snapshot['staging'].append(dict(source_row_number=number,run_id=run_id,source_file_id=source_id,
                    **{k:row[k] for k in (*loader.KEY_FIELDS,*loader.VALUE_FIELDS,'quality_flags')}))
                if key not in seen:
                    seen.add(key)
                    inserted+=1
                    snapshot['facts'].append(dict(report_year=int(batch.period[:4]),report_month=int(batch.period[5:]),
                        port_code=row['port_code'],country_code=row['country_code'],hs2_code=row['hs2_code'],
                        source_file_id=source_id,**{f:row[f] for f in loader.VALUE_FIELDS}))
                else:
                    unchanged+=1
            flags=sum(bool(r['quality_flags']) for r in records)
            details=dict(rows=len(records),staged=len(records),inserted=inserted,unchanged=unchanged,
                raw_json_file_bytes=item['raw_file_bytes'],http_response_bytes=None,source_last_update_tokens=tokens,
                quality_flags=sorted({f for r in records for f in r['quality_flags'].split(';') if f}))
            for rule in ['pilot_source_staging_facts','pilot_quality_flags']:
                snapshot['quality'].append(dict(run_id=run_id,source_file_id=source_id,rule_name=rule,
                    status='warning' if rule=='pilot_quality_flags' and flags else 'pass',
                    affected_rows=flags if rule=='pilot_quality_flags' else 0,details=json.dumps(details)))
            batches.append(dict(period=batch.period,port_code=batch.port_code,source_file_id=source_id,
                source_rows=len(records),staged_rows=len(records),inserted=inserted,unchanged=unchanged,
                excluded=0,rejected=0,status='committed'))
        runs.append(dict(run_id=run_id,status='success',batches=batches,
            totals={k:sum(b[k] for b in batches) for k in ['source_rows','staged_rows','inserted','unchanged','excluded','rejected']}))
    return {'load_runs':runs},snapshot


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        pilot_tests.fixture(self.root)
        self.scope,self.items,_=loader.prepare_pilot(self.root)
        self.checkpoint,self.snapshot=synthetic_snapshot(self.scope,self.items)

    def analyze(self):
        return reconcile.analyze(self.scope,self.items,self.checkpoint,self.snapshot,self.root)

    def test_complete_overlap_reconciles_without_requiring_new_source_reference(self):
        result=self.analyze()
        self.assertEqual(result['status'],'complete')
        self.assertEqual(result['main_run_totals']['inserted'],8)
        self.assertEqual(result['main_run_totals']['unchanged'],1)
        self.assertEqual(result['selected_run_audit_counts']['staging_rows'],10)
        self.assertEqual(self.snapshot['facts'][0]['source_file_id'],1)

    def test_equal_counts_do_not_hide_fact_value_or_null_zero_corruption(self):
        for field,value in [('general_import_value_usd',1),('air_shipping_weight_kg',0),('vessel_shipping_weight_kg',None)]:
            with self.subTest(field=field):
                original=self.snapshot['facts'][0][field]
                self.snapshot['facts'][0][field]=value
                result=self.analyze()
                self.assertEqual(result['status'],'failed')
                self.assertEqual(result['fact_checks']['measure_mismatches'],1)
                self.snapshot['facts'][0][field]=original

    def test_missing_unexpected_and_duplicate_keys_are_detected(self):
        first=self.snapshot['facts'].pop(0)
        self.assertEqual(self.analyze()['fact_checks']['missing_keys'],1)
        self.snapshot['facts'].append(first)
        self.snapshot['facts'].append(copy.deepcopy(first))
        self.assertEqual(self.analyze()['fact_checks']['duplicate_keys'],1)
        self.snapshot['facts'][-1]['hs2_code']='00'
        self.assertEqual(self.analyze()['fact_checks']['unexpected_keys'],1)

    def test_staging_corruption_and_wrong_run_reference_are_detected(self):
        self.snapshot['staging'][1]['air_shipping_weight_kg']=0
        self.snapshot['staging'][1]['run_id']=1
        result=self.analyze()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['selected_run_audit_counts']['cross_run_references'],1)

    def test_logged_and_quality_counters_cannot_override_observed_facts(self):
        self.checkpoint['load_runs'][1]['batches'][0]['inserted']=1
        self.snapshot['quality'][2]['details']='{}'
        self.assertEqual(self.analyze()['status'],'failed')

    def test_source_provenance_failed_status_and_rejections_require_explanation(self):
        self.snapshot['sources'][1]['payload_sha256']='wrong'
        self.snapshot['runs'][1]['status']='failed'
        self.snapshot['rejected'].append(dict(source_file_id=2,has_reason=True))
        result=self.analyze()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['selected_run_audit_counts']['rejected_rows'],1)


class ReconciliationDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.socket=os.getenv('SCFM_TEST_MYSQL_SOCKET')
        if not cls.socket or os.getenv('SCFM_TEST_MYSQL_ISOLATED')!='1':
            raise unittest.SkipTest('Use the isolated database runner.')

    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        pilot_tests.fixture(self.root)
        self.scope,self.items,self.digest=loader.prepare_pilot(self.root)
        self.database='scfm_reconcile_test_'+uuid.uuid4().hex
        self.admin=mysql.connector.connect(user='root',password='',unix_socket=self.socket)
        self.addCleanup(self.cleanup)
        with self.admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE {self.database}')
            cursor.execute(f'USE {self.database}')
            for path in sorted((ROOT/'database/Create').glob('*.sql')):
                execute_file(cursor,path)
            execute_file(cursor,ROOT/'database/Staging/01_create_stage_trade_flows.sql')
            cursor.execute("CREATE USER IF NOT EXISTS 'scfm_reconcile_reader'@'localhost' IDENTIFIED BY 'isolated-test-only'")
            cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON {self.database}.* TO 'scfm_reconcile_reader'@'localhost'")
        self.connection=connect_project_database(settings={'MYSQL_HOST':'127.0.0.1','MYSQL_DATABASE':self.database,
            'MYSQL_USER':'scfm_reconcile_reader','MYSQL_PASSWORD':'isolated-test-only'},unix_socket=self.socket)

    def cleanup(self):
        if hasattr(self,'connection'):
            self.connection.close()
        with self.admin.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS {self.database}')
        self.admin.close()

    def test_read_only_snapshot_roundtrip_leaves_all_database_rows_unchanged(self):
        first=loader.execute_load(self.connection,self.scope,self.items[:1],self.digest)
        second=loader.execute_load(self.connection,self.scope,self.items,self.digest)
        checkpoint={'load_runs':[first,second]}
        with self.admin.cursor() as cursor:
            cursor.execute(f"REVOKE INSERT, UPDATE ON {self.database}.* FROM 'scfm_reconcile_reader'@'localhost'")
        def all_rows():
            with self.admin.cursor() as cursor:
                result={}
                for table in ['pipeline_runs','source_files','stage_trade_flows','trade_flows','data_quality_results','rejected_records']:
                    cursor.execute(f'SELECT * FROM {table}')
                    result[table]=cursor.fetchall()
                self.admin.rollback()
                return result
        before=all_rows()
        snapshot=reconcile.read_snapshot(self.connection,[first['run_id'],second['run_id']],self.items)
        result=reconcile.analyze(self.scope,self.items,checkpoint,snapshot,self.root)
        self.assertEqual(result['status'],'complete')
        self.assertEqual(all_rows(),before)
        self.assertFalse(self.connection.in_transaction)
