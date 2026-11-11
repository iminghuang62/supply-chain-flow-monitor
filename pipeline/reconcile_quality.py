"""Phase 6.6: independently reconcile saved raw rows with local audit evidence."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import io
import json
from pathlib import Path

from pipeline import prepare_quality_handoff as handoff
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT

RESULTS = Path("reports/phase6_reconciliation_results.json")
REPORT = Path("reports/phase6_reconciliation_verification.md")


def checked_bytes(root, reference):
    content = inputs.read_local(root, reference["path"])
    inputs.require(inputs.sha(content) == reference["sha256"] and len(content) == reference["bytes"],
                   "A Phase 6.5 handoff artifact changed.")
    return content


def terminal_rows(root, references):
    """Warnings and value-pass evidence never create a final row outcome."""
    terminal = defaultdict(dict)
    for phase in ("6.2", "6.3", "6.4"):
        ref = references[phase]["row_artifact"]
        content = checked_bytes(root, ref)
        inputs.require(len(content.splitlines()) == ref["records"], "Row evidence count changed.")
        for line in content.splitlines():
            record = json.loads(line)
            outcome = record["outcome"]
            if outcome == "value_pass":
                continue
            inputs.require(outcome in ("excluded", "rejected"), "Unknown row outcome.")
            batch, position = record["batch_id"], record["source_row_number"]
            inputs.require(type(position) is int and position > 0 and position not in terminal[batch],
                           f"Repeated outcome for {batch}, row {position}.")
            terminal[batch][position] = outcome
    return terminal


def audit(root, prepared=None):
    root = Path(root)
    if prepared is None:
        prepared = handoff.prepare(root)
    saved = json.loads(inputs.read_local(root, handoff.RESULTS))
    inputs.require(saved["status"] == "complete" and saved["ready_for_mysql"] is False,
                   "Phase 6.5 handoff is not a pending candidate.")
    candidate = json.loads(checked_bytes(root, saved["candidate_manifest"]))
    inputs.require(candidate["status"] == "candidate_pending_phase6_6_and_6_7"
                   and candidate["ready_for_mysql"] is False, "Candidate approval status changed.")

    rules = []
    regenerated, current = handoff.build(root, *prepared, rules.append)
    inputs.require(candidate["batches"] == regenerated["batches"]
                   and candidate["batch_count"] == regenerated["batch_count"]
                   and candidate["candidate_rows"] == regenerated["candidate_rows"]
                   and candidate["scope_sha256"] == regenerated["scope_sha256"]
                   and candidate["dataset_fingerprint_sha256"] == regenerated["dataset_fingerprint_sha256"]
                   and saved["totals"] == current["totals"]
                   and saved["row_artifact_outcomes"] == current["row_artifact_outcomes"],
                   "Saved handoff differs from rechecked source evidence.")

    rule_ref = saved["quality_rule_artifact"]
    saved_rules = checked_bytes(root, rule_ref).splitlines()
    inputs.require(len(saved_rules) == rule_ref["records"] == len(rules),
                   "Quality-rule count changed.")
    for original, current_rule in zip(saved_rules, rules):
        original_rule = json.loads(original)
        original_rule.pop("checked_at_utc", None)
        current_rule.pop("checked_at_utc", None)
        inputs.require(original_rule == current_rule, "Quality-rule result changed.")

    terminal = terminal_rows(root, saved["prior_evidence"])
    value_batches = {row["batch_id"]: row for row in prepared[3]["6.3"]["result"]["batches"]}
    ids = [b["batch_id"] for b in candidate["batches"]]
    inputs.require(len(ids) == len(set(ids)) and set(terminal) <= set(ids),
                   "Unexpected or repeated batch ID.")
    totals, batches = Counter(), []
    for batch in candidate["batches"]:
        batch_id = batch["batch_id"]
        for ref in batch["files"].values():
            checked_bytes(root, ref)
        raw_file = checked_bytes(root, batch["files"]["raw_json"])
        payload = json.loads(raw_file)
        raw = 0 if payload is None else len(payload) - 1
        csv_content = checked_bytes(root, batch["files"]["processed_csv"])
        reader = csv.reader(io.StringIO(csv_content.decode("utf-8"), newline=""), strict=True)
        next(reader, None)
        processed = sum(1 for _ in reader)
        outcomes = terminal.get(batch_id, {})
        inputs.require(all(position <= raw for position in outcomes),
                       f"Evidence position exceeds source for {batch_id}.")
        excluded = sum(v == "excluded" for v in outcomes.values())
        rejected = sum(v == "rejected" for v in outcomes.values())
        accepted = sum(position not in outcomes for position in range(1, raw + 1))
        inputs.require((raw, accepted, excluded, rejected)
                       == tuple(batch[name] for name in ("raw_rows", "candidate_rows",
                                                       "excluded_rows", "rejected_rows"))
                       and processed == value_batches[batch_id]["csv_rows"],
                       f"Row reconciliation mismatch for {batch_id}.")
        result = {"batch_id": batch_id, "source_path": batch["source_path"],
                  "source_sha256": batch["source_sha256"], "raw_rows": raw,
                  "accepted_rows": accepted, "excluded_rows": excluded,
                  "rejected_rows": rejected, "processed_csv_rows": processed,
                  "warning_rows": batch["warning_rows"], "reconciled": True}
        batches.append(result)
        totals.update({key: result[key] for key in ("raw_rows", "accepted_rows", "excluded_rows",
                                                  "rejected_rows", "processed_csv_rows", "warning_rows")})
    inputs.require(totals["raw_rows"] == totals["accepted_rows"]
                   + totals["excluded_rows"] + totals["rejected_rows"]
                   and totals["accepted_rows"] == candidate["candidate_rows"],
                   "Overall row reconciliation mismatch.")
    # Detect files changed while this audit was reading them, not just at entry.
    final_files = {}
    for batch in candidate["batches"]:
        for ref in batch["files"].values():
            content = checked_bytes(root, ref)
            final_files[ref["path"]] = {"sha256": ref["sha256"], "bytes": ref["bytes"]}
    fingerprint = inputs.sha(json.dumps(final_files, sort_keys=True, separators=(",", ":")).encode())
    inputs.require(fingerprint == candidate["dataset_fingerprint_sha256"],
                   "Dataset fingerprint changed during reconciliation.")
    return {"phase": "6.6", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "ready_for_mysql": False, "input_approval": "pending_phase6_7_review",
            "candidate_manifest_path": str(handoff.MANIFEST),
            "candidate_manifest_sha256": saved["candidate_manifest"]["sha256"],
            "phase6_5_results_sha256": inputs.sha(inputs.read_local(root, handoff.RESULTS)),
            "dataset_fingerprint_sha256": candidate["dataset_fingerprint_sha256"],
            "totals": {"batches": len(batches), **dict(totals)},
            "checks": {"every_batch_reconciles": True, "every_raw_row_has_one_outcome": True,
                       "source_files_unchanged": True, "local_evidence_matches": True},
            "batches": batches, "http_calls": 0, "credentials_read": False, "mysql_accessed": False}


def report_markdown(result):
    t = result["totals"]
    return f"""# Phase 6.6 source-row reconciliation

**COMPLETE** at {result['checked_at_utc']} (UTC). All {t['batches']:,} batches
reconcile to their raw sources and prior row evidence. [Per-batch results](phase6_reconciliation_results.json)
include counts and source checksums.

| Outcome | Rows |
| --- | ---: |
| Raw | {t['raw_rows']:,} |
| Accepted candidate | {t['accepted_rows']:,} |
| Excluded | {t['excluded_rows']:,} |
| Rejected | {t['rejected_rows']:,} |
| Processed CSV rows checked | {t['processed_csv_rows']:,} |
| Rows with warnings (not a final outcome) | {t['warning_rows']:,} |

**Equation:** {t['raw_rows']:,} raw = {t['accepted_rows']:,} accepted +
{t['excluded_rows']:,} excluded + {t['rejected_rows']:,} rejected.
Each raw position has one outcome. Excluded and rejected rows have a single
terminal evidence entry; all other positions remain candidate rows. Warnings
and value-pass evidence do not add outcomes. Source files, the candidate manifest,
the earlier audit chain and quality-rule records were rechecked.

Run `python -m pipeline.reconcile_quality` to repeat this offline audit.
No data files were rewritten, and no API, credentials or MySQL were used.
Phase 6.7 review still must approve the inputs before Phase 7 loading.
"""


def run(*, root=ROOT):
    result = audit(root)
    atomic_write(Path(root) / RESULTS, json_bytes(result))
    atomic_write(Path(root) / REPORT, report_markdown(result).encode())
    print(f"Phase 6.6 complete: {result['totals']['raw_rows']:,} raw rows reconciled; see {REPORT}.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError, csv.Error, UnicodeError):
        raise SystemExit("FAIL: Phase 6.6 reconciliation stopped. No loading approval was produced.") from None


if __name__ == "__main__":
    main()
