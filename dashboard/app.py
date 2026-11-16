"""MySQL-backed Streamlit filters, monthly trends, and model results."""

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


@st.cache_data(ttl=60, max_entries=128)
def model_results(
    query_id: str,
    model_version: str,
    port_code: str | None,
    hs2_code: str | None,
    start_month: str,
    end_month: str,
    anomaly_month: str,
) -> list[dict]:
    """Read a bounded, version-specific Q6 or Q7 result from saved SQL."""
    params = {
        "model_version": model_version,
        "port_code": port_code,
        "hs2_code": hs2_code,
        "row_limit": 20,
    }
    if query_id == "Q6":
        params["selected_ym"] = int(anomaly_month.replace("-", ""))
    elif query_id == "Q7":
        params["start_ym"] = int(start_month.replace("-", ""))
        params["end_ym"] = int(end_month.replace("-", ""))
    else:
        raise ValueError(f"Unsupported model query: {query_id}")
    return run_saved_query(query_id, params)


@st.cache_data(ttl=60, max_entries=128)
def country_dependency(
    port_code: str | None, hs2_code: str | None, start_month: str, end_month: str
) -> list[dict]:
    """Read the selected population's top origin country per HS2 from Q2."""
    return run_saved_query(
        "Q2",
        {
            "port_code": port_code,
            "hs2_code": hs2_code,
            "start_ym": int(start_month.replace("-", "")),
            "end_ym": int(end_month.replace("-", "")),
            "row_limit": 20,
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

if model_versions:
    st.caption(f"Selected model version: {model_version or 'none'}")

if start_month > end_month:
    st.warning("Start month must be no later than end month.")
    st.stop()

anomaly_months = [month for month in months if start_month <= month <= end_month]
anomaly_month = st.sidebar.selectbox(
    "Anomaly month", anomaly_months, index=len(anomaly_months) - 1, disabled=not model_versions
)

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

st.subheader("Country dependency")
st.caption(
    "Q2 ranks each HS2 group's largest origin country by its share of observed import value "
    "within the selected ports, months, and frozen countries. USD totals and percentages "
    "cover this selected population, not all US imports."
)
try:
    country_rows = country_dependency(port_code, hs2_code, start_month, end_month)
except (mysql.connector.Error, ValueError):
    st.error("Country dependency could not be read from local MySQL. Check the database and try again.")
else:
    if country_rows:
        st.dataframe(
            [{
                "HS2": row["hs2_code"],
                "commodity": row["hs2_description"],
                "top_country": row["top_country_name"],
                "country_code": row["top_country_code"],
                "top_country_share": f"{row['top_country_share_pct']:.2f}%",
                "top_country_value_usd": row["top_country_value_usd"],
                "total_import_value_usd": row["total_import_value_usd"],
                "observed_countries": row["observed_country_count"],
                "top_country_ties": row["top_country_tie_count"],
            } for row in country_rows],
            hide_index=True,
        )
        st.caption(
            "One leading country per HS2; ties choose the lowest country code and are counted. "
            "Observed zeros remain in the country count. Groups with zero total value have no defined share."
        )
    else:
        st.info("No positive-value HS2 groups match the selected port, commodity, and months.")

st.subheader("Forecasts and anomalies")
if not model_versions:
    st.info("No Phase 9 forecast results are loaded in this local database.")
elif model_version is None:
    st.info("Select a model version to view its forecasts and anomalies.")
else:
    try:
        anomaly_rows = model_results(
            "Q6", model_version, port_code, hs2_code, start_month, end_month, anomaly_month
        )
        difference_rows = model_results(
            "Q7", model_version, port_code, hs2_code, start_month, end_month, anomaly_month
        )
    except (mysql.connector.Error, ValueError):
        st.error("Model results could not be read from local MySQL. Check the database and try again.")
        st.stop()

    st.markdown(f"**Q6 ranked anomalies · {anomaly_month}**")
    st.caption(
        "Flagged rows only, ranked by absolute anomaly score. Scores are signed, unitless "
        "training-error measures; predictions, actuals, and residuals are USD."
    )
    if anomaly_rows:
        st.dataframe(
            [{
                "period": row["period"], "port": row["port_code"], "HS2": row["hs2_code"],
                "model_version": row["model_version"], "direction": row["direction"],
                "anomaly_score": row["anomaly_score"],
                "predicted_usd": row["predicted_value"],
                "scored_actual_snapshot_usd": row["actual_value_snapshot"],
                "current_actual_usd": row["current_actual_usd"],
                "actual_revised": bool(row["actual_revised"]),
                "residual_usd": row["residual_usd"],
            } for row in anomaly_rows],
            hide_index=True,
        )
    else:
        st.info("No flagged anomalies match this model, month, port, and HS2 selection.")

    st.markdown(f"**Q7 largest actual-versus-forecast differences · {start_month} to {end_month}**")
    st.caption(
        "Ranked by absolute USD difference. A scored actual comes from the historical snapshot; "
        "an unscored forecast uses the current monthly mart. The revision flag compares the two actuals."
    )
    if difference_rows:
        st.dataframe(
            [{
                "period": row["period"], "port": row["port_code"], "HS2": row["hs2_code"],
                "model_version": row["model_version"], "actual_source": row["actual_source"],
                "actual_usd": row["actual_value_usd"],
                "current_actual_usd": row["current_actual_usd"],
                "actual_revised": bool(row["actual_revised"]),
                "predicted_usd": row["predicted_value"],
                "difference_usd": row["difference_usd"],
                "prediction_lower_bound_usd": row["prediction_lower_bound"],
                "prediction_upper_bound_usd": row["prediction_upper_bound"],
            } for row in difference_rows],
            hide_index=True,
        )
    else:
        st.info("No forecasts match this model, date range, port, and HS2 selection.")
