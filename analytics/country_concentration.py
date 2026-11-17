"""Phase 9.3: observed origin-country shares within the frozen trade population.

Run: py -m analytics.country_concentration
Reads trade_flows and reconciles its groups with the mart in one read-only snapshot.
"""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
from pathlib import Path
from statistics import median

from analytics.explore_monthly_mart import csv_bytes
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT, load_frozen_scope


OUTPUT = Path("reports/generated/phase9/step_3")


def ratio(numerator, denominator, multiplier=1):
    with localcontext() as context:
        context.prec = 65
        return (Decimal(numerator) * multiplier / Decimal(denominator)).quantize(Decimal("0.000000000001"))


def concentration(entries):
    """HHI = sum(country USD squared) / total USD squared, on a 0-1 scale.

    Entries are observed countries only. Unobserved countries are never supplied
    as zero-valued observations. A zero total has no defined country shares.
    """
    seen = set()
    for row in entries:
        if row["country_code"] in seen:
            raise ValueError("Duplicate country in a concentration group.")
        seen.add(row["country_code"])
        if not isinstance(row["import_value_usd"], int) or row["import_value_usd"] < 0:
            raise ValueError("Country values must be nonnegative integer USD amounts.")
    ranked = sorted(entries, key=lambda row: (-row["import_value_usd"], row["country_code"]))
    positive = [row for row in ranked if row["import_value_usd"] > 0]
    total = sum(row["import_value_usd"] for row in ranked)
    result = {"total_import_value_usd": total, "observed_country_count": len(ranked),
              "positive_value_country_count": len(positive),
              "reported_zero_country_count": len(ranked) - len(positive),
              "concentration_status": "ok" if total else "zero_total" if ranked else "no_observations",
              "top_country_code": None, "top_country_name": None, "top_country_tie_count": None,
              "top_country_share_pct": None, "top_three_country_codes": None,
              "top_three_share_pct": None, "hhi_0_to_1": None,
              "hhi_0_to_10000": None, "effective_country_count": None}
    if total:
        top = positive[0]
        sum_squares = sum(row["import_value_usd"] ** 2 for row in positive)
        result.update({"top_country_code": top["country_code"], "top_country_name": top["country_name"],
                       "top_country_tie_count": sum(r["import_value_usd"] == top["import_value_usd"] for r in positive),
                       "top_country_share_pct": ratio(top["import_value_usd"], total, 100),
                       "top_three_country_codes": ";".join(r["country_code"] for r in positive[:3]),
                       "top_three_share_pct": ratio(sum(r["import_value_usd"] for r in positive[:3]), total, 100),
                       "hhi_0_to_1": ratio(sum_squares, total ** 2),
                       "hhi_0_to_10000": ratio(sum_squares, total ** 2, 10000),
                       "effective_country_count": ratio(total ** 2, sum_squares)})
    return result


def read_inputs(scope):
    c = connect_project_database()
    try:
        c.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
        with c.cursor(dictionary=True) as cursor:
            cursor.execute("""SELECT f.flow_id,p.port_code,h.hs2_code,
                t.report_year,t.report_month,c.country_code,c.country_name,
                f.general_import_value_usd AS import_value_usd
                FROM trade_flows f JOIN ports p USING(port_id)
                JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)
                JOIN countries c USING(country_id)
                ORDER BY p.port_code,h.hs2_code,t.report_year,t.report_month,c.country_code""")
            facts = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) AS n FROM trade_flows")
            if len(facts) != cursor.fetchone()["n"]:
                raise ValueError("Fact dimension joins omitted rows.")
            cursor.execute("""SELECT m.summary_id,p.port_code,h.hs2_code,t.report_year,t.report_month,
                m.total_general_import_value AS import_value_usd,m.observed_country_count
                FROM port_commodity_monthly m JOIN ports p USING(port_id)
                JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)
                ORDER BY p.port_code,h.hs2_code,t.report_year,t.report_month""")
            mart = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) AS n FROM port_commodity_monthly")
            if len(mart) != cursor.fetchone()["n"]:
                raise ValueError("Mart dimension joins omitted rows.")
        for row in facts + mart:
            row["period"] = f"{row.pop('report_year'):04d}-{row.pop('report_month'):02d}"
            if (row["port_code"] not in scope.ports or row["hs2_code"] not in scope.hs2_codes
                    or row["period"] not in scope.months):
                raise ValueError("Out-of-scope observation; concentration inputs were not expanded.")
            if "country_code" in row and row["country_code"] not in scope.country_codes:
                raise ValueError("Country outside frozen population.")
            value = row["import_value_usd"]
            if value is None or value < 0 or int(value) != value:
                raise ValueError("Import values must be nonnegative integer USD amounts.")
            row["import_value_usd"] = int(value)
        if not facts or not mart:
            raise ValueError("Validated facts and monthly mart are required.")
        return facts, mart
    finally:
        c.rollback()
        c.close()


def run():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    scope = load_frozen_scope()
    facts, mart = read_inputs(scope)
    groups = defaultdict(list)
    for row in facts:
        groups[(row["port_code"], row["hs2_code"], row["period"])].append(row)
    index = {(r["port_code"], r["hs2_code"], r["period"]): r for r in mart}
    if len(index) != len(mart) or set(groups) != set(index):
        raise ValueError("Country groups and mart keys differ; rerun mart validation.")
    table = []
    for key, entries in sorted(groups.items()):
        summary = concentration(entries)
        if (summary["total_import_value_usd"] != index[key]["import_value_usd"]
                or summary["observed_country_count"] != index[key]["observed_country_count"]):
            raise ValueError("Country sum or observation count differs from its mart row.")
        table.append({"port_code": key[0], "hs2_code": key[1], "period": key[2],
                      "summary_id": index[key]["summary_id"], **summary})
    by_key = {(r["port_code"], r["hs2_code"], r["period"]): r for r in table}
    shares = []
    for row in facts:
        group = by_key[(row["port_code"], row["hs2_code"], row["period"])]
        total = group["total_import_value_usd"]
        shares.append({"flow_id": row["flow_id"], "summary_id": group["summary_id"],
                       "port_code": row["port_code"], "hs2_code": row["hs2_code"], "period": row["period"],
                       "country_code": row["country_code"], "country_name": row["country_name"],
                       "import_value_usd": row["import_value_usd"], "group_import_value_usd": total,
                       "country_share_pct": ratio(row["import_value_usd"], total, 100) if total else None,
                       "concentration_status": group["concentration_status"]})
    per_series = defaultdict(list)
    for row in table:
        per_series[(row["port_code"], row["hs2_code"])].append(row)
    series = []
    for (port, hs2), entries in sorted(per_series.items()):
        valid = [r for r in entries if r["concentration_status"] == "ok"]
        series.append({"port_code": port, "hs2_code": hs2, "observed_months": len(entries),
                       "defined_concentration_months": len(valid), "zero_total_months": len(entries) - len(valid),
                       "median_hhi_0_to_1": median(r["hhi_0_to_1"] for r in valid) if valid else None,
                       "median_top_country_share_pct": median(r["top_country_share_pct"] for r in valid) if valid else None,
                       "median_top_three_share_pct": median(r["top_three_share_pct"] for r in valid) if valid else None})
    folder = ROOT / OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    snapshots = {"country_fact_snapshot.csv": csv_bytes(facts), "mart_snapshot.csv": csv_bytes(mart)}
    for name, content in snapshots.items():
        atomic_write(folder / name, content)
    atomic_write(folder / "country_concentration.csv", csv_bytes(table))
    atomic_write(folder / "country_shares.csv", csv_bytes(shares))
    atomic_write(folder / "series_concentration_summary.csv", csv_bytes(series))
    valid = [r for r in table if r["concentration_status"] == "ok"]
    metadata = {"phase": "9.3", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "read_only": True, "source_table": "trade_flows", "reconciled_with": "port_commodity_monthly",
                "scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                "frozen_country_count": len(scope.country_codes), "country_fact_rows": len(facts),
                "observed_groups": len(table), "series": len(series), "defined_concentration_groups": len(valid),
                "zero_total_groups": len(table) - len(valid), "mart_group_mismatches": 0,
                "median_hhi_0_to_1": str(median(r["hhi_0_to_1"] for r in valid)) if valid else None,
                "median_top_country_share_pct": str(median(r["top_country_share_pct"] for r in valid)) if valid else None,
                "median_top_three_share_pct": str(median(r["top_three_share_pct"] for r in valid)) if valid else None,
                "single_positive_country_groups": sum(r["positive_value_country_count"] == 1 for r in valid),
                "input_sha256": {name: hashlib.sha256(content).hexdigest() for name, content in snapshots.items()},
                "artifacts": [(OUTPUT / name).as_posix() for name in (
                    *snapshots, "country_concentration.csv", "country_shares.csv", "series_concentration_summary.csv")]}
    atomic_write(ROOT / "reports/phase9_3_concentration_results.json", json_bytes(metadata))
    ranked = sorted(valid, key=lambda r: (-r["hhi_0_to_1"], -r["total_import_value_usd"], r["port_code"], r["hs2_code"], r["period"]))
    lines = ["# Phase 9.3: origin-country concentration", "",
             "**Complete: concentration calculated from country-level trade facts in a read-only snapshot.**", "",
             "## Population and denominator", "",
             "Each result describes one port-HS2-month using general import value in USD from `trade_flows`. "
             "The denominator includes observed values for the frozen 15-country population only. "
             "It does not measure concentration among all origin countries or all US imports. "
             "Unobserved country combinations are not inserted as reported-zero observations. "
             "Country detail cannot be recovered from the monthly mart alone.", "",
             "## Formulas and interpretation", "",
             "For country values `v[c]` and a positive group total `T = sum(v[c])`:", "",
             "- Country share: `v[c] / T`; the detailed CSV reports this as a percentage.",
             "- Top-country share: largest country value divided by T.",
             "- Top-three share: sum of the largest three positive country values divided by T (or all positive countries if fewer than three).",
             "- HHI: `sum(v[c]^2) / T^2`, equal to the sum of squared fractional country shares. Higher values mean greater concentration; 1 means one country supplies all observed value.",
             "- Effective country count: `T^2 / sum(v[c]^2)` (inverse HHI). Equal shares across five countries give HHI 0.2 and effective count 5.", "",
             "The CSV includes HHI on both 0-1 and 0-10,000 scales. No regulatory or risk classification "
             "thresholds are applied. An observed zero contributes zero share when T is positive and remains "
             "part of the observed-country count. An all-zero group has undefined shares and concentration, "
             "recorded as empty CSV fields with `zero_total` status, rather than an HHI of zero. "
             "Reported-zero and positive-country counts are separate. Ties for largest country are counted; "
             "country code ascending selects the displayed leader deterministically. Metrics use exact "
             "integer USD inputs and Decimal arithmetic rounded to 12 places.", "",
             "## Results and reconciliation", "", "| Check or metric | Result |", "| --- | ---: |",
             *[f"| {label} | {metadata[key]} |" for label, key in (
                 ("Country fact rows", "country_fact_rows"), ("Observed port-HS2-month groups", "observed_groups"),
                 ("Port-HS2 series", "series"), ("Groups with defined concentration", "defined_concentration_groups"),
                 ("All-zero groups with undefined concentration", "zero_total_groups"),
                 ("Groups differing from mart totals or observation counts", "mart_group_mismatches"),
                 ("Groups with one positive-value country", "single_positive_country_groups"),
                 ("Median HHI (0-1)", "median_hhi_0_to_1"),
                 ("Median top-country share (%)", "median_top_country_share_pct"),
                 ("Median top-three share (%)", "median_top_three_share_pct"))], "",
             "Every fact was checked against frozen port, HS2, month and country membership. "
             "Each group's summed USD value and observed-country count were reconciled with its mart row "
             "in the same consistent snapshot; missing, extra or mismatched groups stop the command. "
             "Medians give each defined monthly group equal weight and exclude all-zero groups. "
             "They are not concentration estimates for the combined dollar-weighted population.", "",
             "### Most concentrated groups", "",
             "Sorted by HHI descending, then USD total descending to show larger groups first among ties. "
             "These are descriptive concentration rankings, not anomaly scores.", "",
             "| Port | HS2 | Month | Top country | Top share (%) | HHI (0-1) | Group total (USD) |",
             "| --- | --- | --- | --- | ---: | ---: | ---: |",
             *[f"| {r['port_code']} | {r['hs2_code']} | {r['period']} | {r['top_country_code']} | "
               f"{r['top_country_share_pct']:.2f} | {r['hhi_0_to_1']:.4f} | {r['total_import_value_usd']:,} |" for r in ranked[:10]],
             "", "## Outputs and reproducibility", "",
             "- [Monthly concentration table](generated/phase9/step_3/country_concentration.csv).",
             "- [Individual country values and shares](generated/phase9/step_3/country_shares.csv), linked to `flow_id` and `summary_id`.",
             "- [Per-series summaries](generated/phase9/step_3/series_concentration_summary.csv).",
             "- [Fact input snapshot](generated/phase9/step_3/country_fact_snapshot.csv), [mart reconciliation snapshot](generated/phase9/step_3/mart_snapshot.csv) and [run metadata with input hashes](phase9_3_concentration_results.json).", "",
             "From the project directory in PowerShell:", "", "```powershell",
             "py -m analytics.country_concentration",
             "py -m unittest discover -s tests -p test_country_concentration.py -v", "```", "",
             f"Scope hash: `{scope.sha256}`. Keep the detailed `reports/generated/phase9/step_3/` files "
             "with this report when sharing results. No MySQL rows were modified. "
             "Series eligibility (9.4), baseline specification and held-out evaluation remain subsequent tasks.", ""]
    atomic_write(ROOT / "reports/phase9_3_concentration_report.md", "\n".join(lines).encode("utf-8"))
    print(f"Phase 9.3 complete: {len(facts):,} country facts; {len(table):,} groups; "
          f"{len(valid):,} defined concentration groups; {len(table)-len(valid)} zero-total groups.")
    print("Results: reports/phase9_3_concentration_report.md and reports/generated/phase9/step_3/country_concentration.csv")
    return metadata


if __name__ == "__main__":
    run()
