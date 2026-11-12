"""Phase 7.3: resume and load every Phase 6-approved month-port batch.

Preview is offline. --execute runs a full read-only preflight, then commits one
approved batch at a time. MySQL source/stage/quality evidence is the checkpoint.
No Census API requests or schema changes are made.
"""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

import mysql.connector

from pipeline import load_full, preflight_full_load as preflight
from pipeline import prepare_quality_handoff as handoff
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database, mysql_utc
from pipeline.scope import ROOT, load_frozen_scope

RESULTS = Path("reports/phase7_3_full_load_results.json")
REPORT = Path("reports/phase7_3_full_load_verification.md")
PROGRESS = Path("reports/generated/phase7/full_load")


def quality_index(root, approved, candidate):
    """Read the approved 13,860 rule results once for the whole execution."""
    data = preflight.checked_reference(root, approved["local_rule_evidence"], record_count=True)
    batches = {b["batch_id"]: b for b in candidate["batches"]}
    indexed = defaultdict(list)
    for line in data.splitlines():
        rule = json.loads(line)
        batch = batches.get(rule["batch_id"])
        inputs.require(batch is not None
                       and rule["source_path"] == batch["files"]["raw_json"]["path"]
                       and rule["source_sha256"] == batch["files"]["raw_json"]["sha256"]
                       and rule["rule_name"] in handoff.RULES
                       and rule["status"] in ("pass", "warning")
                       and type(rule["affected_rows"]) is int and rule["affected_rows"] >= 0,
                       "Full-run quality evidence has a wrong source or rule.")
        checked = datetime.fromisoformat(rule["checked_at_utc"])
        inputs.require(checked.utcoffset() is not None, "Quality timestamp has no timezone.")
        indexed[batch["batch_id"]].append((rule["rule_name"], rule["status"],
                                           rule["affected_rows"], mysql_utc(checked)))
    inputs.require(len(indexed) == len(batches), "Full-run quality rules omit a batch.")
    for rules in indexed.values():
        inputs.require(len(rules) == len(handoff.RULES)
                       and {rule[0] for rule in rules} == set(handoff.RULES),
                       "Full-run quality rules are incomplete or repeated.")
    return indexed


def completed_sources(connection, root, scope, approved, candidate, rules_by_batch):
    """Verify committed Phase 7 sources before using them as resume checkpoints."""
    by_path = {b["files"]["raw_json"]["path"]: b for b in candidate["batches"]}
    completed = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("""SELECT s.source_file_id,s.run_id,s.file_path,s.payload_sha256,
                s.raw_row_count,s.http_status,s.endpoint,s.request_parameters,s.retrieved_at,
                s.response_size_bytes,s.source_last_update,r.scope_version,r.scope_sha256
                FROM source_files s JOIN pipeline_runs r ON s.run_id=r.run_id
                WHERE r.pipeline_name='phase7_full_load'""")
            sources = cursor.fetchall()
            for (source_id, run_id, path, digest, raw_rows, status, endpoint, params,
                 retrieved, response_bytes, last_update, version, scope_digest) in sources:
                batch = by_path.get(path)
                inputs.require(batch is not None and path not in completed
                               and digest == batch["files"]["raw_json"]["sha256"]
                               and raw_rows == batch["raw_rows"]
                               and version == scope.scope_version and scope_digest == scope.sha256,
                               "Phase 7 source is repeated, outside approval or changed; review before resume.")
                item = load_full.prepare_batch(root, scope, approved, batch)
                expected_updates = sorted({r["last_update"] for r in item["rows"] if r["last_update"] != ""})
                expected_update = expected_updates[0] if len(expected_updates) == 1 else None
                inputs.require(status == item["metadata"]["http_status"]
                               and endpoint == item["metadata"]["endpoint"]
                               and json.loads(params) == item["metadata"]["request"]
                               and retrieved == item["retrieved_at"]
                               and response_bytes == item["response_bytes"]
                               and last_update == expected_update,
                               "Previously loaded Phase 7 source metadata differs from approval.")
                cursor.execute("""SELECT source_row_number,period,port_code,country_code,hs2_code,
                    general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                    containerized_vessel_shipping_weight_kg,quality_flags
                    FROM stage_trade_flows WHERE source_file_id=%s ORDER BY source_row_number""", (source_id,))
                staged = cursor.fetchall()
                inputs.require(len(staged) == len(item["rows"]), "Completed source has the wrong staging count.")
                for number, row in enumerate(item["rows"], 1):
                    inputs.require(staged[number - 1] == (number, *row["key"], *row["values"],
                                                          row["quality_flags"]),
                                   "Completed source staging differs from approved values.")
                cursor.execute("""SELECT rule_name,status,affected_rows,checked_at
                    FROM data_quality_results WHERE source_file_id=%s AND run_id=%s""", (source_id, run_id))
                saved_rules = cursor.fetchall()
                inputs.require(len(saved_rules) == len(rules_by_batch[batch["batch_id"]])
                               and sorted(saved_rules) == sorted(rules_by_batch[batch["batch_id"]]),
                               "Completed source quality results differ from Phase 6 evidence.")
                cursor.execute("SELECT COUNT(*) FROM rejected_records WHERE source_file_id=%s", (source_id,))
                inputs.require(cursor.fetchone()[0] == batch["rejected_rows"],
                               "Completed source rejection count differs from approval.")
                cursor.execute("""SELECT COUNT(*) FROM stage_trade_flows st
                    JOIN ports p ON p.port_code=st.port_code
                    JOIN countries c ON c.country_code=st.country_code
                    JOIN commodities h ON h.hs2_code=st.hs2_code
                    JOIN time_periods t ON t.report_year=CAST(LEFT(st.period,4) AS UNSIGNED)
                        AND t.report_month=CAST(RIGHT(st.period,2) AS UNSIGNED)
                    JOIN trade_flows f ON f.port_id=p.port_id AND f.country_id=c.country_id
                        AND f.commodity_id=h.commodity_id AND f.period_id=t.period_id
                    WHERE st.source_file_id=%s""", (source_id,))
                inputs.require(cursor.fetchone()[0] == len(staged),
                               "Completed source has accepted rows without facts.")
                completed[path] = {"batch_id": batch["batch_id"], "source_file_id": source_id,
                                   "run_id": run_id, "rows": len(staged)}
    finally:
        connection.rollback()
    return completed


def progress_path(run_id):
    return PROGRESS / f"run_{run_id}.json"


def save_progress(root, result):
    atomic_write(Path(root) / progress_path(result["run_id"]), json_bytes(result))


def finish_run(connection, run_id, status, error=None):
    with connection.cursor() as cursor:
        cursor.execute("UPDATE pipeline_runs SET status=%s,finished_at=%s,error_message=%s WHERE run_id=%s",
                       (status, mysql_utc(datetime.now(timezone.utc)), error, run_id))
    connection.commit()


def summary(result, approved):
    loaded = result["loaded_batches"]
    return {"phase": "7.3", "status": "complete", "run_id": result["run_id"],
            "approved_manifest_sha256": result["approved_manifest_sha256"],
            "dataset_fingerprint_sha256": result["dataset_fingerprint_sha256"],
            "approved_batches": approved["approved_batch_count"],
            "approved_rows": approved["approved_row_count"],
            "previously_completed_batches": result["previously_completed_batches"],
            "loaded_batches": len(loaded),
            "raw_rows_loaded": sum(b["raw_rows"] for b in loaded),
            "accepted_rows_loaded": sum(b["accepted"] for b in loaded),
            "staged_rows_loaded": sum(b["staged"] for b in loaded),
            "inserted_facts": sum(b["inserted"] for b in loaded),
            "unchanged_facts": sum(b["unchanged"] for b in loaded),
            "quality_results_loaded": sum(b["quality_results"] for b in loaded),
            "rejected_rows_loaded": sum(b["rejected"] for b in loaded),
            "final_fact_rows": result["final_fact_rows"],
            "matching_final_facts": result["matching_final_facts"],
            "http_calls": 0, "progress_log": str(progress_path(result["run_id"])),
            "completed_at_utc": datetime.now(timezone.utc).isoformat()}


def report_markdown(result):
    resume = result.get("resume_check")
    resume_section = ""
    if resume:
        resume_section = f"""
## Completed-run check

At {resume['checked_at_utc']} UTC, a second execution verified all
{resume['verified_batches']:,} completed batches and exited without starting a
new run or writing database rows.
"""
    return f"""# Phase 7.3 complete approved-data load

**PASS:** all {result['approved_batches']:,} approved month-port batches have
verified Phase 7 source, staging and quality evidence. Run `{result['run_id']}`
loaded {result['loaded_batches']:,} batches and reused
{result['previously_completed_batches']:,} previously completed batches.

| Measure | Count |
| --- | ---: |
| Approved / final fact rows | {result['approved_rows']:,} / {result['final_fact_rows']:,} |
| New / unchanged facts in this run | {result['inserted_facts']:,} / {result['unchanged_facts']:,} |
| Source rows / accepted staged rows in this run | {result['raw_rows_loaded']:,} / {result['staged_rows_loaded']:,} |
| Quality results in this run | {result['quality_results_loaded']:,} |
| Rejected rows in this run | {result['rejected_rows_loaded']:,} |

The final read-only approved-snapshot check matched all
{result['matching_final_facts']:,} facts with no conflicting or unexpected keys.
No Census API call was made. Individual committed batch outcomes are in the
ignored local progress log `{result['progress_log']}`. Detailed full-load
reconciliation and rerun checks remain Phase 7.4 work.
{resume_section}
""".rstrip() + "\n"


def run(*, execute=False, limit=None, root=ROOT, connection=None, failure_hook=None):
    """Preview offline or resume approved batches using database evidence."""
    inputs.require(limit is None or (type(limit) is int and limit > 0), "Limit must be positive.")
    root = Path(root)
    scope = load_frozen_scope(root / "config/frozen_scope_v1.json")
    approved, candidate, file_checks = preflight.prepare_inputs(root, scope)
    if not execute:
        print(f"Phase 7.3 preview: {len(candidate['batches']):,} approved batches, "
              f"{approved['approved_row_count']:,} rows; no database or API access.")
        return None
    owned = connection is None
    if owned:
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        connection = connect_project_database()
    try:
        gate = preflight.audit(root, scope, connection)
        inputs.require(gate["status"] == "go", "Phase 7.1 full-load gate did not pass.")
        rules = quality_index(root, approved, candidate)
        completed = completed_sources(connection, root, scope, approved, candidate, rules)
        pending = [b for b in candidate["batches"] if b["files"]["raw_json"]["path"] not in completed]
        if not pending:
            inputs.require(gate["counts"]["existing_fact_rows"] == approved["approved_row_count"],
                           "All sources exist but approved fact count is incomplete.")
            print("Phase 7.3 already complete; all approved batches and facts verified.")
            return None
        selected = pending if limit is None else pending[:limit]
        with connection.cursor() as cursor:
            cursor.execute("""INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256)
                VALUES ('phase7_full_load',%s,%s)""", (scope.scope_version, scope.sha256))
            run_id = cursor.lastrowid
        connection.commit()
        result = {"phase": "7.3", "status": "running", "run_id": run_id,
                  "approved_manifest_sha256": file_checks["approved_manifest_sha256"],
                  "dataset_fingerprint_sha256": file_checks["dataset_fingerprint_sha256"],
                  "approved_batches": len(candidate["batches"]),
                  "previously_completed_batches": len(completed),
                  "selected_batches": len(selected), "loaded_batches": [],
                  "started_at_utc": datetime.now(timezone.utc).isoformat(), "http_calls": 0}
        save_progress(root, result)
        try:
            for number, batch in enumerate(selected, 1):
                item = load_full.prepare_batch(root, scope, approved, batch)
                rejected = load_full.rejections_for_batch(root, approved, batch) if batch["rejected_rows"] else []
                batch_result = load_full.load_batch(connection, run_id, item, rules[batch["batch_id"]],
                                                    rejected, failure_hook=failure_hook)
                result["loaded_batches"].append(batch_result)
                save_progress(root, result)
                if number % 25 == 0 or number == len(selected):
                    print(f"Phase 7.3 committed {number:,}/{len(selected):,} selected batches "
                          f"(run {run_id}).", flush=True)
            if limit is None or len(selected) == len(pending):
                final = preflight.audit(root, scope, connection)
                inputs.require(final["counts"]["existing_fact_rows"] == approved["approved_row_count"]
                               and final["counts"]["matching_existing_facts"] == approved["approved_row_count"]
                               and final["counts"]["candidate_new_facts"] == 0,
                               "Final approved dataset is not fully represented in MySQL.")
                result["final_fact_rows"] = final["counts"]["existing_fact_rows"]
                result["matching_final_facts"] = final["counts"]["matching_existing_facts"]
                result["status"] = "complete"
                finish_run(connection, run_id, "success")
                save_progress(root, result)
                public = summary(result, approved)
                atomic_write(root / RESULTS, json_bytes(public))
                atomic_write(root / REPORT, report_markdown(public).encode())
            else:
                result["status"] = "partial"
                finish_run(connection, run_id, "success")
                save_progress(root, result)
            return result
        except BaseException:
            connection.rollback()
            result["status"] = "failed"
            result["failed_batch_id"] = batch["batch_id"] if "batch" in locals() else None
            result["error"] = "The current batch rolled back; earlier committed batches remain."
            finish_run(connection, run_id, "failed", result["error"])
            save_progress(root, result)
            raise
    finally:
        if owned:
            connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Resume the approved MySQL load.")
    parser.add_argument("--limit", type=int, help="Load only the next N unfinished batches for a bounded trial.")
    args = parser.parse_args()
    try:
        run(execute=args.execute, limit=args.limit)
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, mysql.connector.Error, KeyboardInterrupt):
        raise SystemExit("STOP: Phase 7.3 halted. The current batch was rolled back; "
                         "earlier committed batches can be verified on resume. Private details omitted.") from None


if __name__ == "__main__":
    main()
