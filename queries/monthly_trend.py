"""Validate Phase 10.1 fact-versus-mart SQL and export one monthly trend.

Run in PowerShell: py -m queries.monthly_trend
"""

import argparse
import csv
import io
from datetime import datetime, timezone
import hashlib
import itertools
import json

from analytics.explore_monthly_mart import csv_bytes
from pipeline.date_range import month_range
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT, load_frozen_scope


FILES = {"mart": "queries/01_monthly_trend.sql", "facts": "queries/validation/01_monthly_trend_facts.sql"}
OUTPUT = ROOT / "reports/generated/phase10/step_1"


def execute_trend(connection, parameters, source):
    if source not in FILES:
        raise ValueError("Trend source must be facts or mart.")
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute((ROOT / FILES[source]).read_text(encoding="utf-8"), parameters)
        return cursor.fetchall()


def validate_parameters(scope, port, hs2, start, end):
    months = month_range(start, end)
    if port not in scope.ports or hs2 not in scope.hs2_codes or any(m not in scope.months for m in months):
        raise ValueError("Choose a frozen port, HS2 code and date range inside the project scope.")
    return {"port_code": port, "hs2_code": hs2, "start_ym": int(start.replace("-", "")), "end_ym": int(end.replace("-", ""))}


def assert_equal(facts, mart):
    if facts != mart:
        raise ValueError("Monthly trend differs between facts and mart; stop and reconcile before using the query.")
    keys = [(r["port_code"], r["hs2_code"], r["period"]) for r in mart]
    if len(set(keys)) != len(keys):
        raise ValueError("Trend query returned duplicate monthly groups.")


def run(*, port="2704", hs2="84", start=None, end=None):
    from dotenv import load_dotenv
    scope = load_frozen_scope()
    start, end = start or scope.start_month, end or scope.end_month
    selected_params = validate_parameters(scope, port, hs2, start, end)
    all_params = {"port_code": None, "hs2_code": None, "start_ym": int(scope.start_month.replace("-", "")),
                  "end_ym": int(scope.end_month.replace("-", ""))}
    load_dotenv(ROOT / ".env", override=False)
    c = connect_project_database()
    try:
        c.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
        facts, mart = execute_trend(c, all_params, "facts"), execute_trend(c, all_params, "mart")
        assert_equal(facts, mart)
        selected_facts = execute_trend(c, selected_params, "facts")
        selected = execute_trend(c, selected_params, "mart")
        assert_equal(selected_facts, selected)
    finally:
        c.rollback(); c.close()
    if not mart:
        raise ValueError("No monthly data available; validate Phase 8 before selecting the mart.")
    expected = set(itertools.product(scope.ports, scope.hs2_codes, scope.months))
    actual = {(r["port_code"],r["hs2_code"],r["period"]) for r in mart}
    if actual - expected:
        raise ValueError("Query population differs from frozen scope.")
    selected_missing = sorted(set(month_range(start,end)) - {r["period"] for r in selected})
    for name, rows in [("all_facts.csv",facts),("all_mart.csv",mart),("selected_trend.csv",selected)]:
        if rows:
            atomic_write(OUTPUT / name, csv_bytes(rows))
        else:
            stream=io.StringIO(newline='')
            csv.writer(stream).writerow(list(mart[0]))
            atomic_write(OUTPUT / name, stream.getvalue().encode())
    zero_rows = [r for r in mart if r["import_value_usd"] == 0]
    samples = {"first_selected_row": selected[0] if selected else None,
               "last_selected_row": selected[-1] if selected else None,
               "observed_zero_example": zero_rows[0] if zero_rows else None}
    # JSON preserves exact decimal values as strings, including a true zero.
    samples = json.loads(json.dumps(samples, default=str))
    meta = {"phase": "10.1", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "read_only": True, "scope_sha256": scope.sha256,
            "query_files": FILES, "query_sha256": {k:hashlib.sha256((ROOT/v).read_bytes()).hexdigest() for k,v in FILES.items()},
            "all_scope_parameters": all_params, "selected_parameters": selected_params,
            "compared_monthly_groups": len(mart), "mismatched_rows": 0, "missing_scope_groups": len(expected-actual),
            "observed_zero_groups": len(zero_rows), "selected_monthly_rows": len(selected),
            "selected_missing_months": selected_missing, "preferred_application_source": "port_commodity_monthly",
            "facts_output_sha256": hashlib.sha256(csv_bytes(facts)).hexdigest(),
            "mart_output_sha256": hashlib.sha256(csv_bytes(mart)).hexdigest(),
            "samples": samples, "phase10_8_documentation": "recorded for Q1; ongoing for later queries",
            "phase10_9_final_selection": "pending; validation companion is not a separate workload query"}
    atomic_write(ROOT / "reports/phase10_1_trend_results.json", json_bytes(meta))
    fixture_path = ROOT / "reports/phase10_query_test_results.json"
    fixture_note = "Disposable MySQL fixture checks have not been recorded yet."
    if fixture_path.exists():
        fixture = json.loads(fixture_path.read_bytes())
        if fixture["status"] == "pass":
            fixture_note = "Disposable MySQL fixture checks passed: missing months stay absent, reported zero remains observed, all-NULL weights remain NULL, and filtering/order agree between sources."
    body = ["# Phase 10.1: port-HS2 monthly trend", "", "**Complete: saved SQL, full fact-versus-mart comparison and source decision.**", "",
            "## Question, parameters and sources", "",
            "Question: how do monthly import values and individual shipping-weight measures change for a selected port and HS2 commodity? "
            "Parameters are port code, HS2 code and inclusive start/end months. SQL uses bound connector placeholders, not string interpolation. "
            "NULL port/HS2 parameters select all series for validation; the application runner requires a frozen selected port and commodity.", "",
            "- [Fact-based draft](../queries/validation/01_monthly_trend_facts.sql) joins `trade_flows` to ports, commodities and time periods, then groups countries into one port-HS2-month row.",
            "- [Preferred application query Q1](../queries/01_monthly_trend.sql) reads `port_commodity_monthly` and joins its three dimensions. No additional aggregation or country join is needed.", "",
            "Both filter the calendar using inclusive YYYYMM bounds and sort by port code, HS2 code, year and month. "
            "Output includes USD import value, separate kg weight totals, observed-country counts and non-NULL weight counts. "
            "No weight measures are added together; containerized vessel weight overlaps vessel weight. "
            "Missing months are absent rather than manufactured as zero. An observed import zero remains a returned row. "
            "SUM ignores NULL weights and stays NULL if every weight is missing; COUNT(weight) counts observed zeros.", "",
            "## Validation and checked example", "",
            f"Compared **{len(mart):,} monthly groups** from both sources in one consistent read-only snapshot: **zero mismatches** "
            "across keys, labels, all four measure totals and all four observation counts.", "",
            f"Frozen-scope gaps: {len(expected-actual)}. Observed zero-import groups: {len(zero_rows)}. "
            f"Selected port `{port}`, HS2 `{hs2}`, {start} through {end}: {len(selected)} observed monthly rows; missing months: {selected_missing}.", "",
            "[Committed parameters, SQL hashes and checked samples](phase10_1_trend_results.json) are available in the repository. "
            "Complete CSVs are local outputs, intentionally excluded from Git: `reports/generated/phase10/step_1/all_facts.csv`, "
            "`reports/generated/phase10/step_1/all_mart.csv`, and `reports/generated/phase10/step_1/selected_trend.csv`. "
            "Use the commands below with the restored validated database to regenerate them; a Git clone alone does not contain these CSVs.", "",
            fixture_note, "",
            "## Source decision and workload status", "",
            "Use the validated monthly mart for this monthly trend: its grain directly matches the application question and the full results equal aggregation of facts. "
            "Retain the fact query for reconciliation and use facts for country detail. This is a correctness/source-fit decision, not a measured performance claim; "
            "physical-design and timing experiments come later. Do not sum mart totals after joining them to country-level facts, which would repeat each total.", "",
            "The comments in each SQL file document parameters, tables, joins, filters, grouping, sorting, units and missing-versus-zero behavior as required by **10.8**. "
            "That documentation continues as each later query is written. **10.9 final selection remains pending** until the historical and model-result queries are ready. "
            "Q1 plus its validation alternative count as one candidate workload question.", "",
            "## Reproduce in PowerShell", "", "```powershell", "py -m queries.monthly_trend",
            f"py -m queries.monthly_trend --port-code {port} --hs2-code {hs2} --start-month {start} --end-month {end}", "```", "",
            "Run these from the project directory. The SQL files contain application bind placeholders; execute them through this Python command rather than pasting them directly into PowerShell or `mysql>`. "
            "The command only reads MySQL and writes local evidence files. It does not change facts, summaries, forecasts or scores.", ""]
    atomic_write(ROOT / "reports/phase10_1_trend_report.md", "\n".join(body).encode())
    print(f"Phase 10.1 PASS: {len(mart):,} fact/mart groups identical; {len(selected)} selected monthly rows; preferred source: validated mart.")
    return meta


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port-code", default="2704")
    parser.add_argument("--hs2-code", default="84")
    parser.add_argument("--start-month")
    parser.add_argument("--end-month")
    args=parser.parse_args()
    run(port=args.port_code,hs2=args.hs2_code,start=args.start_month,end=args.end_month)


if __name__ == "__main__":
    main()
