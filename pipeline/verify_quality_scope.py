"""Phase 6.2: audit raw-row scope; preserve inputs and defer numeric acceptance.

python -m pipeline.verify_quality_scope
Writes scope reports and an ignored JSONL file for excluded/rejected raw rows.
"""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4
from zoneinfo import ZoneInfo

from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT

RESULTS = Path("reports/phase6_scope_results.json")
REPORT = Path("reports/phase6_scope_verification.md")
POLICY_VERSION = "scope_v1"
# Confirmed in the original Census sample and existing country-selection method.
# No unverified code, name pattern or nonmember is inferred to be an aggregate.
CONFIRMED_AGGREGATES = {"-": "confirmed_all_country_total"}


def code(value, width):
    return isinstance(value, str) and re.fullmatch(r"[0-9]{" + str(width) + r"}", value) is not None


def classify(row, scope, planned):
    """One outcome with all applicable reasons; no coercion or numeric checks."""
    reasons = []
    year, month = row.get("YEAR"), row.get("MONTH")
    year_ok, month_ok = code(year, 4), code(month, 2)
    month_ok = month_ok and 1 <= int(month) <= 12
    if not year_ok:
        reasons.append("invalid_year")
    if not month_ok:
        reasons.append("invalid_month")
    if year_ok and month_ok:
        period = year + "-" + month
        if period not in scope.months:
            reasons.append("outside_frozen_months")
        if period != planned["period"]:
            reasons.append("wrong_batch_month")
        if "time" in row and row["time"] != period:
            reasons.append("conflicting_time")
    port = row.get("PORT")
    if not code(port, 4):
        reasons.append("invalid_port_code")
    else:
        if port not in scope.ports:
            reasons.append("outside_frozen_ports")
        if port != planned["request_parameters"]["PORT"]:
            reasons.append("wrong_batch_port")
    hs2 = row.get("I_COMMODITY")
    if not code(hs2, 2):
        reasons.append("invalid_hs2_code")
    elif hs2 not in scope.hs2_codes:
        reasons.append("outside_frozen_hs2")
    if row.get("COMM_LVL") != "HS2":
        reasons.append("wrong_commodity_level")
    if row.get("SUMMARY_LVL") != "DET":
        reasons.append("wrong_summary_level")
    country = row.get("CTY_CODE")
    aggregate = CONFIRMED_AGGREGATES.get(country) if isinstance(country, str) else None
    if aggregate is None:
        if not code(country, 4):
            reasons.append("invalid_country_code")
        elif country not in scope.country_codes:
            reasons.append("outside_frozen_countries")
    if reasons:
        return "rejected", reasons
    if aggregate:
        return "excluded", [aggregate]
    return "scope_pass", []


def prepare(root):
    prepared = inputs.prepare(root)
    saved_bytes = inputs.read_local(root, inputs.RESULTS)
    saved = json.loads(saved_bytes)
    scope, manifest, baseline, _, references, fingerprint = prepared
    inputs.require(saved["status"] == "complete" and saved["scope_sha256"] == scope.sha256
                   and saved["dataset_fingerprint_sha256"] == fingerprint
                   and saved["references"] == references, "Phase 6.1 evidence does not approve this snapshot.")
    # Recheck in memory. Do not overwrite the historical 6.1 report or results.
    current = inputs.audit(root, *prepared)
    inputs.require(current["status"] == "complete" and current["totals"] == saved["totals"],
                   "Inputs changed or failed structural checks; review Phase 6.1 before classifying.")
    return scope, manifest, baseline, {
        "phase6_1_results_path": str(inputs.RESULTS), "phase6_1_results_sha256": inputs.sha(saved_bytes),
        "snapshot_rechecked_at_utc": current["checked_at_utc"], "references": references,
        "dataset_fingerprint_sha256": fingerprint, "expected_raw_rows": current["totals"]["raw_rows"]}


def audit(root, scope, manifest, baseline, preflight, exception_sink):
    batches, overall_reasons, observed = [], Counter(), {k: set() for k in ("months", "ports", "hs2", "countries")}
    inventory = {b["batch_id"]: b for b in baseline["batches"]}
    for planned in manifest["batches"]:
        entry = inventory[planned["batch_id"]]
        contents = {}
        for kind in ("raw_json", "metadata_json"):
            content = inputs.read_local(root, planned["files"][kind])
            ref = entry["files"][kind]
            inputs.require(inputs.sha(content) == ref["sha256"] and len(content) == ref["bytes"],
                           "Source changed after input verification; no scope approval produced.")
            contents[kind] = content
        payload = json.loads(contents["raw_json"])
        metadata = json.loads(contents["metadata_json"])
        raw_count, _ = inputs.raw_structure(payload, metadata["http_status"])
        counts, reasons = Counter(), Counter()
        for position, values in enumerate(payload[1:] if payload is not None else [], 1):
            row = dict(zip(payload[0], values))  # agreeing repeated headers were checked above
            outcome, row_reasons = classify(row, scope, planned)
            counts[outcome] += 1
            reasons.update(row_reasons)
            if outcome == "scope_pass":
                observed["months"].add(row["YEAR"] + "-" + row["MONTH"])
                observed["ports"].add(row["PORT"])
                observed["hs2"].add(row["I_COMMODITY"])
                observed["countries"].add(row["CTY_CODE"])
            else:
                exception_sink({"batch_id": planned["batch_id"], "source_path": planned["files"]["raw_json"],
                    "source_sha256": metadata["payload_sha256"], "source_row_number": position,
                    "outcome": outcome, "reasons": row_reasons, "raw_record": row})
        reconciled = raw_count == counts["scope_pass"] + counts["excluded"] + counts["rejected"]
        batches.append({"batch_id": planned["batch_id"], "raw_rows": raw_count,
            "scope_passing_rows": counts["scope_pass"], "excluded_rows": counts["excluded"],
            "rejected_rows": counts["rejected"], "reconciled": reconciled,
            "reason_counts": dict(sorted(reasons.items())), "source_path": planned["files"]["raw_json"],
            "source_sha256": metadata["payload_sha256"]})
        overall_reasons.update(reasons)
    # Include CSVs in the final fingerprint even though scope classification reads raw rows.
    files = {}
    for planned in manifest["batches"]:
        for relative in planned["files"].values():
            content = inputs.read_local(root, relative)
            files[relative] = {"sha256": inputs.sha(content), "bytes": len(content)}
    fingerprint = inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    totals = {"planned_batches": len(manifest["batches"]), "audited_batches": len(batches),
              **{key: sum(b[key] for b in batches) for key in
                 ("raw_rows", "scope_passing_rows", "excluded_rows", "rejected_rows")},
              "exception_records": sum(b["excluded_rows"] + b["rejected_rows"] for b in batches)}
    checks = {"all_batches_audited": len(batches) == len(manifest["batches"]),
              "each_batch_reconciles": all(b["reconciled"] for b in batches),
              "source_count_matches_6_1": totals["raw_rows"] == preflight["expected_raw_rows"],
              "dataset_unchanged": fingerprint == preflight["dataset_fingerprint_sha256"]}
    return {"phase": "6.2", "status": "complete" if all(checks.values()) else "failed",
        "quality_status": "pass" if not totals["rejected_rows"] else "fail",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(), "scope_sha256": scope.sha256,
        "policy_version": POLICY_VERSION, "confirmed_aggregate_codes": CONFIRMED_AGGREGATES,
        "preflight": preflight, "dataset_fingerprint_sha256": fingerprint,
        "totals": totals, "checks": checks, "reason_counts": dict(sorted(overall_reasons.items())),
        "observed_scope_passing_members": {k: len(v) for k, v in observed.items()}, "batches": batches,
        "http_calls": 0, "credentials_read": False, "mysql_accessed": False,
        "final_row_acceptance_complete": False, "phase6_3_through_6_7_pending": True}


def report_markdown(result):
    t, artifact = result["totals"], result["exception_artifact"]
    date = datetime.fromisoformat(result["checked_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    reasons = "\n".join(f"- {name}: {count:,}" for name, count in result["reason_counts"].items()) or "None."
    return f"""# Phase 6.2 scope and reporting-level verification

Audit: **{result['status'].upper()}**; scope quality: **{result['quality_status'].upper()}**.
Checked {date} (America/Los_Angeles). [Results](phase6_scope_results.json) record
all batch counts, reasons, source references, policy and checks.

| Outcome | Rows or batches |
| --- | ---: |
| Planned / audited batches | {t['planned_batches']:,} / {t['audited_batches']:,} |
| Raw data rows, excluding headers | {t['raw_rows']:,} |
| Scope-passing rows | {t['scope_passing_rows']:,} |
| Excluded confirmed aggregates | {t['excluded_rows']:,} |
| Rejected rows | {t['rejected_rows']:,} |

Every batch must reconcile: raw rows = scope-passing + excluded + rejected.
Each row has one scope outcome; reason counts can overlap and must not be
summed as row totals. Scope-passing does not mean final acceptance for MySQL.
The recorded observed member counts describe returned rows, not a requirement
that every possible country/HS2 combination be present.

## Classification policy

Policy `{POLICY_VERSION}` checks identifiers without trimming, padding or numeric
coercion. YEAR/MONTH must form a frozen month and match the requested batch;
optional time must agree. PORT must have four ASCII digits, belong to the frozen
15 ports and match the request. I_COMMODITY must have two ASCII digits and be
in the frozen 20 HS2 groups. COMM_LVL must be HS2; SUMMARY_LVL must be DET.
Individual CTY_CODE values must have four ASCII digits and be in the frozen
15-country list. Leading zeros remain part of the strings.

Partition, commodity and reporting-level failures take precedence over aggregate
exclusion. Only CTY_CODE='-' is currently confirmed as an excludable all-country
total, based on the original sample and documented selection method. It is
excluded only when the other partition/level checks pass. Unknown codes, name
patterns and non-DET groupings (including CGP) are not silently declared benign
aggregates: they are rejected for review. No other aggregate code is inferred.

The checker revalidates Phase 6.1 in memory, without replacing its evidence,
then checks raw files again while classifying and compares all 3,780 input
file fingerprints afterward. Current fingerprint:
`{result['dataset_fingerprint_sha256']}`.

## Reasons and retained evidence

{reasons}

Excluded/rejected raw records are saved locally in ignored
`{artifact['path']}`: **{artifact['records']:,} records**, {artifact['bytes']:,} bytes,
SHA-256 `{artifact['sha256']}`. An empty JSONL file means no exceptions occurred;
it does not mean evidence is missing. Records retain batch ID, source path and
checksum, one-based data-row position, disposition, reasons and raw_record JSON.
The run's UTC audit time is recorded in these results and applies to the artifact.
No passing-row CSV copy or final approved-input manifest is created in this step.

## Reproduction and next steps

```bash
python -m pipeline.verify_quality_scope
```

Use the matching local snapshot and original execution report plus the committed
6.1 evidence. Each execution creates a new ignored exception artifact and refreshes
only these two scope reports. Missing/changed inputs stop before classification
approval; there is no repair or replacement download. Scope rejections are
retained with reasons and cause nonzero exit after reports are saved. Structural
or reference failures stop before publishing new scope reports. The existing
raw/metadata/CSV files and historical reports remain unchanged. No credentials,
API requests, MySQL access or database IDs are used.

Phase 6.3 numeric/database checks, 6.4 duplicate/coverage profiling and 6.5-6.7
final evidence, reconciliation and quality approval remain pending. Reuse this
scope disposition when deciding final outcomes so an excluded/rejected source
row is not counted again. Phase 7 will map source references to database IDs
and persist audit records using the agreed schema.
"""


def run(*, root=ROOT):
    root = Path(root)
    prepared = prepare(root)
    relative = Path("reports/generated/phase6/scope") / uuid4().hex / "exceptions.jsonl"
    # A partial/failed classification never replaces the last published report.
    with TemporaryDirectory() as directory:
        temporary = Path(directory) / "exceptions.jsonl"
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            def sink(record):
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            result = audit(root, *prepared, sink)
        inputs.require(result["status"] == "complete", "Scope audit did not reconcile or inputs changed.")
        content = temporary.read_bytes()
    result["exception_artifact"] = {"path": relative.as_posix(), "sha256": inputs.sha(content),
                                    "bytes": len(content), "records": result["totals"]["exception_records"]}
    atomic_write(root / relative, content)
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 6.2 {result['status']}; scope quality {result['quality_status']}: "
          f"{result['totals']['scope_passing_rows']:,} scope-passing rows; see {REPORT}.")
    inputs.require(result["quality_status"] == "pass", "Scope rejections found; review the retained evidence.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Scope verification stopped. Review snapshot inputs or saved scope evidence; "
                         "private details omitted. No source data changed.") from None


if __name__ == "__main__":
    main()
