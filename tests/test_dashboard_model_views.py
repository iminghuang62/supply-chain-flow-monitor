"""Check Phase 12.4 filters and scored-snapshot display without writing to MySQL."""

import unittest
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from pipeline.scope import ROOT


OPTIONS = {
    "ports": [{"port_code": "2704", "port_name": "Los Angeles"}],
    "hs2": [{"hs2_code": "84", "hs2_description": "Machinery"}],
    "months": [
        {"report_year": 2025, "report_month": 1},
        {"report_year": 2025, "report_month": 2},
    ],
    "model_versions": [{"model_version": "fixture-v1"}, {"model_version": "fixture-v2"}],
}


class DashboardModelViewTests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()

    def test_version_filters_and_zero_snapshot_are_shown(self):
        calls = []

        def query(query_id, params):
            calls.append((query_id, dict(params)))
            if params.get("model_version") != "fixture-v1":
                return []
            if query_id == "Q6" and params["selected_ym"] == 202502:
                return [{
                    "period": "2025-02", "port_code": "2704", "hs2_code": "84",
                    "model_version": "fixture-v1", "direction": "low", "anomaly_score": -4,
                    "predicted_value": 100, "actual_value_snapshot": 0,
                    "current_actual_usd": 50, "actual_revised": 1, "residual_usd": -100,
                }]
            if query_id == "Q7":
                return [{
                    "period": "2025-02", "port_code": "2704", "hs2_code": "84",
                    "model_version": "fixture-v1", "actual_source": "scored_snapshot",
                    "actual_value_usd": 0, "current_actual_usd": 50, "actual_revised": 1,
                    "predicted_value": 100, "difference_usd": -100,
                    "prediction_lower_bound": 80, "prediction_upper_bound": 120,
                }]
            return []

        with (
            patch("dashboard.data_access.load_filter_options", return_value=OPTIONS),
            patch("dashboard.data_access.run_saved_query", side_effect=query),
        ):
            app = AppTest.from_file(str(ROOT / "dashboard/app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            self.assertFalse(any(query_id in ("Q6", "Q7") for query_id, _ in calls))

            app.sidebar.selectbox[0].set_value("2704").run()
            app.sidebar.selectbox[1].set_value("84").run()
            app.sidebar.selectbox[4].set_value("fixture-v1").run()
            self.assertFalse(app.exception)
            model_calls = [(query_id, params) for query_id, params in calls if query_id in ("Q6", "Q7")]
            self.assertEqual([query_id for query_id, _ in model_calls[-2:]], ["Q6", "Q7"])
            self.assertEqual(model_calls[-2][1], {
                "model_version": "fixture-v1", "port_code": "2704", "hs2_code": "84",
                "row_limit": 20, "selected_ym": 202502,
            })
            self.assertEqual(model_calls[-1][1], {
                "model_version": "fixture-v1", "port_code": "2704", "hs2_code": "84",
                "row_limit": 20, "start_ym": 202501, "end_ym": 202502,
            })
            anomaly = app.dataframe[0].value.iloc[0]
            forecast = app.dataframe[1].value.iloc[0]
            self.assertEqual(anomaly["scored_actual_snapshot_usd"], 0)
            self.assertEqual(anomaly["current_actual_usd"], 50)
            self.assertTrue(anomaly["actual_revised"])
            self.assertEqual(forecast["actual_usd"], 0)
            self.assertEqual(forecast["actual_source"], "scored_snapshot")
            self.assertEqual(forecast["difference_usd"], -100)

            app.sidebar.selectbox[5].set_value("2025-01").run()
            self.assertFalse(app.exception)
            self.assertTrue(any("No flagged anomalies" in item.value for item in app.info))
            self.assertEqual(
                [params["selected_ym"] for query_id, params in calls if query_id == "Q6"][-1],
                202501,
            )

            app.sidebar.selectbox[4].set_value("fixture-v2").run()
            self.assertFalse(app.exception)
            self.assertTrue(any("No flagged anomalies" in item.value for item in app.info))
            self.assertTrue(any("No forecasts match" in item.value for item in app.info))
            self.assertEqual([params["model_version"] for query_id, params in calls if query_id in ("Q6", "Q7")][-2:], ["fixture-v2"] * 2)


if __name__ == "__main__":
    unittest.main()
