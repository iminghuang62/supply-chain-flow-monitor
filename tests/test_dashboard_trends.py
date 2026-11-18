"""Focused checks for the calendar and missing-value rules in Phase 12.3."""

import unittest
from decimal import Decimal

from dashboard.trends import history_start_month, prepare_trend_rows


def row(period, value, weight=None):
    return {"period": period, "import_value_usd": Decimal(value), "vessel_weight_kg": weight}


class MonthlyTrendTests(unittest.TestCase):
    def test_history_is_clipped_to_available_months(self):
        self.assertEqual(history_start_month("2025-01", "2019-01"), "2024-01")
        self.assertEqual(history_start_month("2019-06", "2019-01"), "2019-01")

    def test_exact_calendar_month_and_year_are_required(self):
        rows = [row("2023-01", "100"), row("2023-11", "50"), row("2024-01", "150")]
        result = prepare_trend_rows(rows, "2023-11", "2024-01")
        self.assertIsNone(result[1]["mom_change_pct"])  # December is missing, not November.
        self.assertEqual(result[1]["yoy_change_pct"], Decimal("50.00"))

    def test_zero_base_is_na_and_zero_current_is_minus_100(self):
        rows = [row("2024-01", "0"), row("2024-02", "25"), row("2025-02", "0")]
        result = prepare_trend_rows(rows, "2024-02", "2025-02")
        self.assertIsNone(result[0]["mom_change_pct"])
        self.assertEqual(result[1]["yoy_change_pct"], Decimal("-100.00"))

    def test_null_weight_and_reported_zero_stay_distinct(self):
        rows = [row("2025-01", "5", None), row("2025-02", "10", Decimal(0))]
        result = prepare_trend_rows(rows, "2025-01", "2025-02")
        self.assertIsNone(result[0]["vessel_weight_kg"])
        self.assertEqual(result[1]["vessel_weight_kg"], 0)
        self.assertEqual(result[1]["mom_change_pct"], Decimal("100.00"))


if __name__ == "__main__":
    unittest.main()
