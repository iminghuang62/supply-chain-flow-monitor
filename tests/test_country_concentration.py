"""Concentration calculations, zero totals, ties and exact USD inputs."""

from decimal import Decimal
import unittest

from analytics.country_concentration import concentration


class CountryConcentrationTests(unittest.TestCase):
    def entries(self, values):
        return [{"country_code": f"{i+1:04d}", "country_name": f"Country {i+1}", "import_value_usd": value}
                for i, value in enumerate(values)]

    def test_equal_shares(self):
        result = concentration(self.entries([100] * 5))
        self.assertEqual(result["hhi_0_to_1"], Decimal("0.2"))
        self.assertEqual(result["hhi_0_to_10000"], Decimal(2000))
        self.assertEqual(result["effective_country_count"], Decimal(5))
        self.assertEqual(result["top_country_share_pct"], Decimal(20))
        self.assertEqual(result["top_three_share_pct"], Decimal(60))

    def test_single_country_and_observed_zero_are_distinct(self):
        result = concentration(self.entries([90, 0, 0]))
        self.assertEqual(result["observed_country_count"], 3)
        self.assertEqual(result["positive_value_country_count"], 1)
        self.assertEqual(result["reported_zero_country_count"], 2)
        self.assertEqual(result["hhi_0_to_1"], Decimal(1))
        self.assertEqual(result["top_three_share_pct"], Decimal(100))
        self.assertEqual(result["top_three_country_codes"], "0001")

    def test_unequal_shares_use_value_not_observation_counts(self):
        result = concentration(self.entries([90, 10, 0]))
        self.assertEqual(result["hhi_0_to_1"], Decimal("0.82"))
        self.assertEqual(result["top_country_share_pct"], Decimal(90))

    def test_zero_total_and_no_observations_are_undefined(self):
        for entries, status in [(self.entries([0, 0]), "zero_total"), ([], "no_observations")]:
            result = concentration(entries)
            self.assertEqual(result["concentration_status"], status)
            self.assertIsNone(result["hhi_0_to_1"])
            self.assertIsNone(result["top_country_code"])
            self.assertIsNone(result["top_three_share_pct"])

    def test_ties_are_counted_and_display_order_is_deterministic(self):
        entries = self.entries([50, 50, 0])
        result = concentration(list(reversed(entries)))
        self.assertEqual(result["top_country_tie_count"], 2)
        self.assertEqual(result["top_country_code"], "0001")

    def test_large_integer_amounts_and_invalid_inputs(self):
        result = concentration(self.entries([10**23, 10**23]))
        self.assertEqual(result["total_import_value_usd"], 2 * 10**23)
        self.assertEqual(result["hhi_0_to_1"], Decimal("0.5"))
        with self.assertRaisesRegex(ValueError, "nonnegative"):
            concentration(self.entries([-1, 2]))
        entries = self.entries([1])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            concentration(entries + entries)


if __name__ == "__main__":
    unittest.main()
