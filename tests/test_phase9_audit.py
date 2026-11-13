from decimal import Decimal
import unittest

from analytics.audit_analysis import verify_rows


class AuditTests(unittest.TestCase):
    def fixture(self):
        record = {"summary_id": 1, "model_version": "v1", "actual_value_snapshot": 100, "predicted_value": "90.00",
                  "residual": "10.00", "signed_score": "1.0", "direction": "normal", "is_anomaly": False}
        pair = {"summary_id": 1, "main": {"model_version": "v1", "prediction_lower_bound": "80", "prediction_upper_bound": "110"}}
        stored = {**record, "actual_value_snapshot": Decimal(100), "predicted_value": Decimal(90),
                  "residual": Decimal(10), "anomaly_score": 1., "current_actual": Decimal(101),
                  "prediction_lower_bound": Decimal(80), "prediction_upper_bound": Decimal(110),
                  "forecast_scored_at": "original", "anomaly_scored_at": "original"}
        return record, pair, stored

    def test_live_revision_is_reported_without_replacing_historical_actual(self):
        record, pair, stored = self.fixture()
        result = verify_rows([record], [pair], [stored])
        self.assertEqual(result[0]["historical_actual"], "100")
        self.assertEqual(result[0]["current_actual"], "101")

    def test_corrupted_historical_actual_cannot_pass_audit(self):
        record, pair, stored = self.fixture()
        stored["actual_value_snapshot"] = Decimal(101)
        with self.assertRaisesRegex(ValueError, "differs"):
            verify_rows([record], [pair], [stored])


if __name__ == "__main__":
    unittest.main()
