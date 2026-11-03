"""Select HS2 groups by 2019–2023 import value within the saved port scope.

Run ``python -m pipeline.rank_hs2`` from the project root. Requests are batched
by port and year, cached, and reconciled to the saved all-commodity port totals.
API keys and authenticated request URLs are never saved or printed.
"""

import argparse
import hashlib
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from pipeline.date_range import get_mvp_months
from pipeline.rank_ports import API_URL, parse_month as parse_port_month, write_csv


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "hs2_selection.json"
GET_FIELDS = "I_COMMODITY,I_COMMODITY_LDESC,GEN_VAL_MO"


def parse_batch(payload: object, port: str, periods: list[str]) -> list[dict]:
    """Validate a single-port response at one HS2 group per month."""
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError(f"No usable HS2 data for port {port}.")
    headers = payload[0]
    required = {"I_COMMODITY", "I_COMMODITY_LDESC", "GEN_VAL_MO",
                "PORT", "COMM_LVL", "CTY_CODE", "SUMMARY_LVL"}
    if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
        raise ValueError("Invalid HS2 response columns.")
    if len(set(headers)) != len(headers) or not required.issubset(headers):
        raise ValueError("Missing or duplicate HS2 response columns.")
    if "time" not in headers and not {"YEAR", "MONTH"}.issubset(headers):
        raise ValueError("HS2 response must identify each observation's month.")
    allowed = set(periods)
    seen = set()
    records = []
    for values in payload[1:]:
        if not isinstance(values, list) or len(values) != len(headers):
            raise ValueError("Malformed HS2 response row.")
        row = dict(zip(headers, values))
        year_month = f"{row['YEAR']}-{row['MONTH']}" if {"YEAR", "MONTH"}.issubset(row) else None
        period = row.get("time", year_month)
        if year_month is not None and period != year_month:
            raise ValueError("Contradictory monthly labels in HS2 response.")
        if row["PORT"] != port or period not in allowed:
            raise ValueError("HS2 response contains an unexpected port or month.")
        if row["CTY_CODE"] != "-" or row["COMM_LVL"] != "HS2" or row["SUMMARY_LVL"] != "DET":
            raise ValueError("HS2 response mixes country detail or aggregation levels.")
        code = row["I_COMMODITY"]
        if not isinstance(code, str) or len(code) != 2 or not code.isascii() or not code.isdigit():
            raise ValueError("Expected two-digit HS2 codes only; aggregate/detail rows are not allowed.")
        if (code, period) in seen:
            raise ValueError("Duplicate port-HS2-month in response.")
        seen.add((code, period))
        value = row["GEN_VAL_MO"]
        if not isinstance(value, str) or not value.isascii() or not value.isdigit():
            raise ValueError("HS2 import values must be nonnegative integer dollars.")
        name = row["I_COMMODITY_LDESC"]
        if name is not None and not isinstance(name, str):
            raise ValueError("Invalid HS2 description format.")
        missing_name = name is None or not name.strip()
        records.append({
            "period": period, "port_code": port, "hs2_code": code,
            "hs2_description": f"HS2 {code} (description not supplied)" if missing_name else name,
            "gen_val_mo": int(value), "description_missing": missing_name,
        })
    if {r["period"] for r in records} != allowed:
        raise ValueError(f"One or more requested months are missing for port {port}.")
    return records


def reconcile(records: list[dict], baseline: dict[tuple[str, str], int]) -> list[dict]:
    """Require exact agreement with the saved all-commodity port-month values."""
    sums = defaultdict(int)
    seen = set()
    for row in records:
        business_key = (row["port_code"], row["hs2_code"], row["period"])
        if business_key in seen:
            raise ValueError("Duplicate port-HS2-month across batches.")
        seen.add(business_key)
        sums[row["port_code"], row["period"]] += row["gen_val_mo"]
    if set(sums) != set(baseline):
        raise ValueError("HS2 coverage does not match the expected selected port-months.")
    checks = []
    for (port, period), expected in sorted(baseline.items()):
        actual = sums[port, period]
        if actual != expected:
            raise ValueError(f"HS2 values do not reconcile for port {port}, {period}. Review source revisions or missing groups.")
        checks.append({"port_code": port, "period": period, "sum_hs2_gen_val_mo": actual,
                       "all_commodity_gen_val_mo": expected, "status": "passed"})
    return checks


def rank_records(records: list[dict], periods: list[str], ports: list[str]) -> list[dict]:
    allowed_periods, allowed_ports = set(periods), set(ports)
    years = sorted({p[:4] for p in periods})
    totals = {}
    seen = set()
    for row in sorted(records, key=lambda r: (r["period"], r["port_code"], r["hs2_code"])):
        period, port, code = row["period"], row["port_code"], row["hs2_code"]
        if period not in allowed_periods or port not in allowed_ports or (port, code, period) in seen:
            raise ValueError("Duplicate HS2 observation or observation outside the selected scope.")
        seen.add((port, code, period))
        total = totals.setdefault(code, {
            "hs2_code": code, "hs2_description": row["hs2_description"],
            "total_gen_val_mo": 0, "observed_port_months": 0,
            "rows_without_description": 0,
            **{f"gen_val_{year}": 0 for year in years},
            "periods": set(), "ports": set(),
        })
        if not row["description_missing"]:
            total["hs2_description"] = row["hs2_description"]
        total["total_gen_val_mo"] += row["gen_val_mo"]
        total[f"gen_val_{period[:4]}"] += row["gen_val_mo"]
        total["observed_port_months"] += 1
        total["rows_without_description"] += int(row["description_missing"])
        total["periods"].add(period)
        total["ports"].add(port)
    ordered = sorted(totals.values(), key=lambda r: (-r["total_gen_val_mo"], r["hs2_code"]))
    denominator = sum(r["total_gen_val_mo"] for r in ordered)
    if denominator <= 0:
        raise ValueError("No positive import value to rank.")
    ranked = []
    cumulative = 0
    for position, total in enumerate(ordered, 1):
        cumulative += total["total_gen_val_mo"]
        months_observed = len(total.pop("periods"))
        ports_observed = len(total.pop("ports"))
        ranked.append({
            "rank": position, **total, "months_observed": months_observed,
            "ports_observed": ports_observed,
            "expected_port_months": len(periods) * len(ports),
            "share_of_selected_ports_pct": round(total["total_gen_val_mo"] / denominator * 100, 6),
            "cumulative_share_pct": round(cumulative / denominator * 100, 6),
        })
    return ranked


def fetch_batch(session: requests.Session, port: str, periods: list[str], key: str) -> list:
    params = {
        "get": GET_FIELDS, "YEAR": periods[0][:4], "MONTH": [p[-2:] for p in periods],
        "PORT": port, "COMM_LVL": "HS2", "CTY_CODE": "-", "SUMMARY_LVL": "DET", "key": key,
    }
    for attempt in range(3):
        try:
            response = session.get(API_URL, params=params, timeout=90, allow_redirects=False)
        except requests.RequestException:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"Network request failed for port {port}, {periods[0][:4]}; URL omitted.") from None
        if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"Census HTTP {response.status_code} for port {port}, {periods[0][:4]}; response omitted.")
        if key in response.text:
            raise RuntimeError("Response contains a credential and was not saved.")
        try:
            payload = response.json()
        except ValueError:
            raise RuntimeError("Non-JSON Census response omitted.") from None
        parse_batch(payload, port, periods)
        return payload
    raise RuntimeError("Could not retrieve HS2 data.")


def load_baseline(periods: list[str], ports: list[str]) -> tuple[dict, list[dict]]:
    label = f"{periods[0][:4]}_{periods[-1][:4]}"
    evidence = json.loads((ROOT / "reports" / "port_selection_evidence.json").read_text())
    hashes = {entry["path"]: entry["sha256"] for entry in evidence["source_files"]}
    baseline, sources = {}, []
    for period in periods:
        path = ROOT / "data" / "raw" / f"port_ranking_{label}" / f"{period}.json"
        relative = path.relative_to(ROOT).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if hashes.get(relative) != digest:
            raise ValueError("The saved all-commodity baseline changed. Revalidate port selection before HS2 selection.")
        rows, _ = parse_port_month(json.loads(path.read_text()), period)
        for row in rows:
            if row["port_code"] in ports:
                baseline[row["port_code"], period] = row["gen_val_mo"]
        sources.append({"path": relative, "sha256": digest})
    if set(baseline) != {(port, period) for port in ports for period in periods}:
        raise ValueError("Saved all-commodity data is incomplete for the selected ports.")
    return baseline, sources


def run(refresh: bool = False) -> None:
    settings = json.loads(CONFIG.read_text(encoding="utf-8"))
    periods = get_mvp_months(CONFIG)
    if type(settings.get("top_n")) is not int or not 15 <= settings["top_n"] <= 20:
        raise ValueError("top_n must be an integer between 15 and 20.")
    expected_settings = {"metric": "GEN_VAL_MO", "ports_file": "config/selected_ports.json",
                         "country_scope": "all countries", "commodity_level": "HS2",
                         "tie_breaker": "hs2_code_ascending"}
    if any(settings.get(k) != v for k, v in expected_settings.items()):
        raise ValueError("Unsupported HS2 selection scope or metric.")
    ports_path = ROOT / settings["ports_file"]
    port_settings = json.loads(ports_path.read_text(encoding="utf-8"))
    ports = port_settings.get("ports", [])
    if not 10 <= len(ports) <= 15 or len(set(ports)) != len(ports):
        raise ValueError("Use the saved list of 10–15 unique selected ports.")
    if not all(isinstance(p, str) and len(p) == 4 and p.isascii() and p.isdigit() for p in ports):
        raise ValueError("Selected port codes must be four-digit strings.")
    if any(settings[k] != port_settings[k] for k in ("start_month", "end_month")):
        raise ValueError("Use the same 2019–2023 selection window as the port selection.")
    baseline, baseline_sources = load_baseline(periods, ports)
    if sum(baseline.values()) != port_settings["selected_import_value_usd"]:
        raise ValueError("Selected-port denominator differs from the frozen port-selection evidence.")
    label = f"{periods[0][:4]}_{periods[-1][:4]}"
    raw_dir = ROOT / "data" / "raw" / f"hs2_ranking_{label}"
    batches = [(port, [p for p in periods if p[:4] == year])
               for port in ports for year in sorted({p[:4] for p in periods})]
    missing = [(port, months) for port, months in batches
               if refresh or not (raw_dir / port / f"{months[0][:4]}.json").is_file()]
    load_dotenv(ROOT / ".env")
    key = os.getenv("CENSUS_API_KEY", "").strip()
    if missing and not key:
        raise RuntimeError("Set CENSUS_API_KEY in the local .env. Do not share the key.")
    records, sources = [], []
    with requests.Session() as session:
        for index, (port, months) in enumerate(batches, 1):
            path = raw_dir / port / f"{months[0][:4]}.json"
            cached = path.is_file() and not refresh
            payload = json.loads(path.read_text(encoding="utf-8")) if cached else fetch_batch(session, port, months, key)
            rows = parse_batch(payload, port, months)
            reconcile(rows, {(port, p): baseline[port, p] for p in months})
            if not cached:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            records.extend(rows)
            sources.append({"port_code": port, "year": months[0][:4],
                            "date_fields": "time" if "time" in payload[0] else "YEAR,MONTH",
                            "path": path.relative_to(ROOT).as_posix(),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            print(f"[{index}/{len(batches)}] port {port}, {months[0][:4]}: {len(rows)} rows ({'cache' if cached else 'download'})", flush=True)
            if not cached:
                time.sleep(0.2)

    checks = reconcile(records, baseline)
    ranked = rank_records(records, periods, ports)
    selected = ranked[:settings["top_n"]]
    if len(selected) != settings["top_n"] or any(r["total_gen_val_mo"] <= 0 for r in selected):
        raise ValueError("Not enough positive-value HS2 groups to complete the selection.")
    if any(r["months_observed"] != len(periods) for r in selected):
        raise ValueError("A selected HS2 group has an entire missing month across the port scope; investigate before freezing.")
    if any(r["rows_without_description"] == r["observed_port_months"] for r in selected):
        raise ValueError("A selected HS2 group has no description; resolve it before freezing.")
    denominator = sum(baseline.values())
    chosen_value = sum(r["total_gen_val_mo"] for r in selected)
    completed = datetime.now(timezone.utc).isoformat()
    selection = {
        **settings, "selected_at_utc": completed, "ports": ports,
        "hs2_codes": [r["hs2_code"] for r in selected],
        "selected_import_value_usd": chosen_value,
        "selected_ports_all_commodity_import_value_usd": denominator,
        "coverage_within_selected_ports_pct": round(chosen_value / denominator * 100, 6),
        "ranking_evidence": f"reports/hs2_ranking_{label}.csv",
        "selected_ports_sha256": hashlib.sha256(ports_path.read_bytes()).hexdigest(),
    }
    selection_path = ROOT / "config" / "selected_hs2.json"
    if selection_path.is_file():
        existing = json.loads(selection_path.read_text())
        if existing.get("hs2_codes") != selection["hs2_codes"] or existing.get("ports") != ports:
            raise ValueError("The saved HS2 scope would change. Review and archive the previous selection before replacing it.")
    write_csv(ROOT / "config" / "commodities.csv", selected)
    write_csv(ROOT / "reports" / f"hs2_ranking_{label}.csv", ranked)
    write_csv(ROOT / "data" / "processed" / f"hs2_port_monthly_totals_{label}.csv", records)
    selection_path.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    evidence = {
        "completed_at_utc": completed, "selection_settings": settings,
        "source_endpoint": API_URL, "request_get_fields": GET_FIELDS,
        "request_filters": {"COMM_LVL": "HS2", "CTY_CODE": "-", "SUMMARY_LVL": "DET"},
        "request_batching": "one selected port and calendar year per request",
        "request_date_filters": "YEAR and repeated MONTH predicates; older validated time-range cache batches are also supported",
        "batch_count": len(batches), "months": periods, "ports": ports,
        "expected_port_months": len(baseline), "reconciled_port_months": len(checks),
        "port_hs2_month_rows": len(records), "ranked_hs2_count": len(ranked),
        "selected_hs2_count": len(selected), "duplicate_business_keys": 0,
        "missing_values_converted_to_zero": False,
        "missing_port_hs2_month_combinations": len(ranked) * len(baseline) - len(records),
        "rows_without_description": sum(r["description_missing"] for r in records),
        "selected_import_value_usd": chosen_value,
        "selected_ports_all_commodity_import_value_usd": denominator,
        "coverage_within_selected_ports_pct": selection["coverage_within_selected_ports_pct"],
        "top_15_coverage_pct": ranked[14]["cumulative_share_pct"],
        "monthly_checks": checks, "source_files": sources,
        "baseline_source_files": baseline_sources,
        "selected_ports_sha256": selection["selected_ports_sha256"],
    }
    (ROOT / "reports" / "hs2_selection_evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    lines = ["# HS2 selection results", "",
             "HS2 means a two-digit Harmonized System commodity category. For example, "
             "84 covers machinery and mechanical appliances, and 85 covers electrical machinery and equipment.", "",
             f"Selected {len(selected)} groups by cumulative monthly general import value "
             f"from {periods[0]} through {periods[-1]}, within the {len(ports)} frozen ports and across all countries.", "",
             f"Selected value: **${chosen_value:,}**. All-commodity value within selected ports: "
             f"**${denominator:,}**. Coverage: **{selection['coverage_within_selected_ports_pct']:.2f}%**. "
             f"The top 15 alone cover {evidence['top_15_coverage_pct']:.2f}%.", "",
             f"All **{len(checks)} port-month totals** reconcile exactly to the saved all-commodity baseline. "
             f"Validated **{len(records):,} port–HS2–month rows** across **{len(ranked)} candidate groups**.", "",
             "| Rank | HS2 | Description | 2019–2023 import value (USD) | Cumulative coverage |",
             "| --- | --- | --- | ---: | ---: |"]
    for row in selected:
        name = row["hs2_description"].replace("|", "/").replace("\n", " ")
        lines.append(f"| {row['rank']} | {row['hs2_code']} | {name} | ${row['total_gen_val_mo']:,} | {row['cumulative_share_pct']:.2f}% |")
    if "98" in selection["hs2_codes"]:
        lines.extend(["", "HS2 98 is the source's **Special classification provisions, NESOI** "
                      "category. It remains included under the predeclared rule that all valid "
                      "two-digit groups are eligible; retain that label when interpreting results."])
    lines.extend(["", "## Why select categories now", "",
                  "The fixed HS2 list bounds extraction and modeling, gives both teammates "
                  "the same categories, and defines the scope for selecting origin countries next. "
                  "Only 2019–2023 influences this decision; keep the list constant for all 2019–2025 MVP months.", "",
                  "The predeclared 20-group limit is within the requested 15–20 range. "
                  "Coverage uses all-commodity value at the selected ports as its denominator, "
                  "which differs from the nationwide denominator used for port selection.", "",
                  f"The source omits {evidence['missing_port_hs2_month_combinations']:,} combinations "
                  "relative to the full port–HS2–month grid. They were not zero-filled. "
                  "Every port-month's returned HS2 values still reconcile to its all-commodity total; "
                  "review individual series completeness before modeling.", "",
                  "## Files to share", "",
                  "- `config/commodities.csv`: selected groups, annual values, coverage, and observation counts.",
                  "- `config/selected_hs2.json`: fixed codes, port scope, and selection rule.",
                  f"- `reports/hs2_ranking_{label}.csv`: all candidate groups.",
                  "- `reports/hs2_selection_evidence.json`: reconciliation and source-file hashes.", "",
                  "Authenticated request URLs and API keys are not stored in these files.", "",
                  "Sources: [Census variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html) "
                  "and [trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).", ""])
    (ROOT / "reports" / "hs2_selection_summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSelected {len(selected)} HS2 groups; coverage within selected ports: {selection['coverage_within_selected_ports_pct']:.2f}%")
    for row in selected:
        print(f"{row['rank']:2}. HS2 {row['hs2_code']}: ${row['total_gen_val_mo']:,} — {row['hs2_description']}")
    print("Saved selected HS2 configuration, commodities.csv, ranking, summary, and validation evidence.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download fresh responses instead of using cached batches.")
    args = parser.parse_args()
    try:
        run(refresh=args.refresh)
    except KeyboardInterrupt:
        raise SystemExit("HS2 ranking interrupted; completed validated batches remain cached.") from None
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        raise SystemExit(f"HS2 ranking stopped: {error}") from None


if __name__ == "__main__":
    main()
