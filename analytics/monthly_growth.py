"""Phase 9.2: exact-calendar MoM and YoY changes in observed import values.

Run: py -m analytics.monthly_growth
Reads the monthly mart; writes reports and CSVs only.
"""

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import itertools
import json
from pathlib import Path
from statistics import median

from analytics.explore_monthly_mart import csv_bytes, read_mart
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT, load_frozen_scope


OUTPUT = Path("reports/generated/phase9/step_2")
PERCENT_QUANTUM = Decimal("0.000000000001")


def previous_month(period, lag):
    year, month = map(int, period.split("-"))
    index = year * 12 + month - 1 - lag
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def change(current, prior, *, prior_in_scope):
    """Return an exact USD delta, rounded percentage and explicit availability.

    Zero is an observation. Any zero denominator, including 0 -> 0, makes
    percentage growth undefined. A USD delta still exists when both are observed.
    """
    if current is None:
        return None, None, "current_missing"
    if not prior_in_scope:
        return None, None, "prior_outside_scope"
    if prior is None:
        return None, None, "prior_missing"
    delta = current - prior
    if prior == 0:
        return delta, None, "zero_denominator"
    with localcontext() as context:
        context.prec = 60
        percentage = (Decimal(delta) / Decimal(prior) * 100).quantize(PERCENT_QUANTUM)
    return delta, percentage, "ok"


def growth_rows(scope, source):
    months = set(scope.months)
    ports, commodities = set(scope.ports), set(scope.hs2_codes)
    observed = {}
    for row in source:
        key = (row["port_code"], row["hs2_code"], row["period"])
        if key in observed or key[0] not in ports or key[1] not in commodities or key[2] not in months:
            raise ValueError("Duplicate or out-of-scope growth input.")
        if not isinstance(row["import_value_usd"], int) or row["import_value_usd"] < 0:
            raise ValueError("Growth inputs require observed nonnegative integer USD values.")
        observed[key] = row
    output = []
    for port, hs2, period in itertools.product(scope.ports, scope.hs2_codes, scope.months):
        current_row = observed.get((port, hs2, period))
        current = current_row["import_value_usd"] if current_row is not None else None
        result = {"port_code": port, "hs2_code": hs2, "period": period,
                  "summary_id": current_row["summary_id"] if current_row is not None else None,
                  "current_observed": current_row is not None, "import_value_usd": current}
        for label, lag in (("mom", 1), ("yoy", 12)):
            base_period = previous_month(period, lag)
            prior_row = observed.get((port, hs2, base_period))
            prior = prior_row["import_value_usd"] if prior_row is not None else None
            delta, percentage, status = change(current, prior, prior_in_scope=base_period in months)
            result.update({f"{label}_base_period": base_period,
                           f"{label}_base_summary_id": prior_row["summary_id"] if prior_row is not None else None,
                           f"{label}_base_value_usd": prior, f"{label}_change_usd": delta,
                           f"{label}_growth_pct": percentage, f"{label}_status": status})
        output.append(result)
    return output


def series_summary(scope, rows):
    groups = {(p, h): [] for p, h in itertools.product(scope.ports, scope.hs2_codes)}
    for row in rows:
        groups[(row["port_code"], row["hs2_code"])].append(row)
    result = []
    for (port, hs2), entries in groups.items():
        record = {"port_code": port, "hs2_code": hs2,
                  "observed_months": sum(row["current_observed"] for row in entries),
                  "missing_months": sum(not row["current_observed"] for row in entries),
                  "reported_zero_months": sum(row["import_value_usd"] == 0 for row in entries)}
        for label in ("mom", "yoy"):
            values = [r[f"{label}_growth_pct"] for r in entries if r[f"{label}_status"] == "ok"]
            record[f"{label}_defined_rates"] = len(values)
            record[f"{label}_median_growth_pct"] = median(values) if values else None
            for status in ("current_missing", "prior_outside_scope", "prior_missing", "zero_denominator"):
                record[f"{label}_{status}_count"] = sum(r[f"{label}_status"] == status for r in entries)
        result.append(record)
    return result


def run():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    scope = load_frozen_scope()
    source = read_mart(scope)
    snapshot = csv_bytes(source)
    rows = growth_rows(scope, source)
    summaries = series_summary(scope, rows)
    folder = ROOT / OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / "mart_snapshot.csv", snapshot)
    atomic_write(folder / "monthly_growth.csv", csv_bytes(rows))
    atomic_write(folder / "series_growth_summary.csv", csv_bytes(summaries))
    counts = {label: dict(sorted(Counter(row[f"{label}_status"] for row in rows).items()))
              for label in ("mom", "yoy")}
    metadata = {"phase": "9.2", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "read_only": True, "source_table": "port_commodity_monthly", "target": "total_general_import_value",
                "scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                "input_csv_sha256": hashlib.sha256(snapshot).hexdigest(),
                "series": len(summaries), "calendar_rows": len(rows), "observed_rows": len(source),
                "missing_current_rows": sum(not r["current_observed"] for r in rows),
                "reported_zero_rows": sum(r["import_value_usd"] == 0 for r in rows),
                "growth_percentage_formula": "100 * (current - base) / base",
                "percentage_decimal_places": 12, "zero_denominator_policy": "undefined, including 0 to 0",
                "status_counts": counts,
                "artifacts": [(OUTPUT / name).as_posix() for name in (
                    "mart_snapshot.csv", "monthly_growth.csv", "series_growth_summary.csv")]}
    eda_path = ROOT / "reports/phase9_1_eda_results.json"
    if eda_path.exists():
        eda = json.loads(eda_path.read_bytes())
        metadata["input_matches_phase9_1"] = (eda["scope_sha256"] == scope.sha256
            and eda["input_csv_sha256"] == metadata["input_csv_sha256"])
    atomic_write(ROOT / "reports/phase9_2_growth_results.json", json_bytes(metadata))
    lines = ["# Phase 9.2: month-over-month and year-over-year changes", "",
             "**Complete: read-only calculations from observed monthly mart values.**", "",
             f"Analyzed {len(summaries):,} frozen port-HS2 series across {len(scope.months)} months; "
             f"{len(source):,} observed summaries, {metadata['missing_current_rows']:,} missing current groups "
             f"and {metadata['reported_zero_rows']:,} reported zeros.", "",
             "## Formulas and calendar alignment", "",
             "- MoM: `100 * (value[t] - value[t-1 calendar month]) / value[t-1 calendar month]`.",
             "- YoY: `100 * (value[t] - value[t-12 calendar months]) / value[t-12 calendar months]`.",
             "- Absolute change: `current USD - base USD`, when both observations exist.", "",
             "Comparisons stay within the same port and HS2 commodity and use exact calendar dates, "
             "not the previous available row. March does not compare with January if February is missing. "
             "No forward filling, interpolation or replacement of missing values with zero is performed. "
             "USD values and deltas are exact integers. Percentages use Decimal arithmetic, rounded to "
             "12 decimal places (half-even); 10 means 10 percent, not a fraction of 0.1.", "",
             "## Availability and zero handling", "",
             "| Status | Meaning |", "| --- | --- |",
             "| `ok` | Current and exact base observations exist, and base is positive; percentage is defined. |",
             "| `current_missing` | No current observation; amount, delta and percentage are missing. |",
             "| `prior_outside_scope` | Required base month precedes the frozen window; no comparison is available. |",
             "| `prior_missing` | Base month is inside scope but has no observation. |",
             "| `zero_denominator` | Base is observed zero; percentage is undefined, including zero to zero. USD delta is still recorded. |", "",
             "A positive base followed by observed zero is a valid -100% change. An observed zero "
             "followed by a positive value has a known USD increase but no defined percentage. "
             "CSV empty fields represent missing or undefined values; the status column explains why. "
             "Missing current observations take status precedence over missing/outside base months. "
             "Calendar-grid placeholders exist only in the output CSV and are never inserted into MySQL.", "",
             "## Results", "", "| Comparison status | MoM | YoY |", "| --- | ---: | ---: |",
             *[f"| {status} | {counts['mom'].get(status, 0):,} | {counts['yoy'].get(status, 0):,} |"
               for status in ("ok", "prior_outside_scope", "current_missing", "prior_missing", "zero_denominator")], "",
             "The first month of each series has no in-scope MoM base; the first 12 months have no "
             "in-scope YoY base. These boundary comparisons are unavailable by design, not gaps in the mart. "
             "Very large growth percentages can arise from small positive bases and are not, by themselves, anomalies.", "",
             "## Recorded outputs", "",
             "- [Detailed growth rows](generated/phase9/step_2/monthly_growth.csv): current/base dates, summary IDs, USD values and deltas, MoM/YoY percentages and statuses.",
             "- [Per-series summaries](generated/phase9/step_2/series_growth_summary.csv): coverage, defined-rate counts, median growth and unavailable-comparison counts. These medians describe each series, not aggregate trade growth.",
             "- [Input snapshot](generated/phase9/step_2/mart_snapshot.csv) and [run metadata](phase9_2_growth_results.json).", "",
             f"Scope hash: `{scope.sha256}`. Input CSV SHA-256: `{metadata['input_csv_sha256']}`.", "",
             (f"Input snapshot matches the recorded Phase 9.1 input: **{metadata['input_matches_phase9_1']}**."
              if "input_matches_phase9_1" in metadata else "No Phase 9.1 metadata was available for comparison."), "",
             "## Reproduce", "", "From the project directory in PowerShell:", "", "```powershell",
             "py -m analytics.monthly_growth", "py -m unittest discover -s tests -p test_monthly_growth.py -v", "```", "",
             "No database rows were modified. Country concentration (9.3), model eligibility, forecasting "
             "and anomaly scoring remain subsequent steps. Keep `reports/generated/phase9/step_2/` with the report "
             "when sharing the detailed results.", ""]
    atomic_write(ROOT / "reports/phase9_2_growth_report.md", "\n".join(lines).encode("utf-8"))
    print(f"Phase 9.2 complete: {len(rows):,} calendar rows; "
          f"{counts['mom'].get('ok', 0):,} defined MoM rates, {counts['yoy'].get('ok', 0):,} defined YoY rates.")
    print("Results: reports/phase9_2_growth_report.md and reports/generated/phase9/step_2/monthly_growth.csv")
    return metadata


if __name__ == "__main__":
    run()
