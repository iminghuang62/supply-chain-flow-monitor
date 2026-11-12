"""Phase 7.4: independently reconcile the approved files and full MySQL load.

Use --verify-rerun after the read-only audit to repeat the completed coordinator
and prove it leaves facts and audit counts unchanged. No Census requests or DDL.
"""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path

import mysql.connector

from pipeline import preflight_full_load as preflight, run_full_load as full
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import OUTPUT_FIELDS, atomic_write, json_bytes
from pipeline.load_pilot import KEY_FIELDS, VALUE_FIELDS, check_schema
from pipeline.mysql_connection import connect_project_database, mysql_utc
from pipeline.scope import ROOT, load_frozen_scope

RESULTS = Path("reports/phase7_4_reconciliation_results.json")
REPORT = Path("reports/phase7_4_reconciliation_verification.md")


def approved_rows(root, scope, approved, candidate):
    """Build expected business rows from the SHA-verified CSVs, not loader logs."""
    by_path, facts = {}, {}
    for batch in candidate["batches"]:
        path = batch["files"]["raw_json"]["path"]
        meta = json.loads(preflight.checked_reference(root, batch["files"]["metadata_json"]))
        content = preflight.checked_reference(root, batch["files"]["processed_csv"])
        reader = csv.DictReader(io.StringIO(content.decode("utf-8"), newline=""), strict=True)
        inputs.require(reader.fieldnames == list(OUTPUT_FIELDS), "Approved CSV header changed.")
        rows = []
        for row in reader:
            key = tuple(row[field] for field in KEY_FIELDS)
            values = tuple(preflight.exact_measure(row[field], required=(field == VALUE_FIELDS[0]))
                           for field in VALUE_FIELDS)
            labels = (row["port_name"], row["country_name"], row["hs2_description"])
            inputs.require(key not in facts and key[:2] == (batch["period"], batch["port_code"])
                           and row["scope_version"] == scope.scope_version
                           and row["scope_sha256"] == scope.sha256,
                           "Approved CSV contains a duplicate or wrong-scope key.")
            scope.validate_membership(period=key[0], port_code=key[1],
                                      country_code=key[2], hs2_code=key[3])
            facts[key] = (values, labels, path)
            rows.append((key, values, row["quality_flags"] or None, row["source_last_update"]))
        inputs.require(len(rows) == batch["candidate_rows"]
                       and batch["raw_rows"] == len(rows) + batch["excluded_rows"] + batch["rejected_rows"],
                       "Approved batch count does not reconcile.")
        by_path[path] = {"batch": batch, "meta": meta, "rows": rows}
    inputs.require(len(by_path) == approved["approved_batch_count"]
                   and len(facts) == approved["approved_row_count"],
                   "Approved source or fact inventory is incomplete.")
    return by_path, facts


def load_execution_evidence(root, approved):
    """Reconcile logged insert/unchanged outcomes from all successful Phase 7 runs."""
    one = json.loads((Path(root) / "reports/phase7_2_loader_results.json").read_bytes())
    final = json.loads((Path(root) / full.RESULTS).read_bytes())
    inputs.require(one["run_status"] == "success" and final["status"] == "complete"
                   and one["approved_manifest_sha256"] == final["approved_manifest_sha256"]
                   and final["approved_manifest_sha256"] == inputs.sha(
                       inputs.read_local(root, "reports/phase6_approved_input_manifest.json"))
                   and final["dataset_fingerprint_sha256"] == approved["dataset_fingerprint_sha256"],
                   "Phase 7 execution summaries do not share the approved snapshot.")
    records = [{key: one[key] for key in ("batch_id", "source_file_id", "raw_rows", "accepted",
                 "excluded", "rejected", "staged", "inserted", "unchanged", "quality_results")}]
    run_ids = {one["run_id"]}
    for path in sorted((Path(root) / full.PROGRESS).glob("run_*.json")):
        progress = json.loads(path.read_bytes())
        inputs.require(progress["phase"] == "7.3" and progress["status"] in ("partial", "complete")
                       and progress["dataset_fingerprint_sha256"] == approved["dataset_fingerprint_sha256"]
                       and progress["approved_manifest_sha256"] == final["approved_manifest_sha256"]
                       and path.name == f"run_{progress['run_id']}.json",
                       "Phase 7 progress log differs from the approved execution.")
        run_ids.add(progress["run_id"])
        records.extend(progress["loaded_batches"])
    inputs.require(len(records) == approved["approved_batch_count"]
                   and len({r["batch_id"] for r in records}) == len(records)
                   and len({r["source_file_id"] for r in records}) == len(records)
                   and len(run_ids) >= 2,
                   "Phase 7 execution logs do not cover each approved batch exactly once.")
    totals = {name: sum(r[name] for r in records) for name in
              ("raw_rows", "accepted", "excluded", "rejected", "staged",
               "inserted", "unchanged", "quality_results")}
    inputs.require(totals["raw_rows"] == approved["row_outcomes"]["raw_rows"]
                   and totals["accepted"] == approved["approved_row_count"]
                   and totals["excluded"] == approved["row_outcomes"]["excluded_rows"]
                   and totals["rejected"] == approved["row_outcomes"]["rejected_rows"]
                   and totals["staged"] == totals["accepted"]
                   and totals["inserted"] + totals["unchanged"] == totals["accepted"]
                   and totals["quality_results"] == approved["local_rule_evidence"]["records"],
                   "Phase 7 insert/unchanged or row-outcome logs do not reconcile.")
    return {"run_ids": sorted(run_ids), "records": records, "totals": totals,
            "failed_rollback_run_id": one["rollback_test"]["run_id"]}


def audit_database(connection, root, scope, approved, by_path, expected_facts, rules, logged):
    """One consistent read-only snapshot of all Phase 7 lineage and facts."""
    check_schema(connection)
    expected_by_id = {r["source_file_id"]: r for r in logged["records"]}
    result = {"checks": {}, "counts": {}, "fact_fingerprint_sha256": None}
    connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("""SELECT r.run_id,r.status,r.finished_at,r.scope_version,r.scope_sha256,
                r.error_message FROM pipeline_runs r WHERE r.pipeline_name='phase7_full_load'""")
            runs = {r[0]: r for r in cursor.fetchall()}
            inputs.require(set(logged["run_ids"]) <= set(runs)
                           and all(runs[rid][1] == "success" and runs[rid][2] is not None
                                   and runs[rid][3:5] == (scope.scope_version, scope.sha256)
                                   for rid in logged["run_ids"]),
                           "Successful Phase 7 run audits are missing or have the wrong scope.")
            failed_id = logged["failed_rollback_run_id"]
            inputs.require(failed_id in runs and runs[failed_id][1] == "failed",
                           "Expected rollback run audit is missing.")
            cursor.execute("""SELECT s.source_file_id,s.run_id,s.file_path,s.payload_sha256,
                s.raw_row_count,s.http_status,s.endpoint,s.request_parameters,s.retrieved_at,
                s.response_size_bytes,s.source_last_update
                FROM source_files s JOIN pipeline_runs r ON r.run_id=s.run_id
                WHERE r.pipeline_name='phase7_full_load'""")
            sources = cursor.fetchall()
            inputs.require(len(sources) == len(by_path) == len({s[2] for s in sources})
                           and {s[0] for s in sources} == set(expected_by_id),
                           "Phase 7 source IDs or paths differ from approved execution logs.")
            source_ids = set()
            stage_total = quality_total = rejected_total = 0
            for (sid, rid, path, digest, raw_count, http_status, endpoint, request,
                 retrieved, response_bytes, source_update) in sources:
                spec = by_path.get(path)
                inputs.require(spec is not None and sid not in source_ids and rid in logged["run_ids"],
                               "Phase 7 source is unapproved or linked to the wrong run.")
                source_ids.add(sid)
                batch, meta, rows = spec["batch"], spec["meta"], spec["rows"]
                log = expected_by_id[sid]
                updates = sorted({r[3] for r in rows if r[3] != ""})
                expected_update = updates[0] if len(updates) == 1 else None
                measured = (meta.get("retrieval_measurements") or {}).get("response_body_bytes")
                inputs.require(log["batch_id"] == batch["batch_id"]
                               and digest == batch["files"]["raw_json"]["sha256"]
                               and raw_count == batch["raw_rows"] == log["raw_rows"]
                               and http_status == meta["http_status"] and endpoint == meta["endpoint"]
                               and json.loads(request) == meta["request"]
                               and retrieved == mysql_utc(datetime.fromisoformat(meta["retrieved_at_utc"]))
                               and response_bytes == measured and source_update == expected_update,
                               "Phase 7 source metadata differs from approved files.")
                cursor.execute("""SELECT source_row_number,period,port_code,country_code,hs2_code,
                    general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                    containerized_vessel_shipping_weight_kg,quality_flags,run_id
                    FROM stage_trade_flows WHERE source_file_id=%s ORDER BY source_row_number""", (sid,))
                staged = cursor.fetchall()
                inputs.require(len(staged) == len(rows) == log["staged"]
                               and all(staged[i] == (i + 1, *row[0], *row[1], row[2], rid)
                                       for i, row in enumerate(rows)),
                               "Phase 7 staging differs from approved CSV rows or source run.")
                stage_total += len(staged)
                cursor.execute("""SELECT rule_name,status,affected_rows,checked_at,run_id
                    FROM data_quality_results WHERE source_file_id=%s""", (sid,))
                saved_rules = cursor.fetchall()
                expected_rules = [(*rule, rid) for rule in rules[batch["batch_id"]]]
                inputs.require(len(saved_rules) == len(expected_rules) == log["quality_results"]
                               and sorted(saved_rules) == sorted(expected_rules),
                               "Phase 7 quality results differ from approved rules or source run.")
                quality_total += len(saved_rules)
                cursor.execute("SELECT COUNT(*) FROM rejected_records WHERE source_file_id=%s", (sid,))
                rejected = cursor.fetchone()[0]
                inputs.require(rejected == batch["rejected_rows"] == log["rejected"],
                               "Phase 7 rejected-row count differs from approval.")
                rejected_total += rejected
            cursor.execute("SELECT COUNT(*) FROM source_files WHERE run_id=%s", (failed_id,))
            inputs.require(cursor.fetchone()[0] == 0, "Failed rollback run retained source rows.")
            cursor.execute("SELECT COUNT(*) FROM stage_trade_flows WHERE run_id=%s", (failed_id,))
            inputs.require(cursor.fetchone()[0] == 0, "Failed rollback run retained staging rows.")
            cursor.execute("SELECT COUNT(*) FROM data_quality_results WHERE run_id=%s", (failed_id,))
            inputs.require(cursor.fetchone()[0] == 0, "Failed rollback run retained quality rows.")
            digest = hashlib.sha256()
            seen = set()
            phase7_origins = pilot_origins = 0
            cursor.execute("""SELECT f.flow_id,t.report_year,t.report_month,p.port_code,p.port_name,
                c.country_code,c.country_name,h.hs2_code,h.hs2_description,
                f.general_import_value_usd,f.vessel_shipping_weight_kg,
                f.air_shipping_weight_kg,f.containerized_vessel_shipping_weight_kg,
                f.source_file_id,f.loaded_at,s.file_path,r.pipeline_name
                FROM trade_flows f JOIN ports p USING(port_id) JOIN countries c USING(country_id)
                JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)
                JOIN source_files s USING(source_file_id) JOIN pipeline_runs r ON r.run_id=s.run_id
                ORDER BY f.flow_id""")
            for (flow_id, year, month, port, port_name, country, country_name, hs2, hs2_name,
                 *tail) in cursor:
                value, vessel, air, container, source_id, loaded_at, source_path, pipeline_name = tail
                key = (f"{year:04d}-{month:02d}", port, country, hs2)
                expected = expected_facts.get(key)
                inputs.require(expected is not None and key not in seen
                               and (value, vessel, air, container) == expected[0]
                               and (port_name, country_name, hs2_name) == expected[1]
                               and source_path == expected[2]
                               and pipeline_name in ("phase4_pilot_load", "phase7_full_load"),
                               "A fact key, measure, label or source lineage differs from approval.")
                seen.add(key)
                phase7_origins += pipeline_name == "phase7_full_load"
                pilot_origins += pipeline_name == "phase4_pilot_load"
                digest.update(json.dumps((flow_id, key, tuple(str(v) if v is not None else None
                         for v in (value, vessel, air, container)), source_id,
                         loaded_at.isoformat(timespec="microseconds")), separators=(",", ":")).encode() + b"\n")
            inputs.require(len(seen) == len(expected_facts)
                           and phase7_origins == logged["totals"]["inserted"]
                           and pilot_origins == logged["totals"]["unchanged"],
                           "Final fact count or inserted/unchanged lineage differs.")
            counts = {"approved_batches": len(by_path), "phase7_sources": len(sources),
                      "raw_rows": sum(b["batch"]["raw_rows"] for b in by_path.values()),
                      "accepted": len(expected_facts), "excluded": approved["row_outcomes"]["excluded_rows"],
                      "rejected": rejected_total, "staged": stage_total, "quality_results": quality_total,
                      "inserted": phase7_origins, "unchanged": pilot_origins, "facts": len(seen)}
            inputs.require(counts["raw_rows"] == counts["accepted"] + counts["excluded"] + counts["rejected"]
                           and counts["staged"] == counts["accepted"]
                           and counts["inserted"] + counts["unchanged"] == counts["facts"]
                           and counts["facts"] == approved["approved_row_count"]
                           and counts["quality_results"] == approved["local_rule_evidence"]["records"],
                           "Full-load source-to-fact arithmetic differs.")
            result["counts"] = counts
            result["fact_fingerprint_sha256"] = digest.hexdigest()
            result["run_ids"] = sorted(runs)
            result["successful_run_ids"] = logged["run_ids"]
            result["failed_rollback_run_id"] = failed_id
            for table, pk in (("pipeline_runs", "run_id"), ("source_files", "source_file_id"),
                              ("stage_trade_flows", "stage_id"), ("trade_flows", "flow_id"),
                              ("data_quality_results", "quality_result_id"),
                              ("rejected_records", "rejected_record_id")):
                cursor.execute(f"SELECT COUNT(*),COALESCE(MAX({pk}),0) FROM {table}")
                result.setdefault("table_counters", {})[table] = [int(value) for value in cursor.fetchone()]
        result["checks"] = {"approved_source_inventory": True, "exact_staging_rows": True,
                            "same_run_quality_results": True, "raw_outcomes_reconcile": True,
                            "exact_fact_keys_values_and_lineage": True,
                            "inserted_and_unchanged_reconcile": True, "failed_run_rolled_back": True}
        return result
    finally:
        connection.rollback()


def report_markdown(result):
    c, repeat = result["counts"], result.get("repeat_check")
    repeat_line = (f"The completed-run repeat left the fact fingerprint unchanged and created "
                   f"no new run or audit rows: **{'PASS' if repeat and repeat['pass'] else 'not run'}**.")
    return f"""# Phase 7.4 full-load reconciliation

**PASS:** all approved sources, staged rows, quality results and facts match in
one consistent read-only MySQL snapshot. The failed test run
`{result['failed_rollback_run_id']}` retained no batch rows.

| Outcome | Expected | Observed |
| --- | ---: | ---: |
| Approved Phase 7 source batches | 1,260 | {c['phase7_sources']:,} |
| Raw rows | 325,287 | {c['raw_rows']:,} |
| Accepted / staged rows | 325,287 | {c['accepted']:,} / {c['staged']:,} |
| Excluded / rejected rows | 0 / 0 | {c['excluded']:,} / {c['rejected']:,} |
| Quality results | 13,860 | {c['quality_results']:,} |
| Inserted / existing pilot facts | 323,053 / 2,234 | {c['inserted']:,} / {c['unchanged']:,} |
| Unique final facts | 325,287 | {c['facts']:,} |

Every source has the approved path, checksum, metadata and run; every staging
row matches an approved CSV row; every source has its 11 approved quality
results with the same run ID. Each fact has the approved business key, exact
value, label and source path. Missing values were compared separately from
reported zeros. Raw = accepted + excluded + rejected, and inserted + unchanged
= final facts. {repeat_line}

The conflict guard was tested on a disposable MySQL database; a conflicting
existing value caused a rollback and was not overwritten. The full load made
no Census API requests. Database size reporting remains Phase 7.5.
"""


def run(*, verify_rerun=False, root=ROOT, connection=None):
    root = Path(root)
    scope = load_frozen_scope(root / "config/frozen_scope_v1.json")
    approved, candidate, files = preflight.prepare_inputs(root, scope)
    by_path, expected_facts = approved_rows(root, scope, approved, candidate)
    rules = full.quality_index(root, approved, candidate)
    logged = load_execution_evidence(root, approved)
    owned = connection is None
    if owned:
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        connection = connect_project_database()
    try:
        before = audit_database(connection, root, scope, approved, by_path, expected_facts, rules, logged)
        result = {"phase": "7.4", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                  "approved_manifest_sha256": files["approved_manifest_sha256"],
                  "dataset_fingerprint_sha256": files["dataset_fingerprint_sha256"],
                  **before, "logged_outcomes": logged["totals"], "http_calls": 0}
        if verify_rerun:
            rerun = full.run(execute=True, root=root, connection=connection)
            inputs.require(rerun is None, "Completed coordinator unexpectedly loaded another batch.")
            after = audit_database(connection, root, scope, approved, by_path, expected_facts, rules, logged)
            match = (before["counts"] == after["counts"]
                     and before["fact_fingerprint_sha256"] == after["fact_fingerprint_sha256"]
                     and before["table_counters"] == after["table_counters"]
                     and before["run_ids"] == after["run_ids"])
            inputs.require(match, "Completed-run repeat changed database facts or audit counts.")
            result["repeat_check"] = {"pass": True, "new_runs": 0, "database_row_changes": 0,
                                      "fact_fingerprint_before": before["fact_fingerprint_sha256"],
                                      "fact_fingerprint_after": after["fact_fingerprint_sha256"]}
    finally:
        if owned:
            connection.close()
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 7.4 PASS: {result['counts']['facts']:,} exact facts, "
          f"{result['counts']['phase7_sources']:,} sources; see {REPORT}.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-rerun", action="store_true",
                        help="Repeat the completed coordinator and compare before/after snapshots.")
    args = parser.parse_args()
    try:
        run(verify_rerun=args.verify_rerun)
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, csv.Error, mysql.connector.Error):
        raise SystemExit("STOP: Phase 7.4 reconciliation failed. No database writes were requested; "
                         "inspect the approved files, lineage and local MySQL snapshot.") from None


if __name__ == "__main__":
    main()
