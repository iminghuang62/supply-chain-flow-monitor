"""Opt-in real-MySQL mart tests; never connect to the project's database."""

import os
from pathlib import Path
import unittest
import uuid

import mysql.connector

from pipeline.refresh_monthly_mart import refresh, SNAPSHOT
from test_database_schema import execute_file


ROOT = Path(__file__).resolve().parents[1]


class MonthlyMartTests(unittest.TestCase):
    def setUp(self):
        if os.getenv("SCFM_MART_ISOLATED") != "1" or not os.getenv("SCFM_MART_TEST_PORT"):
            self.skipTest("Run tests/run_mart_checks.py against a disposable MySQL server.")
        self.connection = mysql.connector.connect(
            host="127.0.0.1", port=int(os.environ["SCFM_MART_TEST_PORT"]),
            user="root", password="", time_zone="+00:00", autocommit=False)
        self.database = "scfm_mart_test_" + uuid.uuid4().hex
        self.addCleanup(self.cleanup_database)
        with self.connection.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE {self.database}")
            cursor.execute(f"USE {self.database}")
            for table, column in (("ports", "port_id"), ("countries", "country_id"),
                                  ("commodities", "commodity_id"), ("time_periods", "period_id"),
                                  ("source_files", "source_file_id")):
                kind = "BIGINT" if table == "source_files" else "INT"
                cursor.execute(f"CREATE TABLE {table} ({column} {kind} UNSIGNED PRIMARY KEY) ENGINE=InnoDB")
                cursor.execute(f"INSERT INTO {table} VALUES (1), (2), (3)")
            execute_file(cursor, ROOT / "database/Create/07_create_trade_flows.sql")
            execute_file(cursor, ROOT / "database/Create/08_create_port_commodity_monthly.sql")
            execute_file(cursor, ROOT / "database/Create/09_create_flow_forecasts.sql")
            cursor.execute("""INSERT INTO trade_flows
                (port_id, country_id, commodity_id, period_id, source_file_id,
                 general_import_value_usd, vessel_shipping_weight_kg,
                 air_shipping_weight_kg, containerized_vessel_shipping_weight_kg)
                VALUES (1,1,1,1,1,100,NULL,NULL,NULL),
                       (1,2,1,1,1,200,0,NULL,NULL),
                       (1,1,1,2,1,30,5,NULL,0)""")
        self.connection.commit()

    def cleanup_database(self):
        self.connection.rollback()
        with self.connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS {self.database}")
        self.connection.close()

    def rows(self):
        with self.connection.cursor() as cursor:
            cursor.execute(SNAPSHOT)
            rows = cursor.fetchall()
        self.connection.rollback()
        return rows

    def execute(self, sql):
        with self.connection.cursor() as cursor:
            cursor.execute(sql)
        self.connection.commit()

    def test_build_distinguishes_null_from_reported_zero(self):
        result = refresh(self.connection)
        rows = self.rows()
        self.assertEqual((result["inserted"], result["updated"]), (2, 0))
        self.assertEqual(rows[0][4:12], (300, 0, None, None, 2, 1, 0, 0))
        self.assertEqual(rows[1][4:12], (30, 5, None, 0, 1, 1, 0, 1))

    def test_unchanged_rerun_preserves_every_column(self):
        refresh(self.connection)
        before = self.rows()
        result = refresh(self.connection)
        self.assertEqual((result["inserted"], result["updated"], result["unchanged"]), (0, 0, 2))
        self.assertEqual(self.rows(), before)
        self.assertEqual(result["fingerprint_before"], result["fingerprint_after"])

    def test_revised_fact_preserves_id_and_forecast_reference(self):
        refresh(self.connection)
        before = self.rows()
        self.execute(f"INSERT INTO flow_forecasts (summary_id,model_version,predicted_value) "
                     f"VALUES ({before[0][0]},'test-v1',300)")
        self.execute("""UPDATE trade_flows SET general_import_value_usd=207,
                     vessel_shipping_weight_kg=NULL, air_shipping_weight_kg=0
                     WHERE port_id=1 AND country_id=2 AND period_id=1""")
        result = refresh(self.connection)
        after = self.rows()
        self.assertEqual((result["inserted"], result["updated"]), (0, 1))
        self.assertEqual([r[0] for r in after], [r[0] for r in before])
        self.assertEqual(after[0][4:12], (307, None, 0, None, 2, 0, 1, 0))
        self.assertNotEqual(after[0][-1], before[0][-1])
        self.assertEqual(after[1], before[1])
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT summary_id FROM flow_forecasts")
            self.assertEqual(cursor.fetchone()[0], before[0][0])
        self.connection.rollback()

    def test_new_observed_group_inserts_without_replacing_existing_rows(self):
        refresh(self.connection)
        before = self.rows()
        self.execute("""INSERT INTO trade_flows
                     (port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd)
                     VALUES (2,1,1,1,1,75)""")
        result = refresh(self.connection)
        after = self.rows()
        self.assertEqual((result["inserted"], result["updated"]), (1, 0))
        self.assertEqual(after[:2], before)
        self.assertEqual(after[2][4:12], (75, None, None, None, 1, 0, 0, 0))

    def test_error_after_first_update_rolls_back_all_updates(self):
        refresh(self.connection)
        self.execute("ALTER TABLE port_commodity_monthly ADD CONSTRAINT test_max_value "
                     "CHECK (total_general_import_value <= 1000)")
        before = self.rows()
        self.execute("UPDATE trade_flows SET general_import_value_usd=101 WHERE period_id=1 AND country_id=1")
        self.execute("UPDATE trade_flows SET general_import_value_usd=2000 WHERE period_id=2")
        with self.assertRaises(mysql.connector.Error):
            refresh(self.connection)
        self.assertEqual(self.rows(), before)

    def test_disappeared_group_stops_without_deleting_summary(self):
        refresh(self.connection)
        before = self.rows()
        self.execute("DELETE FROM trade_flows WHERE period_id=2")
        with self.assertRaisesRegex(ValueError, "no remaining facts"):
            refresh(self.connection)
        self.assertEqual(self.rows(), before)


if __name__ == "__main__":
    unittest.main()
