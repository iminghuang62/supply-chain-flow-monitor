"""Opt-in Phase 7.2 transaction checks on a disposable MySQL database."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import uuid

import mysql.connector

from pipeline import load_full, run_full_load
from pipeline.mysql_connection import connect_project_database
from test_database_schema import execute_file
from test_full_loader import fixture

ROOT = Path(__file__).resolve().parents[1]


class FullLoaderDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.socket = os.getenv("SCFM_TEST_MYSQL_SOCKET")
        if not cls.socket or os.getenv("SCFM_TEST_MYSQL_ISOLATED") != "1":
            raise unittest.SkipTest("Run tests/run_database_checks.py for isolated MySQL checks.")

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.scope, self.approved, self.batch = fixture(self.root)
        self.item = load_full.prepare_batch(self.root, self.scope, self.approved, self.batch)
        self.rules = load_full.rules_for_batch(self.root, self.approved, self.batch)
        self.database = "scfm_full_test_" + uuid.uuid4().hex
        self.admin = mysql.connector.connect(user="root", password="", unix_socket=self.socket)
        self.addCleanup(self.cleanup)
        with self.admin.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE {self.database}")
            cursor.execute(f"USE {self.database}")
            for path in sorted((ROOT / "database/Create").glob("*.sql")):
                execute_file(cursor, path)
            execute_file(cursor, ROOT / "database/Staging/01_create_stage_trade_flows.sql")
            cursor.execute("CREATE USER IF NOT EXISTS 'scfm_pilot_writer'@'localhost' IDENTIFIED BY 'isolated-test-only'")
            cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON {self.database}.* TO 'scfm_pilot_writer'@'localhost'")
        self.connection = connect_project_database(settings={"MYSQL_HOST": "127.0.0.1",
            "MYSQL_DATABASE": self.database, "MYSQL_USER": "scfm_pilot_writer",
            "MYSQL_PASSWORD": "isolated-test-only"}, unix_socket=self.socket)

    def cleanup(self):
        if hasattr(self, "connection"):
            self.connection.close()
        with self.admin.cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS {self.database}")
        self.admin.close()

    def count(self, table):
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            value = cursor.fetchone()[0]
        self.connection.rollback()
        return value

    def test_commit_rollback_same_run_lineage_and_rejection_fixture(self):
        item_with_rejection = {**self.item, "batch": {**self.batch, "raw_rows": 2, "rejected_rows": 1}}
        first = load_full.execute_one(self.connection, self.scope, item_with_rejection, self.rules,
                                      [({"PORT": "bad"}, json.dumps({"source_row_number": 2,
                                                                      "reasons": ["invalid_port_code"]}))])
        self.assertEqual(first["run_status"], "success")
        self.assertEqual((first["inserted"], first["quality_results"], first["rejected"]), (1, 11, 1))
        for table, expected in (("pipeline_runs", 1), ("source_files", 1),
                                ("stage_trade_flows", 1), ("trade_flows", 1),
                                ("data_quality_results", 11), ("rejected_records", 1)):
            self.assertEqual(self.count(table), expected, table)
        with self.connection.cursor() as cursor:
            cursor.execute("""SELECT COUNT(*) FROM data_quality_results q JOIN source_files s
                ON q.source_file_id=s.source_file_id AND q.run_id=s.run_id""")
            self.assertEqual(cursor.fetchone()[0], 11)
            cursor.execute("SELECT raw_record,rejection_reason FROM rejected_records")
            raw, reason = cursor.fetchone()
            self.assertEqual(json.loads(raw), {"PORT": "bad"})
            self.assertEqual(json.loads(reason)["source_row_number"], 2)
        self.connection.rollback()
        def fail():
            raise RuntimeError("injected rollback")
        second = load_full.execute_one(self.connection, self.scope, self.item, self.rules, [], failure_hook=fail)
        self.assertEqual(second["run_status"], "failed")
        self.assertNotIn("injected rollback", json.dumps(second))
        for table, expected in (("source_files", 1), ("stage_trade_flows", 1),
                                ("trade_flows", 1), ("data_quality_results", 11),
                                ("rejected_records", 1)):
            self.assertEqual(self.count(table), expected, table)
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT status FROM pipeline_runs WHERE run_id=%s", (second["run_id"],))
            self.assertEqual(cursor.fetchone()[0], "failed")
        self.connection.rollback()

    def test_resume_requires_exact_staging_and_phase6_quality_results(self):
        first = load_full.execute_one(self.connection, self.scope, self.item, self.rules, [])
        self.assertEqual(first["run_status"], "success")
        candidate = {"batches": [self.batch]}
        indexed = {self.batch["batch_id"]: self.rules}
        done = run_full_load.completed_sources(self.connection, self.root, self.scope,
                                               self.approved, candidate, indexed)
        self.assertEqual(done[self.batch["files"]["raw_json"]["path"]]["source_file_id"],
                         first["source_file_id"])
        with self.connection.cursor() as cursor:
            cursor.execute("UPDATE stage_trade_flows SET general_import_value_usd=999 WHERE source_file_id=%s",
                           (first["source_file_id"],))
        self.connection.commit()
        with self.assertRaisesRegex(ValueError, "staging differs"):
            run_full_load.completed_sources(self.connection, self.root, self.scope,
                                            self.approved, candidate, indexed)


if __name__ == "__main__":
    unittest.main()
