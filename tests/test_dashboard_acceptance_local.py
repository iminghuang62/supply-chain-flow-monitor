"""Local Phase 12.6 acceptance cases that need no transferred Phase 9 data."""

import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import mysql.connector
import pandas as pd
import pyarrow as pa
import streamlit as st
from streamlit.testing.v1 import AppTest

from pipeline.scope import ROOT


APP = str(ROOT / "dashboard/app.py")


def options(months):
    return {
        "ports": [{"port_code": "2704", "port_name": "Los Angeles"}],
        "hs2": [{"hs2_code": "84", "hs2_description": "Machinery"}],
        "months": [{"report_year": year, "report_month": month} for year, month in months],
        "model_versions": [],
    }


def trend_row(period, value, vessel, air, container):
    return {
        "period": period,
        "import_value_usd": Decimal(value),
        "vessel_weight_kg": vessel,
        "air_weight_kg": air,
        "container_weight_kg": container,
        "observed_country_count": 1,
        "vessel_weight_observed_count": int(vessel is not None),
        "air_weight_observed_count": int(air is not None),
        "container_weight_observed_count": int(container is not None),
    }


class DashboardLocalAcceptanceTests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()

    def test_sparse_months_missing_weights_and_units(self):
        data = [
            trend_row("2024-03", "100", None, None, None),
            trend_row("2025-01", "0", None, Decimal(0), None),
            trend_row("2025-03", "200", Decimal(0), None, Decimal(0)),
        ]
        calls = []

        def query(query_id, params):
            calls.append((query_id, dict(params)))
            return data if query_id == "Q1" else []

        with (
            patch("dashboard.data_access.load_filter_options", return_value=options([
                (2024, 3), (2025, 1), (2025, 2), (2025, 3),
            ])),
            patch("dashboard.data_access.run_saved_query", side_effect=query),
        ):
            app = AppTest.from_file(APP, default_timeout=30).run()
            app.sidebar.selectbox[0].set_value("2704").run()
            app.sidebar.selectbox[1].set_value("84").run()
            app.sidebar.selectbox[2].set_value("2025-01").run()

        self.assertFalse(app.exception)
        q1_params = [params for query_id, params in calls if query_id == "Q1"][-1]
        self.assertEqual((q1_params["start_ym"], q1_params["end_ym"]), (202403, 202503))
        frame = next(item.value for item in app.dataframe if "mom_change_pct" in item.value.columns)
        self.assertEqual(frame["period"].tolist(), ["2025-01", "2025-03"])
        january, march = frame.iloc[0], frame.iloc[1]
        self.assertEqual(january["import_value_usd"], 0)
        self.assertEqual(january["mom_change_pct"], "N/A")
        self.assertTrue(pd.isna(january["vessel_weight_kg"]))
        self.assertEqual(january["air_weight_kg"], 0)
        self.assertEqual(march["mom_change_pct"], "N/A")  # No observed February.
        self.assertEqual(march["yoy_change_pct"], "+100.00%")
        self.assertEqual(march["vessel_weight_kg"], 0)
        self.assertTrue(pd.isna(march["air_weight_kg"]))

        charts = app.get("vega_lite_chart")
        self.assertEqual(len(charts), 2)
        titles = [
            {layer.get("encoding", {}).get("y", {}).get("title")
             for layer in json.loads(chart.proto.spec)["layer"]}
            for chart in charts
        ]
        self.assertIn("USD", titles[0])
        self.assertIn("kg", titles[1])
        value_points = pa.ipc.open_stream(charts[0].proto.datasets[0].data.data).read_all().to_pydict()
        self.assertEqual([date.strftime("%Y-%m") for date in value_points["index -- streamlit-generated"]],
                         ["2025-01", "2025-02", "2025-03"])
        self.assertEqual(value_points["import_value_usd"], [0.0, None, 200.0])
        self.assertTrue(any("containerized vessel overlaps vessel" in item.value
                            for item in app.caption))

    def test_empty_results_show_explanations(self):
        with (
            patch("dashboard.data_access.load_filter_options", return_value=options([(2025, 1)])),
            patch("dashboard.data_access.run_saved_query", return_value=[]),
        ):
            app = AppTest.from_file(APP, default_timeout=30).run()
            app.sidebar.selectbox[0].set_value("2704").run()
            app.sidebar.selectbox[1].set_value("84").run()
        self.assertFalse(app.exception)
        messages = [item.value for item in app.info]
        self.assertTrue(any("No monthly summaries match" in message for message in messages))
        self.assertTrue(any("No positive-value HS2 groups" in message for message in messages))
        self.assertTrue(any("No Phase 9 forecast results" in message for message in messages))

    def test_database_errors_are_clear_and_do_not_expose_details(self):
        marker = "private-password-marker"
        failure = mysql.connector.InterfaceError(marker)
        with patch("dashboard.data_access.load_filter_options", side_effect=failure):
            app = AppTest.from_file(APP, default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Cannot read the local MySQL database" in item.value for item in app.error))
        self.assertFalse(any(marker in item.value for item in app.error))

        st.cache_data.clear()
        with (
            patch("dashboard.data_access.load_filter_options", return_value=options([(2025, 1)])),
            patch("dashboard.data_access.run_saved_query", side_effect=failure),
        ):
            app = AppTest.from_file(APP, default_timeout=30).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Country dependency could not be read" in item.value for item in app.error))
        self.assertFalse(any(marker in item.value for item in app.error))


if __name__ == "__main__":
    unittest.main()
