"""MySQL-backed Streamlit filters and monthly trend view."""

import mysql.connector
import pandas as pd
import streamlit as st

from dashboard.data_access import load_filter_options, run_saved_query
from dashboard.trends import history_start_month, prepare_trend_rows


st.set_page_config(page_title="Supply Chain Flow Monitor", layout="wide")
st.title("Supply Chain Flow Monitor")


@st.cache_data(ttl=60)
def filter_options() -> dict[str, list[dict]]:
    """Keep database-driven choices fresh as new project data is loaded."""
    return load_filter_options()


@st.cache_data(ttl=60, max_entries=128)
def monthly_trend(port_code: str, hs2_code: str, start_month: str, end_month: str) -> list[dict]:
    """Cache the saved Q1 query by its actual bound filter values."""
    return run_saved_query(
        "Q1",
        {
            "port_code": port_code,
            "hs2_code": hs2_code,
            "start_ym": int(start_month.replace("-", "")),
            "end_ym": int(end_month.replace("-", "")),
        },
    )


try:
    options = filter_options()
except (mysql.connector.Error, ValueError):
    st.error("Cannot read the local MySQL database. Check that it is running and your private .env is configured.")
    st.stop()

if not options["ports"] or not options["hs2"] or not options["months"]:
    st.info("No selected trade facts are available in this local database yet.")
    st.stop()

port_names = {row["port_code"]: row["port_name"] for row in options["ports"]}
hs2_names = {row["hs2_code"]: row["hs2_description"] for row in options["hs2"]}
months = [f"{row['report_year']:04d}-{row['report_month']:02d}" for row in options["months"]]
model_versions = [row["model_version"] for row in options["model_versions"]]

st.sidebar.header("Filters")
port_code = st.sidebar.selectbox(
    "Port",
    [None, *port_names],
    format_func=lambda code: "All ports" if code is None else f"{code} — {port_names[code]}",
)
hs2_code = st.sidebar.selectbox(
    "HS2 commodity",
    [None, *hs2_names],
    format_func=lambda code: "All HS2 groups" if code is None else f"{code} — {hs2_names[code]}",
)
start_month = st.sidebar.selectbox("Start month", months)
end_month = st.sidebar.selectbox("End month", months, index=len(months) - 1)
model_version = st.sidebar.selectbox(
    "Model version",
    model_versions,
    index=None,
    placeholder="No model version selected" if model_versions else "No model results loaded",
    disabled=not model_versions,
)

if not model_versions:
    st.info("Forecast and anomaly results have not been loaded in this local database yet.")
else:
    st.caption(f"Selected model version: {model_version or 'none'}")

if start_month > end_month:
    st.warning("Start month must be no later than end month.")
    st.stop()

st.subheader("Monthly import trend")
if port_code is None or hs2_code is None:
    st.info("Select one port and one HS2 commodity to see its monthly trend.")
else:
    try:
        history_start = history_start_month(start_month, months[0])
        trend_rows = prepare_trend_rows(
            monthly_trend(port_code, hs2_code, history_start, end_month), start_month, end_month
        )
    except (mysql.connector.Error, ValueError):
        st.error("The monthly trend could not be read. Check the local monthly mart and try again.")
        st.stop()

    if not trend_rows:
        st.info("No monthly summaries match this selection. Refresh the local monthly mart if it has not been built.")
    else:
        frame = pd.DataFrame(trend_rows)
        chart = frame.set_index(pd.to_datetime(frame["period"] + "-01"))
        chart = chart.reindex(pd.date_range(chart.index.min(), chart.index.max(), freq="MS"))
        st.line_chart(chart["import_value_usd"].astype(float), x_label="Month", y_label="USD")

        weights = {
            "vessel_weight_kg": "Vessel",
            "air_weight_kg": "Air",
            "container_weight_kg": "Containerized vessel",
        }
        if frame[list(weights)].notna().any().any():
            st.caption("Shipping weights (kg). Each mode is separate; containerized vessel overlaps vessel.")
            weight_chart = chart[list(weights)].rename(columns=weights).astype(float)
            st.line_chart(weight_chart, x_label="Month", y_label="kg")
        else:
            st.info("No shipping weights are reported for these months.")

        display = frame[[
            "period", "import_value_usd", "mom_change_pct", "yoy_change_pct",
            "vessel_weight_kg", "air_weight_kg", "container_weight_kg",
            "observed_country_count", "vessel_weight_observed_count",
            "air_weight_observed_count", "container_weight_observed_count",
        ]].copy()
        for column in ("mom_change_pct", "yoy_change_pct"):
            display[column] = display[column].map(lambda value: "N/A" if value is None else f"{value:+.2f}%")
        st.dataframe(display, hide_index=True)
        st.caption(
            "MoM and YoY use the exact prior calendar month and year. "
            "N/A means the comparison month is missing or its import value is zero. "
            "Missing weights remain blank; reported zeros remain zero."
        )

st.subheader("Q2 query preview")
st.caption("The selected port, HS2 group, and month range are bound to the saved country-dependency query.")
try:
    rows = run_saved_query(
        "Q2",
        {
            "port_code": port_code,
            "hs2_code": hs2_code,
            "start_ym": int(start_month.replace("-", "")),
            "end_ym": int(end_month.replace("-", "")),
            "row_limit": 5,
        },
    )
except (mysql.connector.Error, ValueError):
    st.error("The selected query could not be read from local MySQL. Check the database and try again.")
    st.stop()

st.write(f"Q2 preview rows (maximum 5): {len(rows)}")
if rows:
    st.dataframe(rows, hide_index=True)
else:
    st.info("No Q2 rows match these filters.")
