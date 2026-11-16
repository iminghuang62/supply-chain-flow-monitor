"""Verify the Q2 country view uses selected filters and keeps SQL values visible."""

import unittest
from decimal import Decimal
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from pipeline.scope import ROOT


class DashboardCountryViewTests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()

    def test_q2_table_filters_values_and_empty_state(self):
        options = {
            "ports": [{"port_code": "2704", "port_name": "Los Angeles"}],
            "hs2": [
                {"hs2_code": "29", "hs2_description": "Organic chemicals"},
                {"hs2_code": "84", "hs2_description": "Machinery"},
            ],
            "months": [
                {"report_year": 2025, "report_month": 1},
                {"report_year": 2025, "report_month": 2},
            ],
            "model_versions": [],
        }
        calls = []

        def query(query_id, params):
            calls.append((query_id, dict(params)))
            if query_id != "Q2" or params["hs2_code"] == "29":
                return []
            return [{
                "hs2_code": "84", "hs2_description": "Machinery",
                "top_country_name": "China", "top_country_code": "5700",
                "top_country_share_pct": Decimal("40.123000000000"),
                "top_country_value_usd": Decimal(40123),
                "total_import_value_usd": Decimal(100000),
                "observed_country_count": 3, "top_country_tie_count": 1,
            }]

        with (
            patch("dashboard.data_access.load_filter_options", return_value=options),
            patch("dashboard.data_access.run_saved_query", side_effect=query),
        ):
            app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.dataframe), 1)
            display = app.dataframe[0].value.iloc[0]
            self.assertEqual(display["top_country_share"], "40.12%")
            self.assertEqual(display["top_country_value_usd"], 40123)
            self.assertEqual(display["total_import_value_usd"], 100000)
            self.assertEqual(display["observed_countries"], 3)
            self.assertEqual(calls[-1], ("Q2", {
                "port_code": None, "hs2_code": None,
                "start_ym": 202501, "end_ym": 202502, "row_limit": 20,
            }))

            app.sidebar.selectbox[0].set_value("2704").run()
            app.sidebar.selectbox[2].set_value("2025-02").run()
            self.assertFalse(app.exception)
            self.assertEqual(calls[-1], ("Q2", {
                "port_code": "2704", "hs2_code": None,
                "start_ym": 202502, "end_ym": 202502, "row_limit": 20,
            }))

            app.sidebar.selectbox[1].set_value("29").run()
            self.assertFalse(app.exception)
            self.assertTrue(any("No positive-value HS2 groups" in item.value for item in app.info))
            self.assertEqual(calls[-1][1]["hs2_code"], "29")


if __name__ == "__main__":
    unittest.main()
