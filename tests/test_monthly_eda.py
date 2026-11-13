"""Missing-data and descriptive-screen regressions; no database access."""

import math
import unittest

from analytics.explore_monthly_mart import series_notes, seasonality
from pipeline.date_range import month_range


class MonthlyEdaTests(unittest.TestCase):
    def test_missing_and_reported_zero_are_distinct(self):
        months = month_range("2020-01", "2021-12")
        values = [100] * 24
        values[0], values[1] = None, 0
        result = series_notes(months, values)
        self.assertEqual((result["observed_months"], result["missing_months"], result["zero_months"]), (23, 1, 1))
        self.assertEqual(result["missing_month_list"], "2020-01")
        self.assertIsNone(result["first_12_calendar_month_mean_usd"])
        self.assertEqual(result["lag12_observed_pairs"], 11)
        self.assertIsNone(result["lag12_log1p_correlation"])

    def test_constant_zero_series_has_no_seasonality_or_shift(self):
        months = month_range("2020-01", "2021-12")
        result = series_notes(months, [0] * 24)
        self.assertEqual(result["zero_months"], 24)
        self.assertIsNone(result["last_to_first_12_month_mean_ratio"])
        self.assertIsNone(result["lag12_log1p_correlation"])
        self.assertFalse(result["level_shift_review_flag"])
        self.assertEqual(seasonality(months, [0] * 24), [None] * 12)

    def test_level_shift_uses_complete_calendar_windows(self):
        months = month_range("2020-01", "2021-12")
        values = [100] * 12 + [400] * 12
        result = series_notes(months, values)
        self.assertEqual(result["largest_shift_month"], "2021-01")
        self.assertTrue(result["level_shift_review_flag"])
        self.assertAlmostEqual(result["largest_shift_geomean_plus_one_ratio"], 401 / 101)
        values[11] = None
        result = series_notes(months, values)
        self.assertFalse(result["level_shift_review_flag"])

    def test_seasonal_profile_removes_annual_level_and_excludes_incomplete_year(self):
        months = month_range("2020-01", "2022-12")
        values = list(range(1, 13)) + [10 * v for v in range(1, 13)] + [None] + [9999] * 11
        profile = seasonality(months, values)
        for i, value in enumerate(profile):
            self.assertTrue(math.isclose(value, (i + 1) / 6.5))


if __name__ == "__main__":
    unittest.main()
