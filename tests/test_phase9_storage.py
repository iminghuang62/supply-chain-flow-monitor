"""Real-MySQL persistence regressions on a separate disposable server only."""

import os
import unittest
import uuid

import mysql.connector

from analytics.phase9_storage import store_forecasts, forecast_rows, store_anomalies, anomaly_rows
from test_database_schema import execute_file, ROOT


class Phase9StorageTests(unittest.TestCase):
    def setUp(self):
        if os.getenv("SCFM_MART_ISOLATED") != "1" or not os.getenv("SCFM_MART_TEST_PORT"):
            self.skipTest("Use tests/run_mart_checks.py --pattern test_phase9_storage.py.")
        self.c = mysql.connector.connect(host="127.0.0.1", port=int(os.environ["SCFM_MART_TEST_PORT"]),
                                         user="root", password="", time_zone="+00:00", autocommit=False)
        self.database = "scfm_phase9_test_" + uuid.uuid4().hex
        self.addCleanup(self.cleanup)
        with self.c.cursor() as cur:
            cur.execute(f"CREATE DATABASE {self.database}")
            cur.execute(f"USE {self.database}")
            for table, column in [("ports", "port_id"), ("commodities", "commodity_id"), ("time_periods", "period_id")]:
                cur.execute(f"CREATE TABLE {table} ({column} INT UNSIGNED PRIMARY KEY) ENGINE=InnoDB")
                cur.execute(f"INSERT INTO {table} VALUES (1),(2)")
            for name in ["08_create_port_commodity_monthly.sql", "09_create_flow_forecasts.sql", "10_create_flow_anomalies.sql"]:
                execute_file(cur, ROOT / "database/Create" / name)
            cur.execute("""INSERT INTO port_commodity_monthly
                (summary_id,port_id,commodity_id,period_id,total_general_import_value,observed_country_count,
                vessel_weight_observed_count,air_weight_observed_count,container_weight_observed_count)
                VALUES (1,1,1,1,100,1,0,0,0),(2,1,1,2,200,1,0,0,0)""")
        self.c.commit()
        self.expected = {1: 100, 2: 200}
        self.pairs = [self.pair(1, 100), self.pair(2, 200)]

    def cleanup(self):
        self.c.rollback()
        with self.c.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {self.database}")
        self.c.close()

    def pair(self, identifier, actual, predicted=None, version="test-v1"):
        return {"summary_id": identifier, "actual_value_snapshot": actual,
                "main": {"model_version": version, "predicted_value": str(actual if predicted is None else predicted),
                         "prediction_lower_bound": "0", "prediction_upper_bound": "300"}}

    def saved(self):
        result = forecast_rows(self.c)
        self.c.rollback()
        return result

    def test_forecast_repeat_preserves_ids_and_timestamps(self):
        first = store_forecasts(self.c, self.pairs, self.expected)
        before = self.saved()
        repeat = store_forecasts(self.c, self.pairs, self.expected)
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(repeat["inserted"], 0)
        self.assertEqual(self.saved(), before)

    def test_forecast_conflict_preserves_historical_values(self):
        store_forecasts(self.c, self.pairs, self.expected)
        before = self.saved()
        changed = [self.pair(1, 100, 99), self.pair(2, 200)]
        with self.assertRaisesRegex(ValueError, "conflicts"):
            store_forecasts(self.c, changed, self.expected)
        self.assertEqual(self.saved(), before)

    def test_revision_of_current_actual_stops_stale_analysis(self):
        with self.c.cursor() as cur:
            cur.execute("UPDATE port_commodity_monthly SET total_general_import_value=101 WHERE summary_id=1")
        self.c.commit()
        with self.assertRaisesRegex(ValueError, "Mart changed"):
            store_forecasts(self.c, self.pairs, self.expected)
        self.assertEqual(self.saved(), [])

    def test_new_model_version_coexists_and_database_error_rolls_back(self):
        store_forecasts(self.c, self.pairs, self.expected)
        new = [self.pair(1, 100, version="test-v2"), self.pair(2, 200, version="test-v2")]
        self.assertEqual(store_forecasts(self.c, new, self.expected)["inserted"], 2)
        before = self.saved()
        with self.c.cursor() as cur:
            cur.execute("ALTER TABLE flow_forecasts ADD CONSTRAINT test_max_prediction CHECK(predicted_value<=250)")
        new = [self.pair(1, 100, version="test-v3"), self.pair(2, 200, 299, "test-v3")]
        with self.assertRaises(mysql.connector.Error):
            store_forecasts(self.c, new, self.expected)
        self.assertEqual(self.saved(), before)

    def seed_scores(self, version="test-v1"):
        pairs = [self.pair(1, 100, 90, version), self.pair(2, 200, 210, version)]
        store_forecasts(self.c, pairs, self.expected)
        records = [{"summary_id": i, "model_version": version, "actual_value_snapshot": actual,
                    "predicted_value": str(predicted), "residual": str(actual-predicted),
                    "signed_score": str(actual-predicted), "direction": direction, "is_anomaly": True}
                   for i,actual,predicted,direction in [(1,100,90,"high"),(2,200,210,"low")]]
        return pairs, records

    def saved_anomalies(self):
        result = anomaly_rows(self.c)
        self.c.rollback()
        return result

    def test_anomaly_repeat_preserves_actual_snapshot_and_timestamps(self):
        pairs, records = self.seed_scores()
        first = store_anomalies(self.c, records, self.expected, pairs)
        before = self.saved_anomalies()
        repeat = store_anomalies(self.c, records, self.expected, pairs)
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(repeat["inserted"], 0)
        self.assertEqual(self.saved_anomalies(), before)

    def test_actual_revision_does_not_overwrite_historical_score(self):
        pairs, records = self.seed_scores()
        store_anomalies(self.c, records, self.expected, pairs)
        before = self.saved_anomalies()
        with self.c.cursor() as cur:
            cur.execute("UPDATE port_commodity_monthly SET total_general_import_value=101 WHERE summary_id=1")
        self.c.commit()
        updated = [dict(records[0], actual_value_snapshot=101, residual="11", signed_score="11"), records[1]]
        pairs[0]["actual_value_snapshot"] = 101
        with self.assertRaisesRegex(ValueError, "Historical score conflicts"):
            store_anomalies(self.c, updated, {1:101, 2:200}, pairs)
        self.assertEqual(self.saved_anomalies(), before)
        self.assertEqual(before[0][2], 100)

    def test_anomaly_direction_guard_and_transaction_rollback(self):
        pairs, records = self.seed_scores()
        bad = [dict(records[0], direction="low"), records[1]]
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            store_anomalies(self.c, bad, self.expected, pairs)
        self.assertEqual(self.saved_anomalies(), [])
        store_anomalies(self.c, records, self.expected, pairs)
        before = self.saved_anomalies()
        with self.c.cursor() as cur:
            cur.execute("ALTER TABLE flow_anomalies ADD CONSTRAINT test_old_forecasts CHECK(forecast_id<=2)")
        pairs2, records2 = self.seed_scores("test-v2")
        with self.assertRaises(mysql.connector.Error):
            store_anomalies(self.c, records2, self.expected, pairs2)
        self.assertEqual(self.saved_anomalies(), before)


if __name__ == "__main__":
    unittest.main()
