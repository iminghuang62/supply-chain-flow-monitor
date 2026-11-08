"""Offline input checks and opt-in disposable MySQL pilot transaction checks."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

import mysql.connector

from pipeline import extract_mvp as extract
from pipeline import load_pilot as loader
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import load_frozen_scope
from test_database_schema import execute_file

ROOT = Path(__file__).resolve().parents[1]


def fixture(root):
    scope = load_frozen_scope()
    entries = []
    for month in loader.PILOT_MONTHS:
        for port in loader.PILOT_PORTS:
            batch = extract.Batch(month, port, scope.hs2_codes)
            raw, meta, processed = extract.cache_paths(root, scope, batch)
            header = [*extract.FIELDS, "YEAR", "MONTH", "COMM_LVL", "SUMMARY_LVL"]
            values = {"PORT": port, "PORT_NAME": "Test port", "CTY_CODE": scope.country_codes[0],
                      "CTY_NAME": "Test country", "I_COMMODITY": scope.hs2_codes[0],
                      "I_COMMODITY_LDESC": "Test commodity", "GEN_VAL_MO": "12345678901234567890",
                      "VES_WGT_MO": "0", "AIR_WGT_MO": None, "CNT_WGT_MO": "0",
                      "LAST_UPDATE": "0", "YEAR": month[:4], "MONTH": month[5:],
                      "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"}
            payload = [header, [values[k] for k in header]]
            rows = extract.parse_payload(payload, scope, batch)
            extract.atomic_write(raw, extract.json_bytes(payload))
            metadata = {"scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                        "endpoint": extract.API_URL, "request": extract.request_params(scope, batch),
                        "http_status": 200, "retrieved_at_utc": "2026-11-08T01:00:00-08:00",
                        "payload_sha256": hashlib.sha256(raw.read_bytes()).hexdigest(), "row_count": 1}
            extract.atomic_write(meta, extract.json_bytes(metadata))
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=extract.OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
            extract.atomic_write(processed, output.getvalue().encode())
            entries.append({"period": month, "port_code": port, "request": metadata["request"],
                            "http_status": 200, "raw_rows": 1, "clean_rows": 1,
                            "files": {label: {"path": p.relative_to(root).as_posix(),
                                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "file_bytes": p.stat().st_size}
                                for label, p in zip(("raw_json", "metadata_json", "processed_csv"), (raw, meta, processed))}})
    manifest = {"status": "complete", "batch_count": 9, "scope_version": scope.scope_version,
                "scope_sha256": scope.sha256, "selected_hs2_codes": list(scope.hs2_codes),
                "selected_country_codes": list(scope.country_codes), "batches": entries, "total_clean_rows": 9}
    extract.atomic_write(root / "reports/phase4_extraction_results.json", extract.json_bytes(manifest))
    return manifest


class PilotInputTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = fixture(self.root)

    def test_preview_verifies_all_nine_without_database_or_credentials(self):
        with patch('dotenv.load_dotenv', side_effect=AssertionError('secret read')), patch.object(
            loader, 'connect_project_database', side_effect=AssertionError('database access')):
            loader.run(root=self.root, limit=1)
        scope, items, _ = loader.prepare_pilot(self.root)
        self.assertEqual(len(items), 9)
        self.assertEqual(items[0]['records'][0]['general_import_value_usd'], 12345678901234567890)
        self.assertIsNone(items[0]['records'][0]['air_shipping_weight_kg'])
        self.assertEqual(items[0]['retrieved_at'].hour, 9)

    def test_tampering_stops_before_connect(self):
        file = self.root / self.manifest['batches'][0]['files']['processed_csv']['path']
        file.write_bytes(file.read_bytes() + b'changed')
        with patch.object(loader, 'connect_project_database', side_effect=AssertionError('database access')):
            with self.assertRaisesRegex(ValueError, 'reviewed manifest'):
                loader.run(execute=True, root=self.root)

    def test_manifest_cannot_expand_or_repeat_batches(self):
        self.manifest['batches'][1] = self.manifest['batches'][0]
        path = self.root / 'reports/phase4_extraction_results.json'
        path.write_bytes(extract.json_bytes(self.manifest))
        with self.assertRaisesRegex(ValueError, 'exact nine'):
            loader.prepare_pilot(self.root)


class PilotDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.socket = os.getenv('SCFM_TEST_MYSQL_SOCKET')
        if not cls.socket or os.getenv('SCFM_TEST_MYSQL_ISOLATED') != '1':
            raise unittest.SkipTest('Use tests/run_database_checks.py for isolated MySQL checks.')

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        fixture(self.root)
        self.scope, self.items, self.digest = loader.prepare_pilot(self.root)
        self.database = 'scfm_pilot_test_' + uuid.uuid4().hex
        self.admin = mysql.connector.connect(user='root', password='', unix_socket=self.socket)
        self.addCleanup(self.cleanup)
        with self.admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE {self.database}')
            cursor.execute(f'USE {self.database}')
            for path in sorted((ROOT / 'database/Create').glob('*.sql')):
                execute_file(cursor, path)
            execute_file(cursor, ROOT / 'database/Staging/01_create_stage_trade_flows.sql')
            cursor.execute("CREATE USER IF NOT EXISTS 'scfm_pilot_writer'@'localhost' IDENTIFIED BY 'isolated-test-only'")
            cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON {self.database}.* TO 'scfm_pilot_writer'@'localhost'")
        self.connection = connect_project_database(settings={'MYSQL_HOST': '127.0.0.1', 'MYSQL_DATABASE': self.database,
            'MYSQL_USER': 'scfm_pilot_writer', 'MYSQL_PASSWORD': 'isolated-test-only'}, unix_socket=self.socket)

    def cleanup(self):
        if hasattr(self, 'connection'):
            self.connection.close()
        with self.admin.cursor() as cursor:
            cursor.execute(f'DROP DATABASE IF EXISTS {self.database}')
        self.admin.close()

    def count(self, table):
        with self.connection.cursor() as cursor:
            cursor.execute(f'SELECT COUNT(*) FROM {table}')
            value = cursor.fetchone()[0]
        self.connection.rollback()
        return value

    def test_load_uses_staging_preserves_precision_null_zero_and_utc(self):
        report = loader.execute_load(self.connection, self.scope, self.items, self.digest)
        self.assertEqual(report['status'], 'success')
        self.assertEqual(report['totals']['inserted'], 9)
        self.assertEqual(self.count('stage_trade_flows'), 9)
        with self.connection.cursor() as cursor:
            cursor.execute('SELECT general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg FROM trade_flows LIMIT 1')
            value, vessel, air = cursor.fetchone()
            self.assertEqual(value, 12345678901234567890)
            self.assertEqual(vessel, 0)
            self.assertIsNone(air)
            cursor.execute('SELECT retrieved_at,source_last_update,response_size_bytes FROM source_files LIMIT 1')
            retrieved, token, response_bytes = cursor.fetchone()
            self.assertEqual(retrieved.hour, 9)
            self.assertEqual(token, '0')
            self.assertIsNone(response_bytes)
            cursor.execute('SELECT COUNT(*) FROM data_quality_results q JOIN source_files s USING(source_file_id) WHERE q.run_id<>s.run_id')
            self.assertEqual(cursor.fetchone()[0], 0)
        self.connection.rollback()

    def test_failure_after_all_writes_rolls_back_entire_batch_and_keeps_failed_run(self):
        def fail():
            raise RuntimeError('private injected exception')
        report = loader.execute_load(self.connection, self.scope, self.items[:1], self.digest, failure_hook=fail)
        self.assertEqual(report['status'], 'failed')
        self.assertNotIn('private injected exception', json.dumps(report))
        for table in ['stage_trade_flows', 'source_files', 'ports', 'countries', 'commodities', 'time_periods', 'trade_flows', 'data_quality_results']:
            self.assertEqual(self.count(table), 0, table)
        with self.connection.cursor() as cursor:
            cursor.execute('SELECT status,finished_at,error_message FROM pipeline_runs')
            status, finished, error = cursor.fetchone()
            self.assertEqual(status, 'failed')
            self.assertIsNotNone(finished)
            self.assertNotIn('private injected exception', error)
        self.connection.rollback()

    def test_later_batch_failure_preserves_earlier_commits(self):
        calls = 0
        def fail_second():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError('injected')
        report = loader.execute_load(self.connection, self.scope, self.items[:2], self.digest, failure_hook=fail_second)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(len(report['batches']), 1)
        self.assertEqual(self.count('source_files'), 1)
        self.assertEqual(self.count('trade_flows'), 1)
        self.assertEqual(self.count('stage_trade_flows'), 1)

    def test_identical_reload_preserves_facts_and_conflict_stops_without_overwrite(self):
        first = loader.execute_load(self.connection, self.scope, self.items[:1], self.digest)
        second = loader.execute_load(self.connection, self.scope, self.items[:1], self.digest)
        self.assertEqual(second['totals']['inserted'], 0)
        self.assertEqual(second['totals']['unchanged'], 1)
        self.assertEqual(self.count('trade_flows'), 1)
        changed = dict(self.items[0], records=[dict(self.items[0]['records'][0], general_import_value_usd=1)])
        conflict = loader.execute_load(self.connection, self.scope, [changed], self.digest)
        self.assertEqual(conflict['status'], 'failed')
        self.assertEqual(self.count('source_files'), 2)
        self.assertEqual(self.count('stage_trade_flows'), 2)
        with self.connection.cursor() as cursor:
            cursor.execute('SELECT source_file_id,general_import_value_usd FROM trade_flows')
            source, value = cursor.fetchone()
            self.assertEqual(source, first['batches'][0]['source_file_id'])
            self.assertEqual(value, 12345678901234567890)
        self.connection.rollback()

    def test_migration_preserves_known_sizes_and_permits_unknown(self):
        loader.execute_load(self.connection, self.scope, self.items[:1], self.digest)
        with self.admin.cursor() as cursor:
            cursor.execute('UPDATE source_files SET response_size_bytes=99')
            cursor.execute('ALTER TABLE source_files MODIFY response_size_bytes BIGINT UNSIGNED NOT NULL')
            execute_file(cursor, ROOT / 'database/Migrations/002_allow_unknown_response_size.sql')
            cursor.execute('SELECT response_size_bytes FROM source_files')
            self.assertEqual(cursor.fetchone()[0], 99)
        report = loader.execute_load(self.connection, self.scope, self.items[1:2], self.digest)
        self.assertEqual(report['status'], 'success')

    def test_empty_database_guard_stops_before_existing_tables(self):
        with self.admin.cursor() as cursor:
            with self.assertRaises(mysql.connector.Error) as error:
                execute_file(cursor, ROOT / 'database/phase4_empty_guard.sql')
            self.assertEqual(error.exception.errno, 3819)
            cursor.execute('SHOW TABLES')
            self.assertEqual(len(cursor.fetchall()), 13)

    def test_empty_database_bootstrap_guard_allows_fresh_setup(self):
        empty = 'scfm_empty_test_' + uuid.uuid4().hex
        with self.admin.cursor() as cursor:
            cursor.execute(f'CREATE DATABASE {empty}')
            try:
                cursor.execute(f'USE {empty}')
                execute_file(cursor, ROOT / 'database/phase4_empty_guard.sql')
                for path in sorted((ROOT / 'database/Create').glob('*.sql')):
                    execute_file(cursor, path)
                execute_file(cursor, ROOT / 'database/Staging/01_create_stage_trade_flows.sql')
                cursor.execute('SHOW TABLES')
                self.assertEqual(len(cursor.fetchall()), 13)
            finally:
                cursor.execute(f'DROP DATABASE {empty}')
                cursor.execute(f'USE {self.database}')

    def test_reviewed_real_pilot_when_local_files_are_available(self):
        if not (ROOT / 'data/raw/mvp_v1/2019-01/2704_all_hs2.json').is_file():
            self.skipTest('Real pilot cache is local/ignored; synthetic transaction checks still run.')
        scope, items, digest = loader.prepare_pilot(ROOT)
        first = loader.execute_load(self.connection, scope, items[:1], digest)
        self.assertEqual(first['totals']['inserted'], 259)
        all_batches = loader.execute_load(self.connection, scope, items, digest)
        self.assertEqual(all_batches['status'], 'success')
        self.assertEqual(all_batches['totals']['inserted'], 1975)
        self.assertEqual(all_batches['totals']['unchanged'], 259)
        self.assertEqual(self.count('trade_flows'), 2234)
        with self.connection.cursor() as cursor:
            cursor.execute('''SELECT t.report_year,t.report_month,p.port_code,c.country_code,h.hs2_code,
                f.general_import_value_usd,f.vessel_shipping_weight_kg,f.air_shipping_weight_kg,
                f.containerized_vessel_shipping_weight_kg FROM trade_flows f
                JOIN ports p USING(port_id) JOIN countries c USING(country_id)
                JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)''')
            actual = {(f'{year:04d}-{month:02d}',port,country,hs2): tuple(values)
                      for year,month,port,country,hs2,*values in cursor.fetchall()}
        expected = {tuple(r[k] for k in loader.KEY_FIELDS): tuple(r[k] for k in loader.VALUE_FIELDS)
                    for item in items for r in item['records']}
        self.assertEqual(actual, expected)
        self.connection.rollback()
