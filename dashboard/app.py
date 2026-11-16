"""Small MySQL-backed Streamlit shell for Phase 12 filters."""

import mysql.connector
import streamlit as st

from dashboard.data_access import load_filter_options, run_saved_query


st.set_page_config(page_title="Supply Chain Flow Monitor", layout="wide")
st.title("Supply Chain Flow Monitor")


@st.cache_data(ttl=60)
def filter_options() -> dict[str, list[dict]]:
    """Keep database-driven choices fresh as new project data is loaded."""
    return load_filter_options()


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
