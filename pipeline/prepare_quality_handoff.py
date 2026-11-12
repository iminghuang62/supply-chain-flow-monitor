"""Phase 6.5: bind verified inputs and local quality evidence for later loading."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_scope as scope_audit
from pipeline import verify_quality_values as values_audit
from pipeline import verify_quality_duplicates as duplicate_audit
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT

MANIFEST = Path("reports/phase6_candidate_input_manifest.json")
RESULTS = Path("reports/phase6_handoff_results.json")
REPORT = Path("reports/phase6_handoff_verification.md")
POLICY_VERSION = "handoff_v1"
RULES = ("response_structure", "scope_and_reporting_level", "aggregate_exclusion",
         "numeric_and_sql_compatibility", "missing_VES_WGT_MO", "missing_AIR_WGT_MO",
         "missing_CNT_WGT_MO",
         "container_weight_exceeds_vessel_weight", "processed_csv_matches_raw",
         "identical_duplicate_exclusion", "conflicting_duplicate_key")


def artifact_reference(root, result, field, expected):
    item = result[field]
    content = inputs.read_local(root, item["path"])
    inputs.require(inputs.sha(content) == item["sha256"] and len(content) == item["bytes"]
                   and len(content.splitlines()) == item["records"] == expected,
                   "Prior row-evidence artifact differs from its recorded inventory.")
    return dict(item)


def prepare(root):
    prepared = duplicate_audit.prepare(root)
    scope, manifest, baseline, earlier = prepared
    saved_bytes = inputs.read_local(root, duplicate_audit.RESULTS)
    saved = json.loads(saved_bytes)
    current = duplicate_audit.audit(root, *prepared, lambda record: None)
    inputs.require(saved["status"] == current["status"] == "complete"
        and saved["quality_status"] == current["quality_status"]
        and saved["policy_version"] == duplicate_audit.POLICY_VERSION
        and saved["scope_sha256"] == scope.sha256
        and saved["dataset_fingerprint_sha256"] == current["dataset_fingerprint_sha256"]
        and saved["preflight"]["phase6_3_results_sha256"] == earlier["phase6_3_results_sha256"]
        and saved["totals"] == current["totals"] and saved["batches"] == current["batches"],
        "Phase 6.4 evidence does not match the rechecked snapshot.")
    evidence = {}
    for phase, path, field, count in (
        ("6.2", scope_audit.RESULTS, "exception_artifact", "exception_records"),
        ("6.3", values_audit.RESULTS, "evidence_artifact", "evidence_records"),
        ("6.4", duplicate_audit.RESULTS, "duplicate_artifact", None)):
        content = inputs.read_local(root, path)
        result = json.loads(content)
        expected = result["totals"][count] if count else (
            result["totals"]["identical_duplicates_excluded"]
            + result["totals"]["conflicting_rows_rejected"])
        evidence[phase] = {"result_path": str(path), "result_sha256": inputs.sha(content),
            "artifact": artifact_reference(root, result, field, expected), "result": result}
    input_bytes = inputs.read_local(root, inputs.RESULTS)
    evidence["6.1"] = {"result_path": str(inputs.RESULTS), "result_sha256": inputs.sha(input_bytes),
                         "result": json.loads(input_bytes)}
    inputs.require(evidence["6.3"]["result_sha256"] == earlier["phase6_3_results_sha256"]
        and evidence["6.2"]["result_sha256"] == evidence["6.3"]["result"]["preflight"]["phase6_2_results_sha256"]
        and evidence["6.1"]["result_sha256"] == evidence["6.2"]["result"]["preflight"]["phase6_1_results_sha256"],
        "Prior quality evidence chain changed.")
    evidence["6.4"] = {**evidence["6.4"], "result_sha256": inputs.sha(saved_bytes), "result": saved}
    return scope, manifest, baseline, evidence


def rule_counts(structure, scope_batch, value_batch, duplicate_batch):
    """Affected rows are unique per rule; different rules may overlap."""
    rules = {
        "response_structure": ("fail" if structure["issues"] else "pass", 0 if not structure["issues"] else structure["raw_rows"] or 0),
        "scope_and_reporting_level": ("fail" if scope_batch["rejected_rows"] else "pass", scope_batch["rejected_rows"]),
        "aggregate_exclusion": ("pass", scope_batch["excluded_rows"]),
        "numeric_and_sql_compatibility": ("fail" if value_batch["newly_rejected_rows"] else "pass", value_batch["newly_rejected_rows"]),
        "container_weight_exceeds_vessel_weight": ("warning" if value_batch["warning_counts"].get("container_weight_exceeds_vessel_weight", 0) else "pass",
            value_batch["warning_counts"].get("container_weight_exceeds_vessel_weight", 0)),
        "processed_csv_matches_raw": ("fail" if value_batch["csv_mismatch_rows"] or not value_batch["csv_row_count_matches"] else "pass",
            value_batch["csv_mismatch_rows"] + (0 if value_batch["csv_row_count_matches"] else abs(value_batch["csv_rows"] - value_batch["scope_passing_rows"]))),
        "identical_duplicate_exclusion": ("warning" if duplicate_batch["identical_duplicates_excluded"] else "pass",
            duplicate_batch["identical_duplicates_excluded"]),
        "conflicting_duplicate_key": ("fail" if duplicate_batch["conflicting_rows_rejected"] else "pass",
            duplicate_batch["conflicting_rows_rejected"])}
    for field in ("VES_WGT_MO", "AIR_WGT_MO", "CNT_WGT_MO"):
        count = value_batch["warning_counts"].get("missing_" + field, 0)
        rules["missing_" + field] = ("warning" if count else "pass", count)
    return rules


def verify_row_artifacts(root, evidence, by_batch):
    outcome_counts = {phase: Counter() for phase in ("6.2", "6.3", "6.4")}
    terminal = set()
    for phase in ("6.2", "6.3", "6.4"):
        content = inputs.read_local(root, evidence[phase]["artifact"]["path"])
        payload_cache = {}
        for line in content.splitlines():
            item = json.loads(line)
            batch = by_batch.get(item["batch_id"])
            inputs.require(batch is not None and item["source_path"] == batch["files"]["raw_json"]["path"]
                and item["source_sha256"] == batch["files"]["raw_json"]["sha256"],
                "Row evidence does not reference its listed source batch.")
            position = item["source_row_number"]
            inputs.require(type(position) is int and 1 <= position <= batch["raw_rows"],
                           "Row evidence has an invalid source position.")
            if item["source_path"] not in payload_cache:
                payload_cache[item["source_path"]] = json.loads(inputs.read_local(root, item["source_path"]))
            table = payload_cache[item["source_path"]]
            expected = dict(zip(table[0], table[position]))
            inputs.require(item["raw_record"] == expected,
                           "Row evidence does not match its immutable raw source.")
            outcome = item["outcome"]
            inputs.require(outcome in ("excluded", "rejected", "value_pass"),
                           "Row evidence has an unknown outcome.")
            identity = (item["batch_id"], position)
            if outcome in ("excluded", "rejected"):
                inputs.require(identity not in terminal, "A source row has repeated terminal dispositions.")
                terminal.add(identity)
            outcome_counts[phase][outcome] += 1
    return {phase: dict(sorted(counts.items())) for phase, counts in outcome_counts.items()}


def build(root, scope, manifest, baseline, evidence, rule_sink):
    inventory = {batch["batch_id"]: batch for batch in baseline["batches"]}
    reports = {phase: evidence[phase]["result"] for phase in ("6.1", "6.2", "6.3", "6.4")}
    batches = {phase: {row["batch_id"]: row for row in result["batches"]}
               for phase, result in reports.items()}
    checked_at = datetime.now(timezone.utc).isoformat()
    candidates = []
    statuses = Counter()
    for planned in manifest["batches"]:
        batch_id = planned["batch_id"]
        source = inventory[batch_id]
        stage = {phase: batches[phase][batch_id] for phase in batches}
        files = {}
        for kind, relative in planned["files"].items():
            ref = source["files"][kind]
            content = inputs.read_local(root, relative)
            inputs.require(ref["path"] == relative and inputs.sha(content) == ref["sha256"]
                and len(content) == ref["bytes"], "Candidate source files changed.")
            files[kind] = {key: ref[key] for key in ("path", "sha256", "bytes")}
        raw = stage["6.4"]["raw_rows"]
        accepted = stage["6.4"]["accepted_rows"]
        excluded = stage["6.4"]["previously_excluded_rows"] + stage["6.4"]["identical_duplicates_excluded"]
        rejected = stage["6.4"]["previously_rejected_rows"] + stage["6.4"]["conflicting_rows_rejected"]
        inputs.require(raw == accepted + excluded + rejected and stage["6.4"]["reconciled"],
                       "Candidate source row counts do not reconcile.")
        candidate = {"batch_id": batch_id, "period": planned["period"],
            "port_code": planned["request_parameters"]["PORT"], "files": files,
            "raw_rows": raw, "candidate_rows": accepted, "excluded_rows": excluded,
            "rejected_rows": rejected, "warning_rows": stage["6.3"]["warning_rows"],
            "source_path": files["raw_json"]["path"], "source_sha256": files["raw_json"]["sha256"]}
        candidates.append(candidate)
        rules = rule_counts(stage["6.1"], stage["6.2"], stage["6.3"], stage["6.4"])
        inputs.require(set(rules) == set(RULES), "Quality-rule inventory changed.")
        for name in RULES:
            status, affected = rules[name]
            statuses[status] += 1
            rule_sink({"batch_id": batch_id, "source_path": candidate["source_path"],
                "source_sha256": candidate["source_sha256"], "rule_name": name,
                "status": status, "affected_rows": affected, "checked_at_utc": checked_at})
    manifest_result = {"phase": "6.5", "schema_version": 1,
        "status": "candidate_pending_phase6_6_and_6_7", "ready_for_mysql": False,
        "scope_sha256": scope.sha256, "dataset_fingerprint_sha256": reports["6.4"]["dataset_fingerprint_sha256"],
        "created_at_utc": checked_at, "source_manifest_path": "reports/phase5_request_manifest.json",
        "batch_count": len(candidates), "candidate_rows": sum(b["candidate_rows"] for b in candidates),
        "files_per_batch": 3, "batches": candidates}
    references = {phase: {"results_path": evidence[phase]["result_path"],
        "results_sha256": evidence[phase]["result_sha256"],
        **({"row_artifact": evidence[phase]["artifact"]} if phase != "6.1" else {})}
        for phase in ("6.1", "6.2", "6.3", "6.4")}
    by_batch = {b["batch_id"]: b for b in candidates}
    outcomes = verify_row_artifacts(root, evidence, by_batch)
    inputs.require(outcomes["6.2"].get("excluded", 0) == reports["6.2"]["totals"]["excluded_rows"]
        and outcomes["6.2"].get("rejected", 0) == reports["6.2"]["totals"]["rejected_rows"]
        and outcomes["6.3"].get("rejected", 0) == reports["6.3"]["totals"]["newly_rejected_rows"]
        and outcomes["6.4"].get("excluded", 0) == reports["6.4"]["totals"]["identical_duplicates_excluded"]
        and outcomes["6.4"].get("rejected", 0) == reports["6.4"]["totals"]["conflicting_rows_rejected"],
        "Row evidence outcomes differ from the audit reports.")
    totals = {"batches": len(candidates), "files": 3 * len(candidates),
        "raw_rows": sum(b["raw_rows"] for b in candidates),
        "candidate_rows": manifest_result["candidate_rows"],
        "excluded_rows": sum(b["excluded_rows"] for b in candidates),
        "rejected_rows": sum(b["rejected_rows"] for b in candidates),
        "warning_rows": sum(b["warning_rows"] for b in candidates),
        "quality_rule_records": sum(statuses.values()), "rule_status_counts": dict(sorted(statuses.items()))}
    inputs.require(totals["raw_rows"] == totals["candidate_rows"] + totals["excluded_rows"] + totals["rejected_rows"]
        and totals["raw_rows"] == reports["6.4"]["totals"]["raw_rows"],
        "Handoff totals do not match the audited snapshot.")
    final_files = {}
    for batch in candidates:
        for ref in batch["files"].values():
            content = inputs.read_local(root, ref["path"])
            inputs.require(inputs.sha(content) == ref["sha256"] and len(content) == ref["bytes"],
                           "Candidate source changed before handoff publication.")
            final_files[ref["path"]] = {"sha256": ref["sha256"], "bytes": ref["bytes"]}
    fingerprint = inputs.sha(json.dumps(final_files, sort_keys=True, separators=(",", ":")).encode())
    inputs.require(fingerprint == manifest_result["dataset_fingerprint_sha256"],
                   "Candidate dataset fingerprint changed during the handoff.")
    return manifest_result, {"phase": "6.5", "status": "complete",
        "checked_at_utc": checked_at, "scope_sha256": scope.sha256,
        "dataset_fingerprint_sha256": manifest_result["dataset_fingerprint_sha256"],
        "input_approval": "candidate_pending_phase6_6_and_6_7", "ready_for_mysql": False,
        "prior_evidence": references, "row_artifact_outcomes": outcomes,
        "totals": totals, "http_calls": 0, "credentials_read": False, "mysql_accessed": False}


def report_markdown(result):
    t, rule = result["totals"], result["quality_rule_artifact"]
    refs = "\n".join(f"- Phase {phase}: `{item['results_path']}` SHA-256 `{item['results_sha256']}`"
                     for phase, item in result["prior_evidence"].items())
    artifacts = "\n".join(f"- Phase {phase} row evidence: `{item['row_artifact']['path']}` "
        f"({item['row_artifact']['records']:,} records), SHA-256 `{item['row_artifact']['sha256']}`"
        for phase, item in result["prior_evidence"].items() if "row_artifact" in item)
    return f"""# Phase 6.5 candidate input and quality-evidence handoff

**COMPLETE** at {result['checked_at_utc']} (UTC). The
[candidate input manifest](phase6_candidate_input_manifest.json) lists
{t['batches']:,} batches and {t['files']:,} bound raw/metadata/CSV files.
[Structured results](phase6_handoff_results.json) record the checksum chain,
local evidence and quality-rule totals. The candidate manifest is **not yet the
final loading approval**; 6.6 reconciliation and 6.7 review remain pending.

| Current outcome | Rows or records |
| --- | ---: |
| Raw rows | {t['raw_rows']:,} |
| Candidate rows | {t['candidate_rows']:,} |
| Excluded rows | {t['excluded_rows']:,} |
| Rejected rows | {t['rejected_rows']:,} |
| Rows with warnings | {t['warning_rows']:,} |
| Quality-rule records | {t['quality_rule_records']:,} |

Every batch has a month, port, batch ID, raw path/checksum, all three file
paths/checksums/sizes, and expected row counts. The files remain in their
existing locations. Raw = candidate + excluded + rejected; warnings can overlap
candidate rows and are not an extra disposition. No data CSV was copied.

## Rule and row evidence

Eleven named rules are recorded once per source batch in an ignored UTF-8 JSONL
artifact. Each entry contains its rule name (under the MySQL VARCHAR(100) limit),
pass/warning/fail status, affected-row count, UTC check time, batch ID and source
path/checksum. Counts by status: `{json.dumps(t['rule_status_counts'], sort_keys=True)}`.
Rule counts can overlap, so they are not added to raw-row outcome totals.

Local rule evidence: `{rule['path']}` ({rule['records']:,} records,
{rule['bytes']:,} bytes), SHA-256 `{rule['sha256']}`.

Earlier result references:

{refs}

Earlier row evidence, with separate warnings, exclusions and rejections:

{artifacts}

Each referenced row was checked against the original raw response by batch,
source hash and one-based row position. Empty JSONL files explicitly document
zero exceptions. Keep these ignored files with the local snapshot when handing
it to a teammate. The UTC audit time above applies to the new rule artifact;
the earlier reports retain their original check times.

## Reproduction and database handoff

```bash
python -m pipeline.prepare_quality_handoff
```

The command rechecks 6.1-6.4 evidence and all source file hashes without
changing saved raw or processed data. If evidence or counts differ, publication
stops. The saved candidate manifest points to validated processed CSVs and the
matching raw/metadata sources; Phase 6.6-6.7 will finalize reconciliation and
approval. Phase 7 registers a pipeline run and its source files, maps local
batch/path/checksum references to IDs, then stores rejected rows and quality
results using those IDs. No run or source_file_id is invented in Phase 6.
No credentials, Census calls or MySQL connections were used.
"""


def run(*, root=ROOT):
    root = Path(root)
    prepared = prepare(root)
    relative = Path("reports/generated/phase6/handoff") / uuid4().hex / "quality_rules.jsonl"
    with TemporaryDirectory() as directory:
        temporary = Path(directory) / "quality_rules.jsonl"
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            manifest, result = build(root, *prepared,
                lambda record: stream.write(json.dumps(record, ensure_ascii=True) + "\n"))
        content = temporary.read_bytes()
    inputs.require(len(content.splitlines()) == result["totals"]["quality_rule_records"],
                   "Quality-rule artifact count differs from results.")
    result["quality_rule_artifact"] = {"path": relative.as_posix(),
        "sha256": inputs.sha(content), "bytes": len(content),
        "records": result["totals"]["quality_rule_records"]}
    manifest_bytes = json_bytes(manifest)
    result["candidate_manifest"] = {"path": str(MANIFEST), "sha256": inputs.sha(manifest_bytes),
        "bytes": len(manifest_bytes)}
    atomic_write(root / relative, content)
    atomic_write(root / MANIFEST, manifest_bytes)
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 6.5 complete: {result['totals']['candidate_rows']:,} candidate rows, "
          f"{result['totals']['quality_rule_records']:,} rule results; see {REPORT}.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Phase 6.5 handoff stopped. Review saved audit evidence; "
                         "private details omitted. No source data changed.") from None


if __name__ == "__main__":
    main()
