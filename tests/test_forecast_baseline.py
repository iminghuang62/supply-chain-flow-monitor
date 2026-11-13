"""Synthetic baseline and uncertainty checks; no project data or database."""

from decimal import Decimal
import json
from pathlib import Path
import unittest

from analytics.forecast_baseline import forecast_from_training, training_absolute_errors, empirical_quantile, money
from pipeline.date_range import month_range


ROOT = Path(__file__).resolve().parents[1]


class ForecastBaselineTests(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / "config/phase9_evaluation_policy_v1.json").read_bytes())
        self.spec = json.loads((ROOT / "config/phase9_baseline_model_v1.json").read_bytes())

    def predict(self, training, target="2025-01", reference=False):
        return forecast_from_training(training, target, self.policy, self.spec, reference=reference)

    def test_primary_uses_same_calendar_month_from_training_year(self):
        training = {m: 100 * (int(m[:4]) - 2022) + int(m[5:]) for m in month_range("2023-01", "2024-12")}
        result = self.predict(training)
        self.assertEqual(result["method"], "seasonal_naive_12")
        self.assertEqual(result["reference_period"], "2024-01")
        self.assertEqual(result["predicted_value"], Decimal("201.00"))
        self.assertEqual(result["calibration_pair_count"], 12)
        self.assertEqual(result["prediction_lower_bound"], Decimal("101.00"))
        self.assertEqual(result["prediction_upper_bound"], Decimal("301.00"))
        self.assertEqual(self.predict(training, "2025-12")["reference_period"], "2024-12")

    def test_future_values_and_out_of_horizon_targets_are_rejected(self):
        training = {m: 100 for m in month_range("2023-01", "2024-12")}
        with self.assertRaisesRegex(ValueError, "outside training"):
            self.predict({**training, "2025-01": 999999})
        with self.assertRaisesRegex(ValueError, "holdout horizon"):
            self.predict(training, "2026-01")

    def test_calibration_pairs_keep_calendar_gaps(self):
        training = {"2024-01": 10, "2024-03": 30, "2024-04": 35}
        self.assertEqual(training_absolute_errors(training, 1), [5])
        self.assertEqual(training_absolute_errors(training, 2), [20])

    def test_fallback_keeps_point_with_null_bounds_if_history_is_short(self):
        result = self.predict({"2024-12": 75})
        self.assertEqual(result["method"], "last_observed_naive")
        self.assertEqual(result["predicted_value"], Decimal("75.00"))
        self.assertIsNone(result["prediction_lower_bound"])
        self.assertIsNone(result["prediction_upper_bound"])
        self.assertEqual(result["interval_status"], "insufficient_training_pairs")
        self.assertEqual(self.predict({"2024-09": 75})["method"], "abstain")

    def test_fallback_calibration_includes_anchor_age(self):
        training = {m: i for i, m in enumerate(month_range("2023-09", "2024-11"))}
        result = self.predict(training)
        self.assertEqual(result["reference_period"], "2024-11")
        self.assertEqual(result["calibration_lag_months"], 2)
        self.assertEqual(result["calibration_pair_count"], 13)
        self.assertEqual(result["empirical_absolute_error_quantile_usd"], 2)

    def test_zero_width_bands_and_clipped_lower_bounds(self):
        training = {m: 0 for m in month_range("2023-01", "2024-12")}
        zero = self.predict(training)
        self.assertEqual((zero["predicted_value"], zero["prediction_lower_bound"], zero["prediction_upper_bound"]), (0, 0, 0))
        training.update({m: 100 for m in month_range("2023-01", "2023-12")})
        clipped = self.predict(training)
        self.assertEqual(clipped["prediction_lower_bound"], 0)
        self.assertEqual(clipped["prediction_upper_bound"], 100)

    def test_naive_reference_uses_latest_training_observation(self):
        training = {m: int(m[5:]) for m in month_range("2023-01", "2024-12")}
        main = self.predict(training)
        reference = self.predict(training, reference=True)
        self.assertEqual(main["predicted_value"], 1)
        self.assertEqual(reference["predicted_value"], 12)
        self.assertEqual(reference["reference_period"], "2024-12")
        self.assertEqual(reference["model_version_prefix"], self.spec["reference_model_version_prefix"])

    def test_nearest_rank_and_database_precision(self):
        self.assertEqual(empirical_quantile(list(range(1, 11)), "0.90"), 9)
        self.assertEqual(empirical_quantile(list(range(1, 13)), "0.90"), 11)
        self.assertEqual(money(Decimal("1.005")), Decimal("1.00"))
        with self.assertRaisesRegex(ValueError, "DECIMAL"):
            money(10**22)


if __name__ == "__main__":
    unittest.main()
