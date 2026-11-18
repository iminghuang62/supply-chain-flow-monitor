"""Read the selected Phase 10 SQL workload for the Streamlit dashboard."""

from collections.abc import Mapping

from dotenv import load_dotenv

from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


_QUERY_FILES = {
    "Q1": ROOT / "queries" / "01_monthly_trend.sql",
    "Q2": ROOT / "queries" / "02_country_dependency.sql",
    "Q3": ROOT / "queries" / "03_yoy_declines.sql",
    "Q4": ROOT / "queries" / "04_persistent_declines.sql",
    "Q5": ROOT / "queries" / "05_port_diversification.sql",
    "Q6": ROOT / "queries" / "06_ranked_anomalies.sql",
    "Q7": ROOT / "queries" / "07_forecast_differences.sql",
}


def run_saved_query(query_id: str, params: Mapping[str, object]) -> list[dict]:
    """Execute one approved SELECT with bound values in a read-only snapshot.

    The project root .env is private. Existing process variables take precedence.
    The connection is opened per call and closed even when the query fails.
    """
    try:
        sql_file = _QUERY_FILES[query_id]
    except KeyError as exc:
        raise ValueError(f"Unknown dashboard query: {query_id}") from exc

    load_dotenv(ROOT / ".env", override=False)
    connection = connect_project_database()
    try:
        connection.start_transaction(
            isolation_level="REPEATABLE READ",
            consistent_snapshot=True,
            readonly=True,
        )
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(sql_file.read_text(encoding="utf-8"), dict(params))
            return cursor.fetchall()
    finally:
        try:
            if connection.in_transaction:
                connection.rollback()
        finally:
            connection.close()


def load_filter_options() -> dict[str, list[dict]]:
    """Read available trade filters and stored model versions from MySQL."""
    load_dotenv(ROOT / ".env", override=False)
    connection = connect_project_database()
    try:
        connection.start_transaction(
            isolation_level="REPEATABLE READ",
            consistent_snapshot=True,
            readonly=True,
        )
        queries = {
            "ports": """
                SELECT p.port_code, p.port_name FROM ports p
                WHERE EXISTS (SELECT 1 FROM trade_flows f WHERE f.port_id = p.port_id)
                ORDER BY p.port_code
            """,
            "hs2": """
                SELECT h.hs2_code, h.hs2_description FROM commodities h
                WHERE EXISTS (SELECT 1 FROM trade_flows f WHERE f.commodity_id = h.commodity_id)
                ORDER BY h.hs2_code
            """,
            "months": """
                SELECT t.report_year, t.report_month FROM time_periods t
                WHERE EXISTS (SELECT 1 FROM trade_flows f WHERE f.period_id = t.period_id)
                ORDER BY t.report_year, t.report_month
            """,
            "model_versions": """
                SELECT DISTINCT model_version FROM flow_forecasts ORDER BY model_version
            """,
        }
        with connection.cursor(dictionary=True) as cursor:
            options = {}
            for name, sql in queries.items():
                cursor.execute(sql)
                options[name] = cursor.fetchall()
            return options
    finally:
        try:
            if connection.in_transaction:
                connection.rollback()
        finally:
            connection.close()
