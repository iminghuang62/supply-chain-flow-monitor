"""Choose exactly 15 origin countries maximizing value within the frozen scope.

December GEN_VAL_YR is a full-year value. Each country-detail batch is checked
against the sum of saved monthly GEN_VAL_MO for the same port, HS2, and year.
Only complete calendar years are supported. Keys and authenticated URLs are
excluded from logs and artifacts. Run: python -m pipeline.rank_countries
"""

import argparse
import hashlib
import json
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from pipeline.date_range import get_mvp_months
from pipeline.rank_hs2 import parse_batch as parse_hs2_batch
from pipeline.rank_ports import API_URL, write_csv


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "country_selection.json"
CATALOG_URL = "https://www.census.gov/foreign-trade/schedules/c/country.txt"
GET_FIELDS = "CTY_CODE,CTY_NAME,GEN_VAL_YR"


def parse_catalog(text: str) -> dict:
    countries = {}
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(\d{4})\s*\|\s*(.*?)\s*\|\s*([A-Z]{2})\s*", line)
        if match:
            code, name, iso = match.groups()
            if code in countries:
                raise ValueError("Duplicate Schedule C country code.")
            countries[code] = {"name": name, "iso_code": iso}
    if not countries:
        raise ValueError("No Schedule C country codes could be parsed.")
    return countries


def load_catalog(session: requests.Session) -> tuple[dict, dict]:
    path = ROOT / "data" / "raw" / "country_reference" / "schedule_c_country.txt"
    if not path.is_file():
        try:
            response = session.get(CATALOG_URL, timeout=60)
        except requests.RequestException:
            raise RuntimeError("Could not download the public Schedule C reference; URL omitted.") from None
        if response.status_code != 200:
            raise RuntimeError(f"Schedule C reference returned HTTP {response.status_code}.")
        text = response.text
        if len(parse_catalog(text)) < 200:
            raise ValueError("The Schedule C reference appears incomplete.")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    catalog = parse_catalog(path.read_text(encoding="utf-8"))
    if len(catalog) < 200:
        raise ValueError("Cached Schedule C reference appears incomplete.")
    return catalog, {"url": CATALOG_URL, "path": path.relative_to(ROOT).as_posix(),
                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "country_count": len(catalog)}


def parse_batch(payload: object, port: str, year: str, hs2_codes: list[str]) -> tuple[list[dict], dict]:
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError("No usable country-selection data.")
    headers = payload[0]
    required = {"CTY_CODE", "CTY_NAME", "GEN_VAL_YR", "YEAR", "MONTH",
                "PORT", "I_COMMODITY", "COMM_LVL", "SUMMARY_LVL"}
    if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
        raise ValueError("Invalid country response columns.")
    if len(set(headers)) != len(headers) or not required.issubset(headers):
        raise ValueError("Missing or duplicate country response columns.")
    records, world = [], {}
    seen = set()
    for values in payload[1:]:
        if not isinstance(values, list) or len(values) != len(headers):
            raise ValueError("Malformed country response row.")
        row = dict(zip(headers, values))
        hs2, code = row["I_COMMODITY"], row["CTY_CODE"]
        if row["PORT"] != port or row["YEAR"] != year or row["MONTH"] != "12":
            raise ValueError("Country response contains a wrong port, year, or non-December value.")
        if hs2 not in hs2_codes or row["COMM_LVL"] != "HS2" or row["SUMMARY_LVL"] != "DET":
            raise ValueError("Country response mixes commodities, HS levels, or country groupings.")
        if not isinstance(code, str) or (hs2, code) in seen:
            raise ValueError("Invalid or duplicate country-HS2-year record.")
        seen.add((hs2, code))
        raw_value = row["GEN_VAL_YR"]
        if not isinstance(raw_value, str) or not raw_value.isascii() or not raw_value.isdigit():
            raise ValueError("Country import values must be nonnegative integer dollars.")
        value = int(raw_value)
        if code == "-":
            world[hs2] = value
            continue
        if len(code) != 4 or not code.isascii() or not code.isdigit():
            raise ValueError("Expected four-digit individual country codes.")
        name = row["CTY_NAME"]
        if name is not None and not isinstance(name, str):
            raise ValueError("Invalid country-name format.")
        missing_name = name is None or not name.strip()
        records.append({"port_code": port, "hs2_code": hs2, "year": year,
                        "country_code": code, "country_name": name,
                        "country_name_missing": missing_name, "annual_import_value_usd": value})
    if set(world) != set(hs2_codes):
        raise ValueError("Missing or unexpected all-country totals in the December response.")
    return records, world


def reconcile(records: list[dict], world: dict, baseline: dict, port: str, year: str) -> list[dict]:
    sums = defaultdict(int)
    seen = set()
    for row in records:
        key = (row["port_code"], row["hs2_code"], row["country_code"], row["year"])
        if key in seen or row["port_code"] != port or row["year"] != year:
            raise ValueError("Duplicate or out-of-scope country observation.")
        seen.add(key)
        sums[row["hs2_code"]] += row["annual_import_value_usd"]
    expected = {hs2: value for (p, hs2, y), value in baseline.items() if p == port and y == year}
    if set(world) != set(expected) or not set(sums).issubset(expected):
        raise ValueError("Country data does not cover the expected annual port-HS2 scope.")
    checks = []
    for hs2, monthly_sum in sorted(expected.items()):
        if world[hs2] != monthly_sum or sums[hs2] != monthly_sum:
            raise ValueError(f"Country values do not reconcile for port {port}, HS2 {hs2}, year {year}.")
        checks.append({"port_code": port, "hs2_code": hs2, "year": year,
                       "monthly_gen_val_mo_sum": monthly_sum, "december_world_gen_val_yr": world[hs2],
                       "sum_country_gen_val_yr": sums[hs2], "status": "passed"})
    return checks


def rank_records(records: list[dict], catalog: dict, years: list[str], ports: list[str], hs2_codes: list[str], denominator: int) -> list[dict]:
    totals = {}
    seen = set()
    for row in sorted(records, key=lambda r: (r["year"], r["port_code"], r["hs2_code"], r["country_code"])):
        code, year = row["country_code"], row["year"]
        key = (row["port_code"], row["hs2_code"], code, year)
        if key in seen or year not in years or row["port_code"] not in ports or row["hs2_code"] not in hs2_codes:
            raise ValueError("Duplicate or out-of-scope country record while ranking.")
        seen.add(key)
        if code not in catalog:
            raise ValueError(f"Country code {code} is not in the saved Schedule C reference; resolve eligibility before selection.")
        total = totals.setdefault(code, {
            "country_code": code, "country_name": catalog[code]["name"],
            "schedule_c_name": catalog[code]["name"], "iso_code": catalog[code]["iso_code"],
            "total_import_value_usd": 0, "observed_port_hs2_years": 0,
            "rows_without_country_name": 0,
            **{f"gen_val_{y}": 0 for y in years}, "years": set(), "ports": set(), "hs2": set(),
        })
        if not row["country_name_missing"]:
            total["country_name"] = row["country_name"]
        total["total_import_value_usd"] += row["annual_import_value_usd"]
        total[f"gen_val_{year}"] += row["annual_import_value_usd"]
        total["observed_port_hs2_years"] += 1
        total["rows_without_country_name"] += int(row["country_name_missing"])
        total["years"].add(year)
        total["ports"].add(row["port_code"])
        total["hs2"].add(row["hs2_code"])
    if denominator <= 0 or sum(r["total_import_value_usd"] for r in totals.values()) != denominator:
        raise ValueError("Country ranking denominator does not match the complete frozen scope.")
    ranked, cumulative = [], 0
    for rank, total in enumerate(sorted(totals.values(), key=lambda r: (-r["total_import_value_usd"], r["country_code"])), 1):
        cumulative += total["total_import_value_usd"]
        year_count, port_count, hs2_count = len(total.pop("years")), len(total.pop("ports")), len(total.pop("hs2"))
        ranked.append({"rank": rank, **total, "years_observed": year_count,
                       "ports_observed": port_count, "hs2_groups_observed": hs2_count,
                       "share_of_frozen_scope_pct": round(total["total_import_value_usd"] / denominator * 100, 6),
                       "cumulative_share_pct": round(cumulative / denominator * 100, 6)})
    return ranked


def fetch_batch(session: requests.Session, port: str, year: str, hs2_codes: list[str], key: str) -> list:
    params = {"get": GET_FIELDS, "YEAR": year, "MONTH": "12", "PORT": port,
              "I_COMMODITY": hs2_codes, "COMM_LVL": "HS2", "SUMMARY_LVL": "DET", "key": key}
    for attempt in range(3):
        try:
            response = session.get(API_URL, params=params, timeout=90, allow_redirects=False)
        except requests.RequestException:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"Country request failed for port {port}, {year}; URL omitted.") from None
        if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"Census HTTP {response.status_code} for port {port}, {year}; response omitted.")
        if key in response.text:
            raise RuntimeError("Response contains a credential and was not saved.")
        try:
            payload = response.json()
        except ValueError:
            raise RuntimeError("Non-JSON country response omitted.") from None
        parse_batch(payload, port, year, hs2_codes)
        return payload
    raise RuntimeError("Could not retrieve country data.")


def load_baseline(periods: list[str], ports: list[str], hs2_codes: list[str]) -> tuple[dict, list[dict], int]:
    evidence = json.loads((ROOT / "reports" / "hs2_selection_evidence.json").read_text())
    years = sorted({p[:4] for p in periods})
    baseline, seen, sources = defaultdict(int), set(), []
    expected_files = {(p, y) for p in ports for y in years}
    actual_files = set()
    for entry in evidence["source_files"]:
        port, year = entry["port_code"], entry["year"]
        if (port, year) not in expected_files or (port, year) in actual_files:
            raise ValueError("HS2 baseline manifest has an unexpected or duplicate port-year.")
        actual_files.add((port, year))
        path = ROOT / entry["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError("HS2 baseline changed; revalidate commodity selection before country selection.")
        months = [p for p in periods if p[:4] == year]
        rows = parse_hs2_batch(json.loads(path.read_text()), port, months)
        for row in rows:
            hs2 = row["hs2_code"]
            if hs2 in hs2_codes:
                key = (port, hs2, row["period"])
                if key in seen:
                    raise ValueError("Duplicate monthly HS2 baseline record.")
                seen.add(key)
                baseline[port, hs2, year] += row["gen_val_mo"]
        sources.append({"path": entry["path"], "sha256": entry["sha256"]})
    if actual_files != expected_files or seen != {(p, h, m) for p in ports for h in hs2_codes for m in periods}:
        raise ValueError("The frozen port-HS2 monthly baseline is incomplete.")
    return dict(baseline), sources, len(seen)


def run(refresh: bool = False) -> None:
    settings = json.loads(CONFIG.read_text(encoding="utf-8"))
    expected = {"top_n": 15, "ports_file": "config/selected_ports.json", "hs2_file": "config/selected_hs2.json",
                "metric": "aggregate_general_import_value_usd",
                "source_measure": "December GEN_VAL_YR, reconciled to the sum of monthly GEN_VAL_MO",
                "eligibility": "individual Census Schedule C countries and areas", "tie_breaker": "country_code_ascending"}
    if any(settings.get(k) != v for k, v in expected.items()) or type(settings.get("top_n")) is not int:
        raise ValueError("Use the fixed 15-country selection rule and supported scope.")
    periods = get_mvp_months(CONFIG)
    years = sorted({p[:4] for p in periods})
    if not periods[0].endswith("-01") or not periods[-1].endswith("-12") or len(periods) != 12 * len(years):
        raise ValueError("December YTD selection requires complete calendar years.")
    port_path, hs2_path = ROOT / settings["ports_file"], ROOT / settings["hs2_file"]
    port_scope, hs2_scope = json.loads(port_path.read_text()), json.loads(hs2_path.read_text())
    ports, hs2_codes = port_scope["ports"], hs2_scope["hs2_codes"]
    if hs2_scope["ports"] != ports or len(set(ports)) != len(ports) or len(set(hs2_codes)) != len(hs2_codes):
        raise ValueError("Port and HS2 scope lists are inconsistent or contain duplicates.")
    if not 10 <= len(ports) <= 15 or not 15 <= len(hs2_codes) <= 20:
        raise ValueError("Use the saved 10–15 ports and 15–20 HS2 groups.")
    if any(scope[k] != settings[k] for scope in (port_scope, hs2_scope) for k in ("start_month", "end_month")):
        raise ValueError("All scope selections must use the same selection period.")
    baseline, baseline_sources, monthly_rows = load_baseline(periods, ports, hs2_codes)
    denominator = sum(baseline.values())
    if denominator != hs2_scope["selected_import_value_usd"]:
        raise ValueError("Country coverage denominator differs from the frozen HS2 selection.")
    label = f"{years[0]}_{years[-1]}"
    raw_dir = ROOT / "data" / "raw" / f"country_ranking_{label}"
    batches = [(p, y) for p in ports for y in years]
    missing = [(p, y) for p, y in batches if refresh or not (raw_dir / p / f"{y}.json").is_file()]
    load_dotenv(ROOT / ".env")
    key = os.getenv("CENSUS_API_KEY", "").strip()
    if missing and not key:
        raise RuntimeError("Set CENSUS_API_KEY in the local .env; do not share it.")
    records, checks, sources = [], [], []
    with requests.Session() as session:
        catalog, catalog_source = load_catalog(session)
        for index, (port, year) in enumerate(batches, 1):
            path = raw_dir / port / f"{year}.json"
            cached = path.is_file() and not refresh
            payload = json.loads(path.read_text()) if cached else fetch_batch(session, port, year, hs2_codes, key)
            rows, world = parse_batch(payload, port, year, hs2_codes)
            checks.extend(reconcile(rows, world, baseline, port, year))
            if not cached:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            records.extend(rows)
            sources.append({"port_code": port, "year": year, "path": path.relative_to(ROOT).as_posix(),
                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            print(f"[{index}/{len(batches)}] port {port}, {year}: {len(rows)} country-HS2 records ({'cache' if cached else 'download'})", flush=True)
            if not cached:
                time.sleep(0.2)
    ranked = rank_records(records, catalog, years, ports, hs2_codes, denominator)
    selected = ranked[:15]
    if len(selected) != 15 or any(r["total_import_value_usd"] <= 0 for r in selected):
        raise ValueError("Exactly 15 positive-value eligible origin countries are required.")
    chosen_value = sum(r["total_import_value_usd"] for r in selected)
    completed = datetime.now(timezone.utc).isoformat()
    selection = {**settings, "selected_at_utc": completed, "ports": ports, "hs2_codes": hs2_codes,
                 "country_codes": [r["country_code"] for r in selected],
                 "selected_import_value_usd": chosen_value, "all_country_import_value_in_frozen_scope_usd": denominator,
                 "country_coverage_pct": round(chosen_value / denominator * 100, 6),
                 "ranking_evidence": f"reports/country_ranking_{label}.csv",
                 "selected_ports_sha256": hashlib.sha256(port_path.read_bytes()).hexdigest(),
                 "selected_hs2_sha256": hashlib.sha256(hs2_path.read_bytes()).hexdigest()}
    selection_path = ROOT / "config" / "selected_countries.json"
    if selection_path.is_file():
        previous = json.loads(selection_path.read_text())
        if any(previous.get(k) != selection[k] for k in ("country_codes", "ports", "hs2_codes")):
            raise ValueError("The saved scope would change; review and archive the previous selection before replacing it.")
    chosen_codes = set(selection["country_codes"])
    covered = defaultdict(int)
    for row in records:
        if row["country_code"] in chosen_codes:
            covered[row["port_code"], row["hs2_code"]] += row["annual_import_value_usd"]
    cell_totals = defaultdict(int)
    for (port, hs2, year), value in baseline.items():
        cell_totals[port, hs2] += value
    cell_coverage = [{"port_code": p, "hs2_code": h, "selected_country_import_value_usd": covered[p, h],
                      "all_country_import_value_usd": total,
                      "coverage_pct": round(covered[p, h] / total * 100, 6) if total else None}
                     for (p, h), total in sorted(cell_totals.items())]
    write_csv(ROOT / "config" / "countries.csv", selected)
    write_csv(ROOT / "reports" / f"country_ranking_{label}.csv", ranked)
    write_csv(ROOT / "reports" / "country_coverage_by_port_hs2.csv", cell_coverage)
    write_csv(ROOT / "data" / "processed" / f"country_port_hs2_annual_totals_{label}.csv", records)
    selection_path.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    evidence = {"completed_at_utc": completed, "selection_settings": settings, "source_endpoint": API_URL,
                "request_get_fields": GET_FIELDS, "request_filters": {"MONTH": "12", "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"},
                "request_country_filter": "unfiltered country dimension; total rows excluded from ranks",
                "year_to_date_rule": "December GEN_VAL_YR is full-year value; never sum YTD across months",
                "country_eligibility": "all observed individual Schedule C countries/areas, without nationality exclusions",
                "batch_count": len(batches), "years": years, "ports": ports, "hs2_codes": hs2_codes,
                "validated_monthly_baseline_rows": monthly_rows, "reconciled_port_hs2_years": len(checks),
                "country_port_hs2_year_rows": len(records), "ranked_country_count": len(ranked),
                "selected_country_count": 15, "duplicate_business_keys": 0,
                "world_total_rows_excluded_from_ranks": len(checks), "missing_values_converted_to_zero": False,
                "selected_import_value_usd": chosen_value, "all_country_import_value_in_frozen_scope_usd": denominator,
                "country_coverage_pct": selection["country_coverage_pct"],
                "optimality_rule": "top 15 non-overlapping country totals maximize aggregate retained value for fixed cardinality",
                "cutoff_country_value_usd": selected[-1]["total_import_value_usd"],
                "next_country_value_usd": ranked[15]["total_import_value_usd"] if len(ranked) > 15 else None,
                "cutoff_tie": len(ranked) > 15 and ranked[15]["total_import_value_usd"] == selected[-1]["total_import_value_usd"],
                "annual_reconciliation_checks": checks, "country_reference": catalog_source,
                "source_files": sources, "monthly_baseline_source_files": baseline_sources,
                "selected_ports_sha256": selection["selected_ports_sha256"], "selected_hs2_sha256": selection["selected_hs2_sha256"]}
    (ROOT / "reports" / "country_selection_evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    valid_coverages = [r["coverage_pct"] for r in cell_coverage if r["coverage_pct"] is not None]
    lines = ["# Origin-country selection results", "",
             f"Selected exactly **15 Census origin countries/areas** using aggregate general import value "
             f"during {periods[0]} through {periods[-1]}, within the frozen {len(ports)} ports and {len(hs2_codes)} HS2 groups.", "",
             f"Selected-country value: **${chosen_value:,}**. All-country value within the same scope: "
             f"**${denominator:,}**. Coverage: **{selection['country_coverage_pct']:.2f}%**.", "",
             "```text", f"Coverage = {chosen_value:,} / {denominator:,} × 100 = {selection['country_coverage_pct']:.6f}%", "```", "",
             f"Ranked {len(ranked)} observed individual countries/areas. The top 15 maximize total retained "
             "import value because country contributions do not overlap. Equal-value ties use ascending country codes.", "",
             "| Rank | Country code | Country/area | 2019–2023 import value (USD) | Cumulative coverage |",
             "| --- | --- | --- | ---: | ---: |"]
    for row in selected:
        name = row["country_name"].replace("|", "/").replace("\n", " ")
        lines.append(f"| {row['rank']} | {row['country_code']} | {name} | ${row['total_import_value_usd']:,} | {row['cumulative_share_pct']:.2f}% |")
    lines.extend(["", "## Method and validation", "",
                  f"Used {len(batches)} port-year batches of December `GEN_VAL_YR`. Each of the "
                  f"{len(checks):,} port–HS2–year totals matches both the country-detail sum and "
                  f"the sum of its 12 saved monthly `GEN_VAL_MO` values ({monthly_rows:,} monthly baseline observations). "
                  "This is a full-year selection calculation, not a download or validation of monthly country detail.", "",
                  "All-country total rows are used for reconciliation and excluded from country ranks. "
                  "Only individual Schedule C codes are eligible; Census countries/areas are the reporting units, "
                  "so separate trade areas retain their own codes. Missing records were not zero-filled.", "",
                  f"Overall coverage is value-weighted and can differ across series. Coverage across the "
                  f"{len(cell_coverage)} port–HS2 cells ranges from {min(valid_coverages):.2f}% to {max(valid_coverages):.2f}%; "
                  "inspect `reports/country_coverage_by_port_hs2.csv` before interpreting individual series.", "",
                  "Keep the same 15 codes for every month of the full January 2019–December 2025 MVP. "
                  "The 2024–2025 data did not influence selection. This completes scope selection; monthly "
                  "country-level extraction, series-completeness checks, and modeling are subsequent work.", "",
                  "## Files to share", "",
                  "- `config/countries.csv`: the 15 selected countries and ranking evidence.",
                  "- `config/selected_countries.json`: the fixed country list and complete scope.",
                  f"- `reports/country_ranking_{label}.csv`: all eligible countries ranked.",
                  "- `reports/country_selection_evidence.json`: reconciliations, source hashes, and cutoff evidence.",
                  "- `reports/country_coverage_by_port_hs2.csv`: coverage differences across series.", "",
                  "API keys and authenticated request URLs are not stored in results. Sources: "
                  "[Census variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html), "
                  "[trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf), "
                  "and [Schedule C](https://www.census.gov/foreign-trade/schedules/c/countrycode.html).", ""])
    (ROOT / "reports" / "country_selection_summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSelected exactly 15 origin countries; coverage within frozen scope: {selection['country_coverage_pct']:.2f}%")
    for row in selected:
        print(f"{row['rank']:2}. {row['country_code']} {row['country_name']}: ${row['total_import_value_usd']:,}")
    print("Saved countries.csv, selected_countries.json, full ranking, coverage detail, summary, and evidence.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download revised country responses instead of using the cache.")
    args = parser.parse_args()
    try:
        run(refresh=args.refresh)
    except KeyboardInterrupt:
        raise SystemExit("Country ranking interrupted; validated batches remain cached.") from None
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(f"Country ranking stopped: {error}") from None


if __name__ == "__main__":
    main()
