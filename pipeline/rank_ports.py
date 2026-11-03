"""Rank Census import ports by monthly import value in the selection period.

Run from the project root with ``python -m pipeline.rank_ports``. Raw responses
are cached for reproducibility. Credentials and authenticated URLs are never
included in the saved evidence or error messages.
"""

import argparse
import csv
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

from pipeline.date_range import get_mvp_months


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "port_selection.json"
API_URL = "https://api.census.gov/data/timeseries/intltrade/imports/porths"
GET_FIELDS = "PORT,PORT_NAME,GEN_VAL_MO"


def parse_month(payload: object, period: str) -> tuple[list[dict], int | None]:
    """Validate one all-country/all-commodity response at port-month grain."""
    if not isinstance(payload, list) or len(payload) < 2:
        raise ValueError(f"No usable data for {period}.")
    headers = payload[0]
    required = {"PORT", "PORT_NAME", "GEN_VAL_MO", "time"}
    if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
        raise ValueError(f"Invalid column names for {period}.")
    if len(set(headers)) != len(headers) or not required.issubset(headers):
        raise ValueError(f"Missing or duplicate columns for {period}.")

    records = []
    seen = set()
    national_total = None
    for values in payload[1:]:
        if not isinstance(values, list) or len(values) != len(headers):
            raise ValueError(f"Malformed row for {period}.")
        row = dict(zip(headers, values))
        port = row["PORT"]
        if not isinstance(port, str) or port in seen:
            raise ValueError(f"Invalid or duplicate port-month for {period}.")
        seen.add(port)
        if row["time"] != period:
            raise ValueError(f"Unexpected month in response for {period}.")
        for field in ("CTY_CODE", "I_COMMODITY"):
            if field in row and row[field] != "-":
                raise ValueError(f"Unexpected country/commodity detail for {period}.")
        value_text = row["GEN_VAL_MO"]
        if not isinstance(value_text, str) or not value_text.isascii() or not value_text.isdigit():
            raise ValueError(f"Invalid or negative import value for {period}.")
        value = int(value_text)
        if port == "-":
            national_total = value
            continue
        if len(port) != 4 or not port.isascii() or not port.isdigit():
            raise ValueError(f"Unexpected port-code format for {period}.")
        name = row["PORT_NAME"]
        if name is not None and not isinstance(name, str):
            raise ValueError(f"Unexpected port-name format for {period}.")
        name_missing = name is None or not name.strip()
        if name_missing:
            name = f"PORT {port} (name not supplied)"
        records.append({
            "period": period,
            "port_code": port,
            "port_name": name,
            "gen_val_mo": value,
            "port_name_missing": name_missing,
        })

    if not records:
        raise ValueError(f"No individual ports for {period}.")
    if national_total is not None:
        if sum(row["gen_val_mo"] for row in records) != national_total:
            raise ValueError(f"Port totals do not reconcile to the national total for {period}.")
    return records, national_total


def rank_records(records: list[dict], periods: list[str]) -> list[dict]:
    """Aggregate integer dollar values and rank with a stable code tie-break."""
    allowed = set(periods)
    seen = set()
    totals = {}
    years = sorted({period[:4] for period in periods})
    for row in records:
        period = row["period"]
        code = row["port_code"]
        if period not in allowed or (code, period) in seen:
            raise ValueError("Duplicate port-month or date outside the selection window.")
        seen.add((code, period))
        total = totals.setdefault(code, {
            "port_code": code,
            "port_name": row["port_name"],
            "total_gen_val_mo": 0,
            "months_observed": 0,
            "months_without_port_name": 0,
            **{f"gen_val_{year}": 0 for year in years},
        })
        if not row.get("port_name_missing", False):
            total["port_name"] = row["port_name"]
        total["total_gen_val_mo"] += row["gen_val_mo"]
        total[f"gen_val_{period[:4]}"] += row["gen_val_mo"]
        total["months_observed"] += 1
        total["months_without_port_name"] += int(row.get("port_name_missing", False))
    if {period for _, period in seen} != allowed:
        raise ValueError("One or more selection months have no port records.")
    ranked = sorted(totals.values(), key=lambda row: (-row["total_gen_val_mo"], row["port_code"]))
    return [{"rank": rank, **row} for rank, row in enumerate(ranked, 1)]


def fetch_month(session: requests.Session, period: str, key: str) -> list:
    params = {"get": GET_FIELDS, "time": period, "key": key}
    for attempt in range(3):
        try:
            response = session.get(API_URL, params=params, timeout=60, allow_redirects=False)
        except requests.RequestException:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"Network request failed for {period}; URL omitted.") from None
        if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        if response.status_code != 200:
            raise RuntimeError(f"Census returned HTTP {response.status_code} for {period}; response omitted.")
        if key in response.text:
            raise RuntimeError("Response unexpectedly contains a credential; it was not saved.")
        try:
            payload = response.json()
        except ValueError:
            raise RuntimeError(f"Census returned non-JSON data for {period}; response omitted.") from None
        parse_month(payload, period)
        return payload
    raise RuntimeError(f"Could not retrieve {period}.")


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(refresh: bool = False) -> None:
    settings = json.loads(CONFIG.read_text(encoding="utf-8"))
    periods = get_mvp_months(CONFIG)
    top_n = settings.get("top_n")
    if type(top_n) is not int or not 10 <= top_n <= 15:
        raise ValueError("top_n must be an integer between 10 and 15.")
    if settings.get("metric") != "GEN_VAL_MO":
        raise ValueError("This ranking supports GEN_VAL_MO only.")
    if settings.get("tie_breaker") != "port_code_ascending":
        raise ValueError("Use port_code_ascending to resolve equal-value ranks.")
    if any(settings.get(field) != value for field, value in {
        "port_scope": "all Census import ports, including sea, air, and land",
        "commodity_scope": "all commodities",
        "country_scope": "all countries",
    }.items()):
        raise ValueError("This query requires the configured all-port/all-country/all-commodity scope.")

    label = f"{periods[0][:4]}_{periods[-1][:4]}"
    raw_dir = ROOT / "data" / "raw" / f"port_ranking_{label}"
    missing = [p for p in periods if refresh or not (raw_dir / f"{p}.json").is_file()]
    load_dotenv(ROOT / ".env")
    key = os.getenv("CENSUS_API_KEY", "").strip()
    if missing and not key:
        raise RuntimeError("Set CENSUS_API_KEY in your local .env before downloading. Do not share the key.")

    raw_dir.mkdir(parents=True, exist_ok=True)
    records = []
    sources = []
    checks = []
    with requests.Session() as session:
        for index, period in enumerate(periods, 1):
            path = raw_dir / f"{period}.json"
            cached = path.is_file() and not refresh
            if cached:
                payload = json.loads(path.read_text(encoding="utf-8"))
            else:
                payload = fetch_month(session, period, key)
            monthly, national = parse_month(payload, period)
            if not cached:
                path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            records.extend(monthly)
            sources.append({
                "period": period,
                "path": path.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
            checks.append({
                "period": period,
                "port_count": len(monthly),
                "sum_port_gen_val_mo": sum(row["gen_val_mo"] for row in monthly),
                "national_gen_val_mo": national,
                "national_reconciliation": "passed" if national is not None else "national row not returned",
            })
            print(f"[{index}/{len(periods)}] {period}: {len(monthly)} ports ({'cache' if cached else 'download'})", flush=True)
            if not cached:
                time.sleep(0.2)

    ranked = rank_records(records, periods)
    if len(ranked) < top_n:
        raise ValueError("Fewer eligible ports than the requested selection size.")
    selected = ranked[:top_n]
    ranking_path = ROOT / "reports" / f"port_ranking_{label}.csv"
    write_csv(ranking_path, ranked)
    write_csv(ROOT / "data" / "processed" / f"port_monthly_totals_{label}.csv", records)
    if any(row["months_observed"] != len(periods) for row in selected):
        raise ValueError("A top-ranked port has missing months. Review the ranking before freezing a selection.")
    if any(row["total_gen_val_mo"] <= 0 for row in selected):
        raise ValueError("A selected port has no positive import value.")
    if any(row["months_without_port_name"] == len(periods) for row in selected):
        raise ValueError("A selected port has no supplied name in any month. Resolve its identity before selection.")

    all_value = sum(row["total_gen_val_mo"] for row in ranked)
    selected_value = sum(row["total_gen_val_mo"] for row in selected)
    completed = datetime.now(timezone.utc).isoformat()
    selection = {
        **settings,
        "selected_at_utc": completed,
        "ports": [row["port_code"] for row in selected],
        "ranking_evidence": ranking_path.relative_to(ROOT).as_posix(),
        "selected_import_value_usd": selected_value,
        "all_port_import_value_usd": all_value,
        "selected_value_coverage_pct": round(selected_value / all_value * 100, 6),
    }
    existing_path = ROOT / "config" / "selected_ports.json"
    if existing_path.is_file():
        existing = json.loads(existing_path.read_text(encoding="utf-8"))
        if existing.get("ports") != selection["ports"]:
            raise ValueError("The new ranking changes the saved port list. Review and archive the old selection before replacing it.")
    write_csv(ROOT / "config" / "ports.csv", selected)
    existing_path.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    evidence = {
        "completed_at_utc": completed,
        "selection_settings": settings,
        "source_endpoint": API_URL,
        "request_get_fields": GET_FIELDS,
        "request_time_values": periods,
        "expected_months": len(periods),
        "processed_months": len(checks),
        "port_month_rows": len(records),
        "ranked_port_count": len(ranked),
        "selected_port_count": len(selected),
        "selected_ports_all_months_present": True,
        "national_total_rows_excluded": sum(c["national_gen_val_mo"] is not None for c in checks),
        "duplicate_port_months": 0,
        "missing_values_converted_to_zero": False,
        "port_months_without_name": sum(row["port_name_missing"] for row in records),
        "port_codes_with_missing_names": sorted({row["port_code"] for row in records if row["port_name_missing"]}),
        "selected_import_value_usd": selected_value,
        "all_port_import_value_usd": all_value,
        "selected_value_coverage_pct": selection["selected_value_coverage_pct"],
        "monthly_checks": checks,
        "source_files": sources,
    }
    (ROOT / "reports" / "port_selection_evidence.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Port selection results",
        "",
        f"Selected the top {len(selected)} Census import ports by cumulative "
        f"`GEN_VAL_MO` from {periods[0]} through {periods[-1]}, inclusive.",
        "",
        f"All {len(periods)} months were processed. Each selected port has "
        f"{len(periods)} observed monthly totals. The ranking includes sea, air, "
        "and land ports, all commodities, and all countries.",
        "",
        f"Selected import value: **${selected_value:,}**. All-port import value: "
        f"**${all_value:,}**. Selection coverage: "
        f"**{selection['selected_value_coverage_pct']:.2f}%**.",
        "",
        "| Rank | Port code | Port name | 2019–2023 import value (USD) | Months |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for row in selected:
        name = row["port_name"].replace("|", "/").replace("\n", " ")
        lines.append(f"| {row['rank']} | {row['port_code']} | {name} | "
                     f"${row['total_gen_val_mo']:,} | {row['months_observed']} |")
    lines.extend([
        "",
        "## Evidence and interpretation",
        "",
        "- `config/ports.csv`: selected ports with ranks, annual values, and coverage counts.",
        "- `config/selected_ports.json`: the fixed port-code list and selection rule.",
        f"- `reports/port_ranking_{label}.csv`: every candidate port, including unselected ports.",
        "- `reports/port_selection_evidence.json`: monthly validation and raw-file SHA-256 hashes.",
        "- Raw responses are cached under `data/raw/`; authenticated request URLs are not saved.",
        "",
        "`GEN_VAL_MO` measures import value in dollars, not tonnage or container counts. "
        "National totals are excluded from candidate ranks. Do not add those totals "
        "to individual ports or mix country/commodity detail into the port totals.",
        "",
        f"Missing port names occurred in {evidence['port_months_without_name']} source rows. "
        "Those values are retained and flagged rather than dropped. See the "
        "evidence JSON and monthly CSV for the affected codes and observations.",
        "",
        "Selecting ports first fixes the scope for subsequent commodity and country "
        "selection, reduces extraction size, and gives both teammates identical inputs. "
        "The 2024–2025 outcomes do not influence this selection. Keep the list "
        "constant across the full 2019–2025 MVP before modeling.",
        "",
    ])
    (ROOT / "reports" / "port_selection_summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nSelected {len(selected)} ports; import-value coverage: {selection['selected_value_coverage_pct']:.2f}%")
    for row in selected:
        print(f"{row['rank']:2}. {row['port_code']} {row['port_name']}: ${row['total_gen_val_mo']:,}")
    print("Saved config/ports.csv, config/selected_ports.json, ranking CSV, selection evidence, and summary.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download fresh responses instead of using the raw cache.")
    args = parser.parse_args()
    try:
        run(refresh=args.refresh)
    except (ValueError, OSError, RuntimeError) as error:
        raise SystemExit(f"Port ranking stopped: {error}") from None


if __name__ == "__main__":
    main()
