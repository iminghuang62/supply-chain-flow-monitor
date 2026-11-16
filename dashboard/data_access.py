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
