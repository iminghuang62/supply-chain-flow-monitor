"""Opt-in MySQL regressions, run by run_database_checks.py in a disposable server."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import unittest
import uuid

import mysql.connector

from pipeline.mysql_connection import connect_project_database, mysql_utc

ROOT = Path(__file__).resolve().parents[1]
SOCKET = os.getenv("SCFM_TEST_MYSQL_SOCKET")


def execute_file(cursor, path):
    """Execute the project's simple DDL files; ignore their production USE line."""
    content = re.sub(r"(?m)^\s*--.*$", "", path.read_text())
    for statement in content.split(";"):
        statement = statement.strip()
        if statement and not re.fullmatch(r"USE\s+supplychain", statement, re.IGNORECASE):
            cursor.execute(statement)
            if cursor.with_rows:
                cursor.fetchall()


def preflight_counts(cursor):
    content = re.sub(r"(?m)^\s*--.*$", "", (ROOT / "database/Migrations/001_phase3_preflight.sql").read_text())
    counts = {}
    for statement in content.split(";"):
        if statement.strip().upper().startswith("SELECT"):
            cursor.execute(statement)
            name, count = cursor.fetchone()
            counts[name] = count
    return counts


class SchemaChecks:
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not SOCKET or os.getenv("SCFM_TEST_MYSQL_ISOLATED") != "1":
            raise unittest.SkipTest("Run tests/run_database_checks.py for isolated MySQL checks.")
        cls.connection = mysql.connector.connect(user="root", password="", unix_socket=SOCKET)
        cls.database = "scfm_schema_test_" + uuid.uuid4().hex
        cls.addClassCleanup(cls.close_database)
        cursor = cls.connection.cursor()
        cursor.execute(f"CREATE DATABASE {cls.database}")
        cursor.execute(f"USE {cls.database}")
        cursor.execute("SET SESSION time_zone='+00:00'")
        if cls.legacy:
            execute_file(cursor, ROOT / "tests/fixtures/phase3_v1.sql")
        else:
            for path in sorted((ROOT / "database/Create").glob("*.sql")):
                execute_file(cursor, path)
        cursor.execute("INSERT INTO ports (port_code,port_name) VALUES ('2704','Test port')")
        cursor.execute("INSERT INTO countries (country_code,country_name) VALUES ('5700','Test country')")
        cursor.execute("INSERT INTO commodities (hs2_code,hs2_description) VALUES ('84','Test commodity')")
        cursor.execute("INSERT INTO time_periods (report_year,report_month) VALUES (2019,1)")
        for _ in range(2):
            cursor.execute("INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256) VALUES ('test','v1',%s)", ("0" * 64,))
        cursor.execute("""INSERT INTO source_files
            (run_id,file_path,endpoint,request_parameters,retrieved_at,payload_sha256,response_size_bytes,http_status,raw_row_count)
            VALUES (1,'fixture.json','test-only','{}',UTC_TIMESTAMP(6),%s,1,200,1)""", ("0" * 64,))
        cursor.execute("""INSERT INTO trade_flows
            (port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd)
            VALUES (1,1,1,1,1,100)""")
        cursor.execute("""INSERT INTO port_commodity_monthly
            (port_id,commodity_id,period_id,total_general_import_value,observed_country_count,
             vessel_weight_observed_count,air_weight_observed_count,container_weight_observed_count)
            VALUES (1,1,1,100,1,0,0,0)""")
        cursor.execute("INSERT INTO flow_forecasts (summary_id,model_version,predicted_value) VALUES (1,'test-v1',100)")
        cursor.execute("""INSERT INTO flow_anomalies
            (forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly)
            VALUES (1,100,0,0,'normal',0)""")
        cursor.execute("INSERT INTO data_quality_results (run_id,source_file_id,rule_name,status) VALUES (1,1,'test','pass')")
        cursor.execute("INSERT INTO rejected_records (source_file_id,raw_record,rejection_reason) VALUES (1,'{}','fixture only')")
        cls.connection.commit()
        cls.before = cls.snapshot(cursor)
        if cls.legacy:
            execute_file(cursor, ROOT / "database/Migrations/001_phase3_integrity.sql")
        cls.after = cls.snapshot(cursor)
        cursor.execute("CREATE USER IF NOT EXISTS 'scfm_fixture_writer'@'localhost' IDENTIFIED BY 'isolated-test-only'")
        cursor.execute(f"GRANT SELECT, INSERT ON {cls.database}.* TO 'scfm_fixture_writer'@'localhost'")
        cursor.close()

    @classmethod
    def snapshot(cls, cursor):
        result = {}
        for table in ("pipeline_runs", "source_files", "trade_flows", "port_commodity_monthly",
                      "flow_forecasts", "flow_anomalies", "data_quality_results", "rejected_records"):
            cursor.execute(f"SELECT * FROM {table}")
            result[table] = cursor.fetchall()
        return result

    @classmethod
    def close_database(cls):
        try:
            cls.connection.rollback()
            with cls.connection.cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS {cls.database}")
        finally:
            cls.connection.close()

    def setUp(self):
        self.cursor = self.connection.cursor()

    def tearDown(self):
        self.connection.rollback()
        self.cursor.execute("SET SESSION time_zone='+00:00'")
        self.cursor.close()

    def reject(self, sql, params=(), errno=3819):
        with self.assertRaises(mysql.connector.Error) as error:
            self.cursor.execute(sql, params)
        self.assertEqual(error.exception.errno, errno)

    def test_exactly_twelve_permanent_tables(self):
        self.cursor.execute("SHOW TABLES")
        self.assertEqual(len(self.cursor.fetchall()), 12)

    def test_existing_rows_survive_upgrade_unchanged(self):
        self.assertEqual(self.before, self.after)

    def test_preflight_reports_no_inconsistencies(self):
        self.assertEqual(preflight_counts(self.cursor), {
            "monthly_weight_observations": 0, "quality_source_run": 0, "anomaly_residual_direction": 0,
        })

    def test_missing_zero_and_known_weight_totals_are_consistent(self):
        for count, total in (
            ("vessel_weight_observed_count", "total_vessel_shipping_weight_kg"),
            ("air_weight_observed_count", "total_air_shipping_weight_kg"),
            ("container_weight_observed_count", "total_containerized_vessel_shipping_weight_kg"),
        ):
            for observed, value in ((0, 0), (0, 100), (1, None)):
                with self.subTest(column=count, observed=observed, value=value):
                    self.reject(f"UPDATE port_commodity_monthly SET {count}=%s,{total}=%s WHERE summary_id=1", (observed, value))
            for observed, value in ((0, None), (1, 0), (1, 100)):
                with self.subTest(column=count, observed=observed, value=value):
                    self.cursor.execute(f"UPDATE port_commodity_monthly SET {count}=%s,{total}=%s WHERE summary_id=1", (observed, value))

    def test_quality_source_run_must_match_on_insert_and_update(self):
        self.reject("INSERT INTO data_quality_results (run_id,source_file_id,rule_name,status) VALUES (2,1,'wrong-run','pass')", errno=1452)
        self.reject("UPDATE data_quality_results SET run_id=2 WHERE quality_result_id=1", errno=1452)
        self.reject("UPDATE source_files SET run_id=2 WHERE source_file_id=1", errno=1451)

    def test_run_wide_quality_checks_and_valid_source_checks_still_work(self):
        self.cursor.execute("INSERT INTO data_quality_results (run_id,source_file_id,rule_name,status) VALUES (2,NULL,'whole-run','pass')")
        self.cursor.execute("INSERT INTO data_quality_results (run_id,source_file_id,rule_name,status) VALUES (1,1,'same-run','pass')")
        self.reject("INSERT INTO data_quality_results (run_id,rule_name,status) VALUES (999999,'missing-run','pass')", errno=1452)

    def test_high_and_low_require_the_correct_residual_sign(self):
        for direction, residual in (("high", -1), ("high", 0), ("low", 1), ("low", 0)):
            with self.subTest(direction=direction, residual=residual):
                self.reject("UPDATE flow_anomalies SET direction=%s,is_anomaly=1,residual=%s WHERE anomaly_id=1", (direction, residual))
        for direction, residual in (("high", 1), ("low", -1)):
            self.cursor.execute("UPDATE flow_anomalies SET direction=%s,is_anomaly=1,residual=%s WHERE anomaly_id=1", (direction, residual))
        for residual in (-1, 0, 1):
            self.cursor.execute("UPDATE flow_anomalies SET direction='normal',is_anomaly=0,residual=%s WHERE anomaly_id=1", (residual,))

    def test_utc_defaults_ignore_the_client_timezone(self):
        self.cursor.execute("SET SESSION time_zone='-08:00'")
        for table, column in (("pipeline_runs", "started_at"), ("trade_flows", "loaded_at"),
                              ("port_commodity_monthly", "refreshed_at"), ("flow_forecasts", "scored_at"),
                              ("flow_anomalies", "scored_at"), ("data_quality_results", "checked_at"),
                              ("rejected_records", "rejected_at")):
            with self.subTest(table=table):
                self.cursor.execute(f"UPDATE {table} SET {column}=DEFAULT")
                self.cursor.execute(f"SELECT MAX(ABS(TIMESTAMPDIFF(SECOND,{column},UTC_TIMESTAMP(6)))) FROM {table}")
                self.assertLessEqual(self.cursor.fetchone()[0], 2)

    def test_connection_helper_and_aware_timestamp_round_trip(self):
        settings = {"MYSQL_HOST": "localhost", "MYSQL_DATABASE": self.database,
                    "MYSQL_USER": "scfm_fixture_writer", "MYSQL_PASSWORD": "isolated-test-only"}
        value = datetime(2026, 11, 7, 12, 30, 10, 123456, tzinfo=timezone(timedelta(hours=-8)))
        with connect_project_database(settings=settings, unix_socket=SOCKET) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT @@session.time_zone,@@autocommit")
                self.assertEqual(cursor.fetchone(), ("+00:00", 0))
                cursor.execute("INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256,started_at) VALUES ('timezone','v1',%s,%s)", ("0" * 64, mysql_utc(value)))
                cursor.execute("SELECT started_at FROM pipeline_runs WHERE run_id=%s", (cursor.lastrowid,))
                self.assertEqual(cursor.fetchone()[0], datetime(2026, 11, 7, 20, 30, 10, 123456))
            connection.rollback()

    def test_business_keys_negative_values_and_json_guards_remain(self):
        self.reject("INSERT INTO ports (port_code,port_name) VALUES ('2704','duplicate')", errno=1062)
        self.reject("INSERT INTO time_periods (report_year,report_month) VALUES (2019,13)")
        self.reject("INSERT INTO time_periods (report_year,report_month) VALUES (2019,1)", errno=1062)
        self.reject("UPDATE trade_flows SET source_file_id=999999 WHERE flow_id=1", errno=1452)
        for column in ("general_import_value_usd", "vessel_shipping_weight_kg", "air_shipping_weight_kg", "containerized_vessel_shipping_weight_kg"):
            with self.subTest(column=column):
                self.reject(f"UPDATE trade_flows SET {column}=-1 WHERE flow_id=1")
        self.reject("UPDATE source_files SET request_parameters='not-json' WHERE source_file_id=1", errno=3140)
        self.reject("UPDATE rejected_records SET raw_record='not-json' WHERE rejected_record_id=1", errno=3140)
        self.reject("INSERT INTO flow_forecasts (summary_id,model_version,predicted_value) VALUES (1,'test-v1',1)", errno=1062)
        self.reject("UPDATE flow_forecasts SET prediction_lower_bound=2,prediction_upper_bound=1 WHERE forecast_id=1")
        self.reject("INSERT INTO flow_anomalies (forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly) VALUES (1,100,0,0,'normal',0)", errno=1062)


class FreshSchemaTests(SchemaChecks, unittest.TestCase):
    legacy = False


class UpgradedSchemaTests(SchemaChecks, unittest.TestCase):
    legacy = True


@unittest.skipUnless(SOCKET and os.getenv("SCFM_TEST_MYSQL_ISOLATED") == "1", "Run the isolated database test runner.")
class LegacyPreflightTests(unittest.TestCase):
    def test_flags_legacy_errors_and_upgrade_succeeds_after_deliberate_correction(self):
        connection = mysql.connector.connect(user="root", password="", unix_socket=SOCKET)
        database = "scfm_schema_test_" + uuid.uuid4().hex
        cursor = connection.cursor()
        try:
            cursor.execute(f"CREATE DATABASE {database}")
            cursor.execute(f"USE {database}")
            execute_file(cursor, ROOT / "tests/fixtures/phase3_v1.sql")
            cursor.execute("INSERT INTO ports (port_code,port_name) VALUES ('2704','test')")
            cursor.execute("INSERT INTO commodities (hs2_code,hs2_description) VALUES ('84','test')")
            cursor.execute("INSERT INTO time_periods (report_year,report_month) VALUES (2019,1)")
            for _ in range(2):
                cursor.execute("INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256) VALUES ('test','v1',%s)", ("0" * 64,))
            cursor.execute("""INSERT INTO source_files
                (run_id,file_path,endpoint,request_parameters,retrieved_at,payload_sha256,response_size_bytes,http_status,raw_row_count)
                VALUES (1,'fixture','test','{}',UTC_TIMESTAMP(6),%s,1,200,1)""", ("0" * 64,))
            cursor.execute("""INSERT INTO port_commodity_monthly
                (port_id,commodity_id,period_id,total_general_import_value,observed_country_count,
                 vessel_weight_observed_count,air_weight_observed_count,container_weight_observed_count,total_vessel_shipping_weight_kg)
                VALUES (1,1,1,100,1,0,0,0,100)""")
            cursor.execute("INSERT INTO data_quality_results (run_id,source_file_id,rule_name,status) VALUES (2,1,'wrong-run','pass')")
            cursor.execute("INSERT INTO flow_forecasts (summary_id,model_version,predicted_value) VALUES (1,'test',100)")
            cursor.execute("""INSERT INTO flow_anomalies
                (forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly)
                VALUES (1,90,-10,1,'high',1)""")
            self.assertEqual(preflight_counts(cursor), {
                "monthly_weight_observations": 1, "quality_source_run": 1, "anomaly_residual_direction": 1,
            })
            # Fixture corrections use known source facts; production fixes require the same review.
            cursor.execute("UPDATE port_commodity_monthly SET total_vessel_shipping_weight_kg=NULL")
            cursor.execute("UPDATE data_quality_results SET run_id=1")
            cursor.execute("UPDATE flow_anomalies SET direction='low'")
            self.assertTrue(all(count == 0 for count in preflight_counts(cursor).values()))
            connection.commit()
            before = SchemaChecks.snapshot(cursor)
            execute_file(cursor, ROOT / "database/Migrations/001_phase3_integrity.sql")
            self.assertEqual(before, SchemaChecks.snapshot(cursor))
        finally:
            connection.rollback()
            cursor.execute(f"DROP DATABASE IF EXISTS {database}")
            cursor.close()
            connection.close()


if __name__ == "__main__":
    unittest.main()
