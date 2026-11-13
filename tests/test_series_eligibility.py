"""Sparse/short history, zeros and training-only eligibility regressions."""

import json
from pathlib import Path
import unittest

from analytics.series_eligibility import assess_series
from pipeline.date_range import month_range


class SeriesEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((Path(__file__).resolve().parents[1] / "config/phase9_evaluation_policy_v1.json").read_bytes())
        self.training = month_range("2019-01", "2024-12")
        self.holdout = month_range("2025-01", "2025-12")

    def assess(self, observed):
        return assess_series(observed, self.training, self.holdout, self.policy)

    def test_exactly_two_complete_cycles_qualifies_even_if_all_zero(self):
        observed = {m: 0 for m in self.training[-24:] + self.holdout}
        row = self.assess(observed)
        self.assertEqual(row["method_at_origin"], "seasonal_naive_12")
        self.assertEqual(row["consecutive_observed_training_months_at_origin"], 24)
        self.assertEqual(row["training_reported_zero_months"], 24)
        self.assertTrue(row["series_evaluation_eligible"])

    def test_short_or_gapped_history_uses_recent_value_fallback(self):
        observed = {m: 100 for m in self.training[-23:] + self.holdout}
        self.assertEqual(self.assess(observed)["method_at_origin"], "last_observed_naive")
        observed = {m: 100 for m in self.training + self.holdout}
        del observed["2024-11"]
        row = self.assess(observed)
        self.assertEqual(row["consecutive_observed_training_months_at_origin"], 1)
        self.assertEqual(row["method_at_origin"], "last_observed_naive")

    def test_no_history_or_stale_history_abstains(self):
        observed = {m: 100 for m in self.holdout}
        self.assertEqual(self.assess(observed)["method_reason"], "no_training_observations")
        observed["2024-09"] = 100
        self.assertEqual(self.assess(observed)["method_reason"], "training_history_too_stale")
        observed["2024-10"] = 0
        self.assertEqual(self.assess(observed)["method_at_origin"], "last_observed_naive")

    def test_early_missing_month_does_not_disqualify_complete_recent_cycles(self):
        observed = {m: 100 for m in self.training + self.holdout}
        del observed["2019-01"]
        self.assertEqual(self.assess(observed)["method_at_origin"], "seasonal_naive_12")

    def test_holdout_values_cannot_change_training_method(self):
        training = {m: 100 for m in self.training}
        first = self.assess({**training, **{m: 0 for m in self.holdout}})
        second = self.assess({**training, **{m: 10**23 for m in self.holdout}})
        self.assertEqual(first, second)

    def test_holdout_coverage_is_separate_from_training_eligibility(self):
        training = {m: 100 for m in self.training}
        short = self.assess({**training, **{m: 0 for m in self.holdout[:5]}})
        enough = self.assess({**training, **{m: 0 for m in self.holdout[:6]}})
        self.assertEqual(short["method_at_origin"], enough["method_at_origin"])
        self.assertTrue(short["primary_history_eligible"])
        self.assertFalse(short["series_evaluation_eligible"])
        self.assertEqual(short["potential_scoreable_observed_months"], 5)
        self.assertTrue(enough["series_evaluation_eligible"])


if __name__ == "__main__":
    unittest.main()
