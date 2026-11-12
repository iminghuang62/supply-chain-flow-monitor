"""Full reload comparison detects changed identities, timestamps, values and audits."""

import copy
from datetime import datetime
from decimal import Decimal
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

import mysql.connector

from pipeline import load_pilot as loader
from pipeline import verify_pilot_reload as verifier
from pipeline.mysql_connection import connect_project_database
import test_database_pilot as pilot_tests
from test_database_schema import execute_file

ROOT = Path(__file__).resolve().parents[1]


def snapshots():
    before = {'facts': [{'flow_id': 1, 'source_file_id': 1, 'loaded_at': datetime(2026, 11, 8, microsecond=123),
                         'general_import_value_usd': Decimal('12345678901234567890'), 'air_shipping_weight_kg': None}],
              'dimensions': {'ports': [{'port_id': 1, 'port_name': 'Test'}]},
              'runs': [{'run_id': 1}], 'sources': [{'source_file_id': 1, 'run_id': 1}],
              'staging': [{'stage_id': 1, 'run_id': 1}], 'quality': [], 'rejected': [],
              'global_table_counts': {'pipeline_runs': 1, 'source_files': 1, 'stage_trade_flows': 1,
                                      'trade_flows': 1, 'data_quality_results': 0, 'rejected_records': 0}}
    after = copy.deepcopy(before)
    after['runs'].append({'run_id': 2})
    after['sources'].extend({'source_file_id': i, 'run_id': 2} for i in range(2, 11))
    after['staging'].append({'stage_id': 2, 'run_id': 2})
    after['quality'].extend({'quality_result_id': i, 'run_id': 2} for i in range(1, 19))
    after['global_table_counts'].update(pipeline_runs=2,source_files=10,stage_trade_flows=2,data_quality_results=18)
    load = {'run_id': 2, 'status': 'success', 'batches': [{}] * 9, 'totals': {'inserted': 0, 'unchanged': 1}}
    return before, after, load


class ReloadComparisonTests(unittest.TestCase):
    def setUp(self):
        self.before, self.after, self.load = snapshots()

    def compare(self):
        return verifier.compare_snapshots(self.before,self.after,self.load,{'status':'complete'},1)

    def test_unchanged_facts_and_expected_audit_growth_pass(self):
        result = self.compare()
        self.assertEqual(result['status'],'complete')
        self.assertEqual(result['fact_fingerprint_before'],result['fact_fingerprint_after'])
        self.assertEqual(verifier.normalize(Decimal('12345678901234567890')),'12345678901234567890')

    def test_equal_counts_cannot_hide_changed_values_null_ids_or_timestamps(self):
        for field, value in [('flow_id',2),('source_file_id',2),('general_import_value_usd',Decimal(1)),
                             ('air_shipping_weight_kg',0),('loaded_at',datetime(2026,11,8,microsecond=124))]:
            with self.subTest(field=field):
                original=self.after['facts'][0][field]
                self.after['facts'][0][field]=value
                self.assertEqual(self.compare()['status'],'failed')
                self.after['facts'][0][field]=original

    def test_dimension_changes_prior_audit_changes_and_wrong_growth_fail(self):
        self.after['dimensions']['ports'][0]['port_name']='Changed'
        self.assertFalse(self.compare()['checks']['dimension_rows_and_ids_unchanged'])
        self.after['sources'][0]['run_id']=99
        self.assertFalse(self.compare()['checks']['prior_audit_rows_unchanged'])
        self.after['global_table_counts']['trade_flows']=2
        self.assertFalse(self.compare()['checks']['new_run_audit_growth_explained'])

    def test_inserted_or_failed_reload_cannot_pass(self):
        self.load['totals']['inserted']=1
        self.assertEqual(self.compare()['status'],'failed')
        self.load['status']='failed'
        self.assertFalse(self.compare()['checks']['successful_nine_batch_reload'])

    def test_preview_never_reads_credentials_or_connects(self):
        with patch.object(verifier,'prepare_pilot',return_value=(None,[{'records':[]}] * 9,'digest')), patch.object(
            verifier,'load_checkpoint',return_value=({},'checkpoint')), patch('dotenv.load_dotenv',side_effect=AssertionError('secret read')), patch.object(
            verifier,'connect_project_database',side_effect=AssertionError('database access')):
            verifier.run()


class ReloadDatabaseTests(unittest.TestCase):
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
        self.database='scfm_reload_test_'+uuid.uuid4().hex
        self.admin=mysql.connector.connect(user='root',password='',unix_socket=self.socket)
        self.addCleanup(self.cleanup)
        with self.admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE {self.database}')
            cursor.execute(f'USE {self.database}')
            for path in sorted((ROOT/'database/Create').glob('*.sql')):
                execute_file(cursor,path)
            execute_file(cursor,ROOT/'database/Staging/01_create_stage_trade_flows.sql')
            cursor.execute("CREATE USER IF NOT EXISTS 'scfm_reload_writer'@'localhost' IDENTIFIED BY 'isolated-test-only'")
            cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON {self.database}.* TO 'scfm_reload_writer'@'localhost'")
        self.connection=connect_project_database(settings={'MYSQL_HOST':'127.0.0.1','MYSQL_DATABASE':self.database,
            'MYSQL_USER':'scfm_reload_writer','MYSQL_PASSWORD':'isolated-test-only'},unix_socket=self.socket)

    def cleanup(self):
        if hasattr(self,'connection'):
            self.connection.close()
        with self.admin.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS {self.database}')
        self.admin.close()

    def test_full_nine_batch_reload_preserves_exact_fact_snapshot_and_audits_new_run(self):
        first=loader.execute_load(self.connection,self.scope,self.items[:1],self.digest)
        second=loader.execute_load(self.connection,self.scope,self.items,self.digest)
        result=verifier.execute_verification(self.connection,self.scope,self.items,self.digest,
                                             {'load_runs':[first,second]},self.root)
        self.assertEqual(result['status'],'complete')
        self.assertEqual(result['reload_run']['totals']['inserted'],0)
        self.assertEqual(result['reload_run']['totals']['unchanged'],9)
        self.assertEqual(result['fact_fingerprint_before'],result['fact_fingerprint_after'])
        self.assertEqual(result['observed_audit_increase']['stage_trade_flows'],9)
        self.assertEqual(result['observed_audit_increase']['source_files'],9)
        self.assertEqual(result['post_reload_reconciliation_differences'],0)
        self.assertTrue((self.root/result['files']['before_snapshot']['path']).is_file())
