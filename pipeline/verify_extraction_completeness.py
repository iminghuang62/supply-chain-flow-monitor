"""Independently audit saved extraction outputs; no rerun, credentials, API or SQL.

python -m pipeline.verify_extraction_completeness
Writes only the two Phase 5.6 reports; a failed audit exits nonzero.
"""

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from pipeline import extract_mvp as extractor
from pipeline.freeze_scope import freeze_scope
from pipeline.plan_extraction import build_request_manifest, MANIFEST_PATH
from pipeline.scope import ROOT

BASELINE = Path("reports/phase5_extraction_results.json")
RESULTS = Path("reports/phase5_completeness_results.json")
REPORT = Path("reports/phase5_completeness_verification.md")


def sha(content):
    return hashlib.sha256(content).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_local(root, relative):
    """Read only approved, regular paths within this snapshot, never symlinks."""
    path = root / relative
    require(path.resolve().is_relative_to(root.resolve())
            and not any(p.is_symlink() for p in (path, *path.parents)),
            "Unsafe source path; no input read.")
    return path.read_bytes()


def load_inputs(root):
    scope, _ = freeze_scope(root=root, check_only=True)
    manifest_bytes = read_local(root, MANIFEST_PATH)
    manifest = build_request_manifest(scope)
    require(manifest_bytes == extractor.json_bytes(manifest), "Manifest differs from frozen scope.")
    baseline_bytes = read_local(root, BASELINE)
    baseline = json.loads(baseline_bytes)
    require(baseline["status"] == "complete" and baseline["scope_sha256"] == scope.sha256
            and baseline["request_manifest"]["sha256"] == sha(manifest_bytes), "Baseline scope mismatch.")
    planned = {b["batch_id"]: b for b in manifest["batches"]}
    inventory = {b["batch_id"]: b for b in baseline["batches"]}
    require(len(inventory) == len(baseline["batches"]) and set(inventory) == set(planned),
            "Baseline batch coverage mismatch.")
    for identity, batch in inventory.items():
        require(set(batch["files"]) == set(planned[identity]["files"])
                and all(info["path"] == planned[identity]["files"][kind]
                        for kind, info in batch["files"].items()), "Unsafe or mismatched inventory path.")
    reference = baseline["execution"]
    require(re.fullmatch(r"[0-9a-f]{32}", reference["run_id"]) is not None, "Invalid source run ID.")
    path = Path(reference["report_path"])
    require(path.parent == Path("reports/generated/mvp_extraction")
            and re.fullmatch(r"run_[0-9]{8}T[0-9]{12}Z_" + reference["run_id"] + r"\.json", path.name),
            "Unsafe execution report path.")
    execution_bytes = read_local(root, path)
    require(sha(execution_bytes) == reference["report_sha256"], "Original execution report checksum mismatch.")
    execution = json.loads(execution_bytes)
    require(execution["extraction_run_id"] == reference["run_id"]
            and execution["plan"]["scope_sha256"] == scope.sha256, "Original execution scope mismatch.")
    return scope, manifest, baseline, execution, {
        "manifest_sha256": sha(manifest_bytes), "baseline_sha256": sha(baseline_bytes),
        "execution_report_path": path.as_posix(), "execution_report_sha256": sha(execution_bytes),
        "execution_run_id": reference["run_id"]}


def inspect_batch(root, scope, planned, inventory, outcome):
    """Read and compare every representation without invoking the extractor run/load."""
    issues, contents, hashes = [], {}, {}
    def check(condition, code):
        if not condition:
            issues.append(code)
    for kind, path in planned["files"].items():
        try:
            contents[kind] = read_local(root, path)
        except (OSError, ValueError):
            issues.append("missing_or_unsafe_" + kind)
            continue
        hashes[path] = {"sha256": sha(contents[kind]), "bytes": len(contents[kind])}
        expected = inventory["files"][kind]
        check(hashes[path] == {"sha256": expected["sha256"], "bytes": expected["bytes"]},
              "inventory_mismatch_" + kind)
    result = {"batch_id": planned["batch_id"], "period": planned["period"],
              "port_code": planned["request_parameters"]["PORT"], "status": "failed",
              "data_status": None, "raw_rows": None, "processed_rows": None,
              "quality_flagged_rows": None, "issues": issues}
    if len(contents) != 3:
        return result, hashes
    try:
        payload = json.loads(contents["raw_json"])
        metadata = json.loads(contents["metadata_json"])
        batch = extractor.Batch(result["period"], result["port_code"], scope.hs2_codes)
        params = extractor.request_params(scope, batch)
        check(metadata["scope_sha256"] == scope.sha256 and metadata["scope_version"] == scope.scope_version,
              "metadata_scope_mismatch")
        check(metadata["request"] == params and metadata["endpoint"] == extractor.API_URL,
              "metadata_request_mismatch")
        check(metadata["payload_sha256"] == sha(contents["raw_json"]), "raw_metadata_checksum_mismatch")
        records = extractor.parse_payload(payload, scope, batch, status=metadata["http_status"])
        # Reuse the established scope/value rules, but independently read and compare
        # raw, CSV, metadata, inventory and original execution; never regenerate CSVs.
        raw_rows = 0 if metadata["http_status"] == 204 else len(payload) - 1
        reader = csv.DictReader(io.StringIO(contents["processed_csv"].decode("utf-8"), newline=""))
        check(reader.fieldnames == list(extractor.OUTPUT_FIELDS), "csv_header_mismatch")
        rows = list(reader)
        expected_rows = [{key: "" if row[key] is None else str(row[key]) for key in extractor.OUTPUT_FIELDS}
                         for row in records]
        check(rows == expected_rows, "raw_csv_content_mismatch")
        keys = [(row.get("period"), row.get("port_code"), row.get("country_code"), row.get("hs2_code")) for row in rows]
        check(len(keys) == len(set(keys)), "duplicate_csv_business_keys")
        count, flags = len(records), sum(bool(row["quality_flags"]) for row in records)
        data_status = "observed_rows" if count else "no_data"
        result.update(raw_rows=raw_rows, processed_rows=len(rows), quality_flagged_rows=flags, data_status=data_status)
        check(raw_rows == count == len(rows) == metadata["row_count"] == inventory["rows"], "row_count_mismatch")
        check(metadata["data_status"] == inventory["data_status"] == data_status, "data_status_mismatch")
        check(inventory["quality_flagged_rows"] == flags, "inventory_quality_count_mismatch")
        check(metadata["retrieved_at_utc"] == inventory["retrieved_at_utc"]
              and metadata.get("extraction_run_id") == inventory["source_extraction_run_id"], "inventory_source_mismatch")
        if outcome is None:
            issues.append("missing_execution_outcome")
        else:
            check(outcome["status"] == "complete" and outcome["batch_id"] == planned["batch_id"]
                  and outcome["period"] == batch.period and outcome["port_code"] == batch.port_code
                  and outcome["hs2_codes"] == list(scope.hs2_codes)
                  and outcome["request_parameters"] == params and outcome["files"] == planned["files"],
                  "execution_request_or_status_mismatch")
            check(outcome["raw_rows"] == raw_rows and outcome["rows"] == outcome["processed_rows"] == count
                  and outcome["quality_flagged_rows"] == flags and outcome["data_status"] == data_status,
                  "execution_count_or_data_status_mismatch")
            check(outcome["raw_file_bytes"] == len(contents["raw_json"])
                  and outcome["processed_file_bytes"] == len(contents["processed_csv"]), "execution_size_mismatch")
            source = outcome["source"]
            check(source["payload_sha256"] == metadata["payload_sha256"]
                  and source["http_status"] == metadata["http_status"]
                  and source["retrieved_at_utc"] == metadata["retrieved_at_utc"]
                  and source["extraction_run_id"] == metadata.get("extraction_run_id"), "execution_source_mismatch")
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, csv.Error):
        issues.append("invalid_raw_csv_or_metadata")
    result["status"] = "validated" if not issues else "failed"
    return result, hashes


def audit(root, scope, manifest, baseline, execution, references):
    issues, results, file_hashes = [], [], {}
    planned_ids = {b["batch_id"] for b in manifest["batches"]}
    outcomes = {b["batch_id"]: b for b in execution["batches"]}
    if len(outcomes) != len(execution["batches"]) or set(outcomes) != planned_ids:
        issues.append("execution_batch_coverage_mismatch")
    if execution["status"] != "complete" or execution["full_mvp_complete"] is not True \
            or execution.get("failed_batch") or execution.get("active_batch"):
        issues.append("execution_not_complete")
    if extractor.run_totals(execution) != execution["totals"] or execution["totals"] != baseline["execution"]["totals"]:
        issues.append("execution_totals_mismatch")
    inventory = {b["batch_id"]: b for b in baseline["batches"]}
    for planned in manifest["batches"]:
        result, hashes = inspect_batch(root, scope, planned, inventory[planned["batch_id"]], outcomes.get(planned["batch_id"]))
        results.append(result)
        file_hashes.update(hashes)
    # A second read detects source changes during the audit. No input is repaired.
    for path, original in file_hashes.items():
        try:
            content = read_local(root, path)
            require({"sha256": sha(content), "bytes": len(content)} == original, "changed")
        except (OSError, ValueError):
            issues.append("input_changed_during_audit")
            break
    coverage = [{"period": month, "expected_ports": len(scope.ports),
                 "validated_ports": sum(r["period"] == month and r["status"] == "validated" for r in results)}
                for month in scope.months]
    totals = {"planned_batches": len(results), "validated_batches": sum(r["status"] == "validated" for r in results),
              "failed_batches": sum(r["status"] != "validated" for r in results),
              "confirmed_no_data_batches": sum(r["status"] == "validated" and r["data_status"] == "no_data" for r in results),
              "raw_rows": sum(r["raw_rows"] or 0 for r in results),
              "processed_rows": sum(r["processed_rows"] or 0 for r in results),
              "quality_flagged_rows": sum(r["quality_flagged_rows"] or 0 for r in results),
              "files_read": len(file_hashes), "saved_bytes": sum(f["bytes"] for f in file_hashes.values())}
    if totals["raw_rows"] != execution["totals"]["raw_rows_known_total"] \
            or totals["processed_rows"] != execution["totals"]["processed_rows"] \
            or totals["quality_flagged_rows"] != execution["totals"]["quality_flagged_rows"]:
        issues.append("dataset_execution_count_mismatch")
    if totals["files_read"] != len(results) * 3 or totals["saved_bytes"] != baseline["saved_files"]["combined_bytes"]:
        issues.append("dataset_file_count_or_size_mismatch")
    if any(row["validated_ports"] != row["expected_ports"] for row in coverage):
        issues.append("incomplete_month_port_coverage")
    return {"phase": "5.6", "status": "complete" if not issues and not totals["failed_batches"] else "failed",
            "verified_at_utc": datetime.now(timezone.utc).isoformat(), "scope_sha256": scope.sha256,
            "references": references, "totals": totals, "global_issues": issues,
            "monthly_coverage": coverage, "batches": results,
            "input_fingerprint_sha256": sha(json.dumps(file_hashes, sort_keys=True, separators=(",", ":")).encode()),
            "inputs_unchanged_during_audit": "input_changed_during_audit" not in issues,
            "http_calls": 0, "mysql_accessed": False, "phase5_7_pending": True}


def report_markdown(result):
    t = result["totals"]
    date = datetime.fromisoformat(result["verified_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    problems = [f"- {r['batch_id']}: {', '.join(r['issues'])}" for r in result["batches"] if r["issues"]]
    problems += [f"- {issue}" for issue in result["global_issues"]]
    return f"""# Phase 5.6 extraction completeness verification

Result: **{result['status'].upper()}**. Verified {date} (America/Los_Angeles).
An independent file audit compared the frozen request manifest, raw JSON,
metadata, processed CSVs, reviewed Phase 5.4 inventory and original execution
report. It did not rerun extraction, rewrite data, read credentials, call the
API or access MySQL. [Machine-readable results](phase5_completeness_results.json)
contain all batch outcomes, monthly coverage, reference hashes and issues.

| Check | Result |
| --- | ---: |
| Planned / validated batches | {t['planned_batches']:,} / {t['validated_batches']:,} |
| Failed or unexplained batches | {t['failed_batches']:,} |
| Confirmed no-data batches | {t['confirmed_no_data_batches']:,} |
| Raw / processed records | {t['raw_rows']:,} / {t['processed_rows']:,} |
| Quality-flagged records | {t['quality_flagged_rows']:,} |
| Files read | {t['files_read']:,} |
| Saved bytes | {t['saved_bytes']:,} |
| HTTP calls | 0 |

Every month must have a validated outcome for every frozen port. Raw payloads
are parsed using the established extraction scope/value rules; the independent
audit compares CSV headers and every field against those parsed rows, preserving
missing weights as empty fields and reported zeros as 0. It checks business-key
uniqueness, source provenance, detailed HS2 filters, file checksums, row counts,
status and the execution totals. Empty results count as confirmed no-data only
when a valid 204/null or 200/header-only response agrees with the saved metadata,
CSV and original execution outcome. A missing file is never treated as no-data.

No rows are excluded by this extraction parser: any invalid raw row fails its
batch. For a successful audit, raw = parsed = CSV = metadata = inventory =
execution counts, with zero unexplained exclusions. Each parsed row belongs to
its manifest month and port, so validated disjoint batches cannot share a
business key. Absent country/HS2 combinations are not invented as zeros; the
possible-key ceiling is not an expected observed row count.

All readable dataset files are hashed again at the end to detect changes during
the audit. Current dataset fingerprint: `{result['input_fingerprint_sha256']}`.
This verifies the local snapshot; it does not prove Census has never revised
historical data or guarantee every possible observation was published.

## Issues

{chr(10).join(problems) if problems else 'None. All planned batch outcomes and month-port coverage are explained.'}

## Reproduction and handoff

```bash
python -m pipeline.verify_extraction_completeness
```

The command reads only the manifest-listed dataset and reviewed references,
and writes these two reports. It requires the matching local Phase 5.4 caches
and original ignored execution report, which a Git clone does not include.
Failed data checks produce an issue report and nonzero exit status; invalid
planning/reference inputs stop before reports are replaced. No automatic repair
or replacement download occurs. Earlier extraction/resume evidence is preserved.
Files outside the manifest (such as ranking data and samples) are not inputs.
Phase 5.7's final handoff, Phase 6's detailed quality audit and Phase 7's full
MySQL load remain pending.
"""


def run(*, root=ROOT):
    root = Path(root)
    inputs = load_inputs(root)
    result = audit(root, *inputs)
    extractor.atomic_write(root / RESULTS, extractor.json_bytes(result))
    extractor.atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 5.6 {result['status']}: {result['totals']['validated_batches']:,}/"
          f"{result['totals']['planned_batches']:,} batches; see {REPORT}.")
    require(result["status"] == "complete", "Completeness audit failed; review the saved issues.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Completeness audit stopped; review saved issues or local reference files. "
                         "No data repaired or downloaded; private details omitted.") from None


if __name__ == "__main__":
    main()
