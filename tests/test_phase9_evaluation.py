from decimal import Decimal
import unittest

from analytics.evaluate_forecasts import metrics, evaluate


class EvaluationTests(unittest.TestCase):
    def row(self, identifier, actual, predicted):
        model = {"predicted_value": str(predicted), "prediction_lower_bound": "0", "prediction_upper_bound": "10", "horizon_months": 1}
        return {"summary_id": identifier, "actual_value_snapshot": actual, "port_code": "2704", "hs2_code": "84",
                "series_evaluation_eligible": True, "main": model, "reference": dict(model)}

    def test_known_errors_include_zero_actual(self):
        result = metrics([self.row(1, 0, 3), self.row(2, 8, 4)], "main")
        self.assertEqual(Decimal(result["mae_usd"]), Decimal("3.5"))
        self.assertAlmostEqual(float(result["rmse_usd"]), 12.5 ** .5)
        self.assertEqual(Decimal(result["bias_actual_minus_predicted_usd"]), Decimal("0.5"))
        self.assertEqual(result["interval_covered_observations"], 2)

    def test_ineligible_rows_are_excluded_symmetrically(self):
        rows = [self.row(1, 100, 0), self.row(2, 5, 5)]
        rows[0]["series_evaluation_eligible"] = False
        result, _, _ = evaluate(rows)
        self.assertEqual(result["paired_observations"], 1)
        self.assertEqual(Decimal(result["main"]["mae_usd"]), 0)
        self.assertIsNone(result["main_mae_improvement_pct"])

    def test_duplicate_actual_is_rejected_and_missing_bands_not_counted(self):
        row = self.row(1, 10, 12)
        row["main"]["prediction_lower_bound"] = None
        row["main"]["prediction_upper_bound"] = None
        self.assertEqual(metrics([row], "main")["interval_observations"], 0)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            evaluate([row, row])


if __name__ == "__main__":
    unittest.main()
