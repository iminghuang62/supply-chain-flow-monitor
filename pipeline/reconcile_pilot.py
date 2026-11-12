"""Read-only Phase 4.5 reconciliation of the reviewed pilot load checkpoint.

Run: python -m pipeline.reconcile_pilot
Only local reports are written. No API calls, DDL, database DML or reloads.
"""

from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import mysql.connector

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.load_pilot import KEY_FIELDS, VALUE_FIELDS, prepare_pilot, require
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


def load_checkpoint(root, scope, manifest_digest):
    path = Path(root) / "reports/phase4_load_results.json"
    checkpoint = json.loads(path.read_text())
    require(checkpoint["status"] == "complete" and checkpoint["scope_sha256"] == scope.sha256
            and checkpoint["manifest_sha256"] == manifest_digest, "Load checkpoint does not match reviewed inputs.")
    runs = checkpoint["load_runs"]
    require(len(runs) == 2 and len({r["run_id"] for r in runs}) == 2
            and len(runs[0]["batches"]) == 1 and len(runs[1]["batches"]) == 9,
            "Expected the first-batch and nine-batch load checkpoint.")
    for run in runs:
        require(run["status"] == "success" and run["manifest_sha256"] == manifest_digest,
                "Load checkpoint includes an unsuccessful/different execution.")
        relative = Path(run["report_path"])
        target = Path(root) / relative
        require(not relative.is_absolute() and target.resolve().is_relative_to(Path(root).resolve()),
                "Execution report is outside the project.")
        data = target.read_bytes()
        require(hashlib.sha256(data).hexdigest() == run["report_sha256"], "Load execution report hash differs.")
        saved = json.loads(data)
        require(saved == {k: v for k, v in run.items() if k not in ("report_path", "report_sha256")},
                "Copied load evidence differs from its execution report.")
    return checkpoint, hashlib.sha256(path.read_bytes()).hexdigest()


def read_snapshot(connection, run_ids, items, *, include_dimensions=False):
    """Take one consistent repeatable-read snapshot, enforced read-only by MySQL."""
    placeholders = ",".join(["%s"] * len(run_ids))
    snapshot = {}
    connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SELECT VERSION() AS version, DATABASE() AS database_name")
            snapshot["server"] = cursor.fetchone()
            cursor.execute(f"SELECT * FROM pipeline_runs WHERE run_id IN ({placeholders})", tuple(run_ids))
            snapshot["runs"] = cursor.fetchall()
            cursor.execute(f"SELECT * FROM source_files WHERE run_id IN ({placeholders})", tuple(run_ids))
            snapshot["sources"] = cursor.fetchall()
            cursor.execute(f"""SELECT st.* FROM stage_trade_flows st LEFT JOIN source_files sf
                ON sf.source_file_id=st.source_file_id
                WHERE st.run_id IN ({placeholders}) OR sf.run_id IN ({placeholders})""", tuple(run_ids) * 2)
            snapshot["staging"] = cursor.fetchall()
            cursor.execute(f"""SELECT q.* FROM data_quality_results q LEFT JOIN source_files sf
                ON sf.source_file_id=q.source_file_id
                WHERE q.run_id IN ({placeholders}) OR sf.run_id IN ({placeholders})""", tuple(run_ids) * 2)
            snapshot["quality"] = cursor.fetchall()
            cursor.execute(f"""SELECT rr.rejected_record_id,rr.source_file_id,
                (CHAR_LENGTH(rr.rejection_reason)>0) AS has_reason
                FROM rejected_records rr JOIN source_files sf USING(source_file_id)
                WHERE sf.run_id IN ({placeholders})""", tuple(run_ids))
            snapshot["rejected"] = cursor.fetchall()
            # Do not restrict country/HS2 here: unexpected keys in a pilot batch must be detected.
            predicates = " OR ".join(["(t.report_year=%s AND t.report_month=%s AND p.port_code=%s)"] * len(items))
            params = tuple(value for item in items for value in (
                int(item["batch"].period[:4]), int(item["batch"].period[5:]), item["batch"].port_code))
            cursor.execute(f"""SELECT f.*,t.report_year,t.report_month,p.port_code,c.country_code,h.hs2_code
                FROM trade_flows f JOIN ports p USING(port_id) JOIN countries c USING(country_id)
                JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)
                WHERE {predicates}""", params)
            snapshot["facts"] = cursor.fetchall()
            counts = {}
            for table in ("pipeline_runs", "source_files", "stage_trade_flows", "trade_flows", "data_quality_results", "rejected_records"):
                cursor.execute(f"SELECT COUNT(*) AS rows_in_table FROM {table}")
                counts[table] = cursor.fetchone()["rows_in_table"]
            snapshot["global_table_counts"] = counts
            if include_dimensions:
                dimensions = {}
                for table in ("ports", "countries", "commodities", "time_periods"):
                    cursor.execute(f"SELECT * FROM {table}")
                    dimensions[table] = cursor.fetchall()
                snapshot["dimensions"] = dimensions
        return snapshot
    finally:
        connection.rollback()  # End the read-only snapshot even after an error.


def fact_key(row):
    return (f"{row['report_year']:04d}-{row['report_month']:02d}", row["port_code"], row["country_code"], row["hs2_code"])


def analyze(scope, items, checkpoint, snapshot, root=ROOT):
    """Compare full keys/values, provenance and audit arithmetic independently."""
    issues = []
    def check(condition, message):
        if not condition:
            issues.append(message)

    expected = {tuple(r[k] for k in KEY_FIELDS): tuple(r[k] for k in VALUE_FIELDS)
                for item in items for r in item["records"]}
    check(len(expected) == sum(len(i["records"]) for i in items), "Duplicate keys in accepted files.")
    facts = {}
    duplicates = 0
    for row in snapshot["facts"]:
        key = fact_key(row)
        duplicates += key in facts
        facts[key] = row
    missing = set(expected) - set(facts)
    unexpected = set(facts) - set(expected)
    mismatches = sum(tuple(facts[k][f] for f in VALUE_FIELDS) != values
                     for k, values in expected.items() if k in facts)
    check(not duplicates, "Duplicate fact business keys.")
    check(not missing, "Missing pilot fact keys.")
    check(not unexpected, "Unexpected fact keys within pilot month-port batches.")
    check(not mismatches, "Fact measures differ from accepted files, including NULL/zero differences.")

    runs = {r["run_id"]: r for r in snapshot["runs"]}
    sources = {s["source_file_id"]: s for s in snapshot["sources"]}
    expected_sources = {b["source_file_id"] for r in checkpoint["load_runs"] for b in r["batches"]}
    check(set(sources) == expected_sources, "Source records differ from the load checkpoint.")
    check(set(runs) == {r["run_id"] for r in checkpoint["load_runs"]}, "Missing checkpoint run audit.")
    items_by_batch = {(i["batch"].period, i["batch"].port_code): i for i in items}
    check([(b["period"], b["port_code"]) for b in checkpoint["load_runs"][-1]["batches"]]
          == list(items_by_batch), "Main load does not cover all nine expected batches exactly once.")
    check([(b["period"], b["port_code"]) for b in checkpoint["load_runs"][0]["batches"]]
          == [next(iter(items_by_batch))], "Initial load is not the agreed first batch.")

    cross_run = sum(row["source_file_id"] is not None and (
        row["source_file_id"] not in sources or row["run_id"] != sources[row["source_file_id"]]["run_id"])
        for row in snapshot["staging"] + snapshot["quality"])
    check(not cross_run, "Staging or quality results reference a source from the wrong run.")
    check(not snapshot["rejected"], "Unexpected persisted rejection rows for fully accepted pilot inputs; review source IDs in MySQL.")
    earlier_origins = {}
    batches = []
    for recorded_run in checkpoint["load_runs"]:
        run_id = recorded_run["run_id"]
        db_run = runs.get(run_id, {})
        check(db_run.get("status") == recorded_run["status"] == "success"
              and db_run.get("finished_at") is not None and db_run.get("error_message") is None,
              f"Run {run_id}: unsuccessful/incomplete run audit.")
        check(db_run.get("pipeline_name") == "phase4_pilot_load" and db_run.get("scope_sha256") == scope.sha256
              and db_run.get("scope_version") == scope.scope_version, f"Run {run_id}: scope/run identity differs.")
        run_batches = []
        for logged in recorded_run["batches"]:
            before = len(issues)
            period, port, source_id = logged["period"], logged["port_code"], logged["source_file_id"]
            item = items_by_batch.get((period, port))
            if item is None:
                check(False, f"Run {run_id}: unexpected batch in load evidence.")
                continue
            label = f"Run {run_id}, {period}/{port}"
            source = sources.get(source_id, {})
            raw_path = Path(root) / item["raw_path"]
            payload = json.loads(raw_path.read_bytes())
            raw_count = len(payload) - 1 if payload else 0
            processed = Path(root) / "data/processed" / f"mvp_{scope.scope_version}" / period / f"{port}_all_hs2.csv"
            with processed.open(newline="") as handle:
                csv_count = sum(1 for _ in csv.DictReader(handle))
            accepted = len(item["records"])
            # prepare_pilot parses every row strictly; a failed batch never reaches this audit.
            check(raw_count == accepted == csv_count, label + ": source/accepted/CSV counts differ.")
            check(source.get("run_id") == run_id and source.get("file_path") == item["raw_path"]
                  and source.get("payload_sha256") == item["metadata"]["payload_sha256"]
                  and source.get("endpoint") == item["metadata"]["endpoint"]
                  and source.get("retrieved_at") == item["retrieved_at"]
                  and source.get("raw_row_count") == raw_count
                  and source.get("http_status") == item["metadata"]["http_status"], label + ": source provenance differs.")
            try:
                request = json.loads(source.get("request_parameters", "null"))
            except (ValueError, TypeError):
                request = None
            check(request == item["metadata"]["request"], label + ": source request differs.")
            tokens = sorted({r["source_last_update"] for r in item["records"] if r["source_last_update"] is not None})
            check(source.get("source_last_update") == (tokens[0] if len(tokens) == 1 else None),
                  label + ": source update token differs.")
            check(source.get("response_size_bytes") is None, label + ": unknown HTTP size was replaced with a number.")

            stage = sorted((r for r in snapshot["staging"] if r["source_file_id"] == source_id),
                           key=lambda r: r["source_row_number"])
            expected_stage = [(n, *(r[k] for k in KEY_FIELDS), *(r[k] for k in VALUE_FIELDS), r["quality_flags"] or "")
                              for n, r in enumerate(item["records"], 1)]
            actual_stage = [(r["source_row_number"], *(r[k] for k in KEY_FIELDS),
                             *(r[k] for k in VALUE_FIELDS), r["quality_flags"] or "") for r in stage]
            check(actual_stage == expected_stage, label + ": staging rows/keys/measures/flags differ.")
            inserted = unchanged = matched = 0
            for row in item["records"]:
                key = tuple(row[k] for k in KEY_FIELDS)
                fact = facts.get(key)
                if fact is not None and tuple(fact[f] for f in VALUE_FIELDS) == tuple(row[f] for f in VALUE_FIELDS):
                    matched += 1
                    if fact["source_file_id"] == source_id:
                        inserted += 1
                    else:
                        unchanged += 1
                        check(fact["source_file_id"] in earlier_origins.get(key, set()),
                              label + ": unchanged fact does not retain an earlier reviewed source.")
                earlier_origins.setdefault(key, set()).add(source_id)
            check(matched == accepted and inserted + unchanged == accepted, label + ": accepted facts do not reconcile.")
            for field, value in (("source_rows", raw_count), ("staged_rows", len(stage)), ("inserted", inserted),
                                 ("unchanged", unchanged), ("excluded", 0), ("rejected", 0)):
                check(logged.get(field) == value, label + f": recorded {field} differs from independent counts.")
            check(logged.get("status") == "committed", label + ": uncommitted batch in evidence.")
            quality = [q for q in snapshot["quality"] if q["source_file_id"] == source_id]
            flags = sum(bool(r["quality_flags"]) for r in item["records"])
            check(Counter(q["rule_name"] for q in quality) == Counter({"pilot_source_staging_facts": 1, "pilot_quality_flags": 1}),
                  label + ": missing/duplicate source quality results.")
            for q in quality:
                expected_status = "warning" if q["rule_name"] == "pilot_quality_flags" and flags else "pass"
                check(q["run_id"] == run_id and q["status"] == expected_status
                      and q["affected_rows"] == (flags if q["rule_name"] == "pilot_quality_flags" else 0),
                      label + ": quality status/count differs.")
                try:
                    details = json.loads(q["details"])
                except (ValueError, TypeError):
                    details = {}
                check(all(k in details and details[k] == v for k, v in {"rows": raw_count, "staged": len(stage),
                      "inserted": inserted, "unchanged": unchanged, "raw_json_file_bytes": item["raw_file_bytes"],
                      "http_response_bytes": None, "source_last_update_tokens": tokens,
                      "quality_flags": sorted({flag for r in item["records"] for flag in r["quality_flags"].split(";") if flag})}.items()),
                      label + ": quality details differ from files/database.")
            outcome = {"run_id": run_id, "period": period, "port_code": port, "source_file_id": source_id,
                       "raw_rows": raw_count, "accepted_rows": accepted, "csv_rows": csv_count,
                       "excluded_rows": 0, "rejected_rows": 0, "staged_rows": len(stage),
                       "matched_facts": matched, "inserted": inserted, "unchanged": unchanged,
                       "unexplained_differences": len(issues) - before}
            batches.append(outcome)
            run_batches.append(outcome)
        for field, batch_field in (("source_rows", "raw_rows"), ("staged_rows", "staged_rows"),
                                   ("inserted", "inserted"), ("unchanged", "unchanged"),
                                   ("excluded", "excluded_rows"), ("rejected", "rejected_rows")):
            check(recorded_run["totals"][field] == sum(b[batch_field] for b in run_batches),
                  f"Run {run_id}: execution total {field} differs.")
    main_id = checkpoint["load_runs"][-1]["run_id"]
    totals = {field: sum(b[field] for b in batches if b["run_id"] == main_id)
              for field in ("raw_rows", "accepted_rows", "csv_rows", "excluded_rows", "rejected_rows",
                            "staged_rows", "matched_facts", "inserted", "unchanged")}
    check(sum(len([s for s in snapshot["staging"] if s["run_id"] == r["run_id"]])
              for r in checkpoint["load_runs"]) == sum(b["staged_rows"] for b in batches),
          "Unexpected staging rows in the selected runs.")
    check(not [q for q in snapshot["quality"] if q["source_file_id"] is None],
          "Unexpected whole-run quality records require review.")
    return {"phase": "4.5", "status": "complete" if not issues else "failed",
            "verified_at_utc": datetime.now(timezone.utc).isoformat(), "database": snapshot["server"]["database_name"],
            "mysql_version": snapshot["server"]["version"], "scope_version": scope.scope_version,
            "scope_sha256": scope.sha256, "main_run_id": main_id,
            "reviewed_run_ids": [r["run_id"] for r in checkpoint["load_runs"]],
            "read_only_transaction": True, "main_run_totals": totals, "batches": batches,
            "fact_checks": {"expected_unique_keys": len(expected), "actual_pilot_keys": len(facts),
                            "missing_keys": len(missing), "unexpected_keys": len(unexpected),
                            "duplicate_keys": duplicates, "measure_mismatches": mismatches},
            "selected_run_audit_counts": {"runs": len(snapshot["runs"]), "sources": len(sources),
                "staging_rows": len(snapshot["staging"]), "quality_results": len(snapshot["quality"]),
                "rejected_rows": len(snapshot["rejected"]), "cross_run_references": cross_run},
            "global_table_counts_at_snapshot": snapshot["global_table_counts"],
            "unexplained_differences": len(issues), "issues": issues,
            "phase4_6_reload_comparison": "pending"}


def markdown_report(result):
    rows = [b for b in result["batches"] if b["run_id"] == result["main_run_id"]]
    table = "\n".join(f"| {b['period']} | {b['port_code']} | {b['raw_rows']} | {b['accepted_rows']} | {b['excluded_rows']} | {b['rejected_rows']} | {b['staged_rows']} | {b['inserted']} | {b['unchanged']} | {b['unexplained_differences']} |" for b in rows)
    totals = result["main_run_totals"]
    audit = result["selected_run_audit_counts"]
    facts = result["fact_checks"]
    initial = [b for b in result["batches"] if b["run_id"] != result["main_run_id"]]
    initial_rows = sum(b["staged_rows"] for b in initial)
    initial_inserts = sum(b["inserted"] for b in initial)
    date = datetime.fromisoformat(result["verified_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    issues = "\n".join(f"- {issue}" for issue in result["issues"]) or "None."
    return f"""# Phase 4.5 pilot reconciliation

Status: **{result['status'].upper()}**. Verified {date} (America/Los_Angeles).
The main baseline is load run **{result['main_run_id']}**, the nine-batch pilot.
The preceding first-batch run is reconciled separately to explain retained
source references and audit growth. [Machine-readable results](phase4_reconciliation_results.json)
record all checks. Source files, database rows and historical reports were not changed.

## Per-batch reconciliation

| Month | Port | Raw | Accepted | Excluded | Rejected | Staged | Inserted | Unchanged | Differences |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{table}
| **Total** | | **{totals['raw_rows']}** | **{totals['accepted_rows']}** | **{totals['excluded_rows']}** | **{totals['rejected_rows']}** | **{totals['staged_rows']}** | **{totals['inserted']}** | **{totals['unchanged']}** | **{sum(b['unexplained_differences'] for b in rows)}** |

Raw rows exclude the JSON header. All 27 file hashes were verified against the
reviewed extraction manifest. JSON rows and CSV rows were recounted, and every
accepted key/value was compared to SQL staging. Source paths, payload hashes,
requests, original retrieval timestamps, HTTP status and source-update tokens
were compared with the files. Rejection-table counts and quality details were checked
independently of the loader's recorded counters.

```text
Raw = accepted + excluded + rejected
{totals['raw_rows']} = {totals['accepted_rows']} + {totals['excluded_rows']} + {totals['rejected_rows']}
Accepted = CSV rows = staged rows = matched facts
{totals['accepted_rows']} = {totals['csv_rows']} = {totals['staged_rows']} = {totals['matched_facts']}
Accepted = inserted + unchanged
{totals['accepted_rows']} = {totals['inserted']} + {totals['unchanged']}
```

## Fact and audit checks

- Expected unique pilot facts: **{facts['expected_unique_keys']}**; observed: **{facts['actual_pilot_keys']}**.
- Missing keys: **{facts['missing_keys']}**; unexpected keys in pilot batches: **{facts['unexpected_keys']}**;
  duplicate keys: **{facts['duplicate_keys']}**; mismatched four-measure tuples: **{facts['measure_mismatches']}**.
- Facts were matched by month-port-country-HS2 business keys, including correct
  SQL NULL versus reported zero. Unchanged facts retain an earlier reviewed
  source reference; they were not incorrectly required to reference the new source.
- Selected audit counts: **{audit['runs']} runs, {audit['sources']} sources,
  {audit['staging_rows']} staging rows, {audit['quality_results']} quality results,
  {audit['rejected_rows']} rejection rows**. Cross-run source references: **{audit['cross_run_references']}**.
- Run statuses, per-source quality statuses and recorded insert/unchanged
  counters were checked against independently observed database/file results.
- The source measurement remains NULL when HTTP response bytes were unmeasured;
  raw saved-file byte counts are recorded separately and are not substituted.

The first {initial_rows} records were staged in the initial run and again in the main run:
**{initial_rows} + {totals['staged_rows']} = {audit['staging_rows']} staging rows**.
The main run kept {totals['unchanged']} facts unchanged and inserted {totals['inserted']} new facts.
The recorded insert arithmetic is **{initial_inserts} + {totals['inserted']} = {initial_inserts + totals['inserted']} facts**;
the independent observed pilot count is {facts['actual_pilot_keys']}. Source records
describe batch executions, including the repeated first batch; they do not
imply that every execution has distinct month-port inputs.

## Rejections and failures

The reviewed input files contain no excluded or rejected rows. Observed database
rejection rows: **{audit['rejected_rows']}**. A complete result requires successful
run audits and no unexplained rejections; any failed checks are listed below.
For a complete result there are no rejection reasons or failed project batches
to explain. Raw rejected payloads and free-text errors are not copied into this
public report. The historical all-country January 2025 sample is outside this audit.
Invalid inputs are refused as whole batches by the loader; an unexpected SQL
failure rolls back the batch, rather than generating committed rejection rows.
Those failure paths were tested in isolated MySQL during Phase 4.4.

## Differences and reproduction

Unexplained differences: **{result['unexplained_differences']}**.

{issues}

With the agreed environment active, run:

```bash
python -m pipeline.reconcile_pilot
```

The command verifies saved evidence, opens a repeatable-read consistent snapshot
with MySQL read-only enforcement, performs SELECT queries, rolls back the read
transaction and writes only these local reports. It makes no API calls, reloads,
database inserts or schema changes. The fixed checkpoint is the first-batch
and nine-batch load evidence from Phase 4.4; unrelated later audit runs are not
silently folded into these counts. Global table counts are recorded separately.

Phase 4.6's full-pilot before/after database reload comparison remains pending.
"""


def run(root=ROOT):
    scope, items, digest = prepare_pilot(root)
    checkpoint, checkpoint_digest = load_checkpoint(root, scope, digest)
    from dotenv import load_dotenv
    load_dotenv(Path(root) / ".env", override=False)
    with connect_project_database() as connection:
        snapshot = read_snapshot(connection, [r["run_id"] for r in checkpoint["load_runs"]], items)
    result = analyze(scope, items, checkpoint, snapshot, root)
    result["extraction_manifest_sha256"] = digest
    result["load_checkpoint_sha256"] = checkpoint_digest
    atomic_write(Path(root) / "reports/phase4_reconciliation_results.json", json_bytes(result))
    atomic_write(Path(root) / "reports/phase4_reconciliation.md", markdown_report(result).encode())
    print(f"Reconciliation {result['status']}: {result['main_run_totals']}; unexplained differences: {result['unexplained_differences']}.")
    require(result["status"] == "complete", "Reconciliation failed; review the saved difference report.")
    return result


if __name__ == "__main__":
    try:
        run()
    except (ValueError, OSError, KeyError, TypeError, mysql.connector.Error):
        raise SystemExit("FAIL: Check reviewed inputs, database access and reconciliation evidence. Private details omitted.") from None
