"""Phase 6.1: verify the saved snapshot and response structures without cleaning.

Run: python -m pipeline.verify_quality_inputs
Only the two Phase 6.1 reports are written; failed checks exit nonzero.
"""

from collections import Counter
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline import extract_mvp as extractor
from pipeline.verify_extraction_completeness import load_inputs, read_local, require, sha
from pipeline.scope import ROOT

HANDOFF = Path("reports/phase5_handoff_results.json")
RESULTS = Path("reports/phase6_input_results.json")
REPORT = Path("reports/phase6_input_verification.md")
REQUIRED_RAW_FIELDS = set(extractor.FIELDS) | {"YEAR", "MONTH", "COMM_LVL", "SUMMARY_LVL"}
REQUIRED_METADATA_FIELDS = {"scope_version", "scope_sha256", "endpoint", "request", "http_status",
                            "retrieved_at_utc", "payload_sha256", "row_count", "data_status"}


class StructureError(ValueError):
    """Static diagnostic code safe to retain in public audit output."""


def structure(condition, code):
    if not condition:
        raise StructureError(code)


def prepare(root):
    scope, manifest, baseline, execution, references = load_inputs(root)
    handoff_bytes = read_local(root, HANDOFF)
    handoff = json.loads(handoff_bytes)
    require(handoff["status"] == "complete" and handoff["phase5_complete"] is True
            and handoff["scope"]["sha256"] == scope.sha256, "Phase 5 handoff does not match frozen scope.")
    require(handoff["evidence"]["reports/phase5_request_manifest.json"]["sha256"] == references["manifest_sha256"]
            and handoff["evidence"]["reports/phase5_extraction_results.json"]["sha256"] == references["baseline_sha256"]
            and handoff["successful_extraction"]["report_sha256"] == references["execution_report_sha256"],
            "Phase 5 references changed; review the snapshot before auditing.")
    references = {**references, "handoff_path": str(HANDOFF), "handoff_sha256": sha(handoff_bytes)}
    return scope, manifest, baseline, execution, references, handoff["dataset_fingerprint_sha256"]


def raw_structure(payload, status):
    """Check table shape only; row-level domain and numeric policies follow later."""
    if type(status) is not int or status not in (200, 204):
        raise StructureError("invalid_http_status")
    if status == 204:
        structure(payload is None, "nonempty_204_payload")
        return 0, []
    structure(isinstance(payload, list) and bool(payload), "invalid_raw_table")
    header = payload[0]
    structure(isinstance(header, list) and bool(header)
            and all(isinstance(name, str) and bool(name) for name in header), "invalid_raw_header")
    structure(REQUIRED_RAW_FIELDS <= set(header), "missing_raw_fields")
    repeats = sorted(name for name, count in Counter(header).items() if count > 1)
    positions = {name: [i for i, value in enumerate(header) if value == name] for name in repeats}
    for row in payload[1:]:
        structure(isinstance(row, list) and len(row) == len(header), "invalid_raw_row_width")
        structure(all(all(row[i] == row[indexes[0]] for i in indexes) for indexes in positions.values()),
                "conflicting_repeated_raw_columns")
    return len(payload) - 1, repeats


def csv_structure(content):
    rows = csv.reader(io.StringIO(content.decode("utf-8"), newline=""), strict=True)
    header = next(rows, None)
    structure(header == list(extractor.OUTPUT_FIELDS), "invalid_processed_header")
    count = 0
    for row in rows:
        structure(len(row) == len(header), "invalid_processed_row_width")
        count += 1
    return count


def inspect_batch(root, scope, manifest, planned, inventory, outcome):
    issues, contents, hashes = [], {}, {}
    for kind, relative in planned["files"].items():
        try:
            content = read_local(root, relative)
        except (OSError, ValueError):
            issues.append("missing_unreadable_or_unsafe_" + kind)
            continue
        contents[kind] = content
        hashes[relative] = {"sha256": sha(content), "bytes": len(content)}
        expected = inventory["files"][kind]
        if hashes[relative] != {"sha256": expected["sha256"], "bytes": expected["bytes"]}:
            issues.append("checksum_or_size_mismatch_" + kind)
    result = {"batch_id": planned["batch_id"], "status": "failed", "raw_rows": None,
              "processed_rows": None, "data_status": None, "repeated_raw_columns": [], "issues": issues}
    if len(contents) != 3:
        return result, hashes
    try:
        metadata = json.loads(contents["metadata_json"])
        structure(isinstance(metadata, dict) and REQUIRED_METADATA_FIELDS <= set(metadata), "invalid_metadata_schema")
        params = {**manifest["shared_request_parameters"], **planned["request_parameters"]}
        if metadata["scope_version"] != scope.scope_version or metadata["scope_sha256"] != scope.sha256:
            issues.append("metadata_scope_mismatch")
        if metadata["endpoint"] != manifest["endpoint"] or metadata["request"] != params:
            issues.append("metadata_request_mismatch")
        if metadata["payload_sha256"] != sha(contents["raw_json"]):
            issues.append("raw_metadata_checksum_mismatch")
        retrieved = datetime.fromisoformat(metadata["retrieved_at_utc"])
        structure(retrieved.utcoffset() is not None, "missing_retrieval_timezone")
        if metadata["retrieved_at_utc"] != inventory["retrieved_at_utc"] \
                or metadata.get("extraction_run_id") != inventory["source_extraction_run_id"]:
            issues.append("source_provenance_mismatch")
        raw_rows, repeats = raw_structure(json.loads(contents["raw_json"]), metadata["http_status"])
        result.update(raw_rows=raw_rows, repeated_raw_columns=repeats,
                      data_status="observed_rows" if raw_rows else "no_data")
        result["processed_rows"] = csv_structure(contents["processed_csv"])
        if type(metadata["row_count"]) is not int or metadata["row_count"] != raw_rows \
                or raw_rows != result["processed_rows"] or raw_rows != inventory["rows"]:
            issues.append("structural_row_count_mismatch")
        if metadata["data_status"] != result["data_status"] or inventory["data_status"] != result["data_status"]:
            issues.append("data_status_mismatch")
        if outcome is None or outcome["status"] != "complete" or outcome["files"] != planned["files"] \
                or outcome["request_parameters"] != params or outcome["raw_rows"] != raw_rows \
                or outcome["processed_rows"] != result["processed_rows"]:
            issues.append("original_execution_mismatch")
    except StructureError as error:
        issues.append(str(error))
    except json.JSONDecodeError:
        issues.append("invalid_json")
    except UnicodeError:
        issues.append("invalid_text_encoding")
    except csv.Error:
        issues.append("invalid_processed_csv")
    except (ValueError, KeyError, TypeError):
        # Only static codes are emitted; never echo raw cells or parser errors.
        issues.append("invalid_metadata_or_response_structure")
    result["status"] = "verified" if not issues else "failed"
    return result, hashes


def audit(root, scope, manifest, baseline, execution, references, expected_fingerprint):
    issues, results, files = [], [], {}
    planned_ids = {b["batch_id"] for b in manifest["batches"]}
    outcomes = {b["batch_id"]: b for b in execution["batches"]}
    if len(outcomes) != len(execution["batches"]) or set(outcomes) != planned_ids \
            or execution["status"] != "complete" or execution["full_mvp_complete"] is not True:
        issues.append("original_execution_coverage_mismatch")
    inventory = {b["batch_id"]: b for b in baseline["batches"]}
    for planned in manifest["batches"]:
        result, hashes = inspect_batch(root, scope, manifest, planned, inventory[planned["batch_id"]],
                                       outcomes.get(planned["batch_id"]))
        results.append(result)
        files.update(hashes)
    fingerprint = sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    if fingerprint != expected_fingerprint:
        issues.append("snapshot_fingerprint_mismatch")
    for relative, previous in files.items():
        try:
            content = read_local(root, relative)
            require(previous == {"sha256": sha(content), "bytes": len(content)}, "changed")
        except (OSError, ValueError):
            issues.append("input_changed_during_check")
            break
    totals = {"planned_batches": len(results), "verified_batches": sum(r["status"] == "verified" for r in results),
              "failed_batches": sum(r["status"] != "verified" for r in results),
              "files_read": len(files), "saved_bytes": sum(f["bytes"] for f in files.values()),
              "raw_rows": sum(r["raw_rows"] or 0 for r in results),
              "processed_rows": sum(r["processed_rows"] or 0 for r in results),
              "confirmed_no_data_batches": sum(r["status"] == "verified" and r["data_status"] == "no_data" for r in results),
              "batches_with_repeated_raw_columns": sum(bool(r["repeated_raw_columns"]) for r in results)}
    if totals["files_read"] != len(results) * 3:
        issues.append("incomplete_input_file_set")
    counts = Counter(issue for r in results for issue in r["issues"])
    counts.update(issues)
    return {"phase": "6.1", "status": "complete" if not issues and not totals["failed_batches"] else "failed",
            "checked_at_utc": datetime.now(timezone.utc).isoformat(), "scope_sha256": scope.sha256,
            "references": references, "required_raw_fields": sorted(REQUIRED_RAW_FIELDS),
            "expected_processed_fields": list(extractor.OUTPUT_FIELDS), "totals": totals,
            "dataset_fingerprint_sha256": fingerprint, "expected_fingerprint_sha256": expected_fingerprint,
            "inputs_unchanged_during_check": "input_changed_during_check" not in issues,
            "global_issues": issues, "issue_counts": dict(sorted(counts.items())), "batches": results,
            "http_calls": 0, "credentials_read": False, "mysql_accessed": False,
            "row_level_quality_audit_complete": False, "phase6_2_through_6_7_pending": True}


def report_markdown(result):
    t = result["totals"]
    date = datetime.fromisoformat(result["checked_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    issues = [f"- {r['batch_id']}: {', '.join(r['issues'])}" for r in result["batches"] if r["issues"]]
    issues += [f"- {issue}" for issue in result["global_issues"]]
    return f"""# Phase 6.1 input and schema verification

Result: **{result['status'].upper()}**. Checked {date} (America/Los_Angeles).
This check verifies the frozen Phase 5 snapshot and response structures before
Phase 6 row-level quality work. [Results](phase6_input_results.json) include
every batch outcome, required fields, evidence hashes and issues.

| Check | Result |
| --- | ---: |
| Planned / verified batches | {t['planned_batches']:,} / {t['verified_batches']:,} |
| Failed batches | {t['failed_batches']:,} |
| Files read | {t['files_read']:,} |
| Saved bytes | {t['saved_bytes']:,} |
| Raw / processed rows | {t['raw_rows']:,} / {t['processed_rows']:,} |
| Confirmed no-data batches | {t['confirmed_no_data_batches']:,} |
| Batches with agreeing repeated raw columns | {t['batches_with_repeated_raw_columns']:,} |

The checker verifies frozen selections and the deterministic request manifest,
then checks the reviewed inventory and original execution reference against
the final Phase 5 handoff. Only manifest-listed raw JSON, metadata and CSVs
are inputs. Checksums and sizes must match; metadata must bind the expected
request, scope, raw checksum, retrieval provenance and structural row count.
Ranking files and original samples are outside this input set.

HTTP 200 payloads require a JSON table with all 15 distinct required raw fields.
Each row must match the header width. Repeated identifiers are accepted only
when their values agree; optional columns are allowed. HTTP 204 requires a
saved null payload, zero rows and agreeing metadata/CSV/outcome. A header-only
200 table can also represent confirmed no-data; missing files cannot.
Processed CSV headers and row widths must match the established output schema.
Field values are not converted, repaired or filtered in this step.

All readable files are hashed again to detect changes during the check.
Dataset fingerprint: `{result['dataset_fingerprint_sha256']}`.
The expected fingerprint from Phase 5 is `{result['expected_fingerprint_sha256']}`.

## Issues

{chr(10).join(issues) if issues else 'None. All required files and response structures passed.'}

## Reproduction and next steps

```bash
python -m pipeline.verify_quality_inputs
```

The command requires the matching local caches and original full-extraction
execution report, which are ignored and absent from a Git clone. It writes
only this report and its JSON results. Failed batch checks produce issue
reports and a nonzero exit; invalid reference inputs stop before reports are
replaced. Errors omit raw data values and private details. No environment
file, HTTP request, extraction rerun, CSV rewrite or MySQL operation is used.
Earlier reports, raw files and source metadata remain unchanged.

Phase 6.2-6.7 remain pending. Passing structure does not approve individual
records for loading: reporting levels and membership, numeric/database limits,
missing-value policy, exclusions/rejections, duplicates, profiling and final
approved inputs are checked in those steps. Phase 7 persists audit evidence
with registered source IDs and the same-run constraint.
"""


def run(*, root=ROOT):
    root = Path(root)
    result = audit(root, *prepare(root))
    extractor.atomic_write(root / RESULTS, extractor.json_bytes(result))
    extractor.atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 6.1 {result['status']}: {result['totals']['verified_batches']:,}/"
          f"{result['totals']['planned_batches']:,} batches; see {REPORT}.")
    require(result["status"] == "complete", "Input verification failed; review the saved issues.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Input verification stopped. Review issues or snapshot references; "
                         "private details omitted. No inputs repaired or downloaded.") from None


if __name__ == "__main__":
    main()
