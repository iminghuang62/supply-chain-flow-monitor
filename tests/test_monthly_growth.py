"""Calendar alignment, missing/zero and exact-dollar growth regressions."""

from decimal import Decimal
from types import SimpleNamespace
import unittest

from analytics.monthly_growth import change, growth_rows, previous_month
from pipeline.date_range import month_range


class MonthlyGrowthTests(unittest.TestCase):
    def source(self, port, period, value, summary_id=1):
        return {"port_code": port, "hs2_code": "84", "period": period,
                "import_value_usd": value, "summary_id": summary_id}

    def test_year_boundaries_and_yoy_calendar_alignment(self):
        self.assertEqual(previous_month("2020-01", 1), "2019-12")
        self.assertEqual(previous_month("2020-02", 12), "2019-02")
        scope = SimpleNamespace(ports=["2704"], hs2_codes=["84"], months=month_range("2019-01", "2020-01"))
        rows = growth_rows(scope, [self.source("2704", "2019-01", 100), self.source("2704", "2020-01", 125, 2)])
        self.assertEqual(rows[-1]["yoy_growth_pct"], Decimal(25))
        self.assertEqual(rows[-1]["yoy_base_summary_id"], 1)
        self.assertEqual(rows[-1]["mom_status"], "prior_missing")

    def test_missing_month_does_not_use_previous_available_row(self):
        scope = SimpleNamespace(ports=["2704"], hs2_codes=["84"], months=month_range("2019-01", "2019-03"))
        rows = growth_rows(scope, [self.source("2704", "2019-01", 100), self.source("2704", "2019-03", 150, 2)])
        self.assertEqual(rows[1]["mom_status"], "current_missing")
        self.assertIsNone(rows[1]["import_value_usd"])
        self.assertEqual(rows[2]["mom_base_period"], "2019-02")
        self.assertEqual(rows[2]["mom_status"], "prior_missing")
        self.assertIsNone(rows[2]["mom_growth_pct"])

    def test_reported_zero_and_zero_denominator_rules(self):
        self.assertEqual(change(0, 100, prior_in_scope=True), (-100, Decimal(-100), "ok"))
        self.assertEqual(change(100, 0, prior_in_scope=True), (100, None, "zero_denominator"))
        self.assertEqual(change(0, 0, prior_in_scope=True), (0, None, "zero_denominator"))
        self.assertEqual(change(None, 0, prior_in_scope=True), (None, None, "current_missing"))

    def test_outside_window_is_not_a_missing_or_zero_observation(self):
        self.assertEqual(change(0, None, prior_in_scope=False), (None, None, "prior_outside_scope"))
        self.assertEqual(change(0, None, prior_in_scope=True), (None, None, "prior_missing"))

    def test_growth_preserves_large_integer_deltas_and_rounds_percentages(self):
        self.assertEqual(change(10**23 + 1, 10**23, prior_in_scope=True), (1, Decimal(0), "ok"))
        self.assertEqual(change(4, 3, prior_in_scope=True)[1], Decimal("33.333333333333"))

    def test_series_are_kept_separate_and_duplicates_rejected(self):
        scope = SimpleNamespace(ports=["2704", "3901"], hs2_codes=["84"], months=month_range("2019-01", "2019-02"))
        source = [self.source("2704", "2019-01", 100), self.source("3901", "2019-02", 200, 2)]
        rows = growth_rows(scope, source)
        self.assertTrue(all(row["mom_status"] != "ok" for row in rows))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            growth_rows(scope, source + source[:1])


if __name__ == "__main__":
    unittest.main()
