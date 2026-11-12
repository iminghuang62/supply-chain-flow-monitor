"""Phase 4.6: preview offline; --execute snapshots and reloads nine saved batches.

Uses the existing loader. No Census calls, DDL, deletes or fact replacements.
"""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import mysql.connector

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.load_pilot import execute_load, prepare_pilot, require
from pipeline.mysql_connection import connect_project_database
from pipeline.reconcile_pilot import analyze, load_checkpoint, read_snapshot
from pipeline.scope import ROOT

PRIMARY_KEYS = {"facts": "flow_id", "runs": "run_id", "sources": "source_file_id",
                "staging": "stage_id", "quality": "quality_result_id", "rejected": "rejected_record_id"}


def normalize(value):
    """Stable lossless JSON representation: preserve NULL, exact decimals and microseconds."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds")
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: normalize(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [normalize(item) for item in value]
    return value


def canonical_rows(rows, key):
    return normalize(sorted(rows, key=lambda row: row[key]))


def fingerprint(value):
    return hashlib.sha256(json.dumps(normalize(value), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def compare_snapshots(before, after, load, post_reconciliation, expected_rows):
    before_facts = canonical_rows(before["facts"], "flow_id")
    after_facts = canonical_rows(after["facts"], "flow_id")
    run_id = load["run_id"]
    new_sources = {r["source_file_id"] for r in after["sources"] if r["run_id"] == run_id}
    old_audits_equal = True
    for table, key in PRIMARY_KEYS.items():
        if table == "facts":
            continue
        new_rows = [row for row in after[table] if (
            row["source_file_id"] not in new_sources if table == "rejected" else row["run_id"] != run_id)]
        old_audits_equal &= canonical_rows(before[table], key) == canonical_rows(new_rows, key)
    expected_increase = {"pipeline_runs": 1, "source_files": 9, "stage_trade_flows": expected_rows,
                         "trade_flows": 0, "data_quality_results": 18, "rejected_records": 0}
    deltas = {table: after["global_table_counts"][table] - before["global_table_counts"][table]
              for table in expected_increase}
    checks = {
        "all_fact_columns_unchanged": before_facts == after_facts,
        "fact_count_unchanged": len(before_facts) == len(after_facts) == expected_rows,
        "dimension_rows_and_ids_unchanged": normalize(before["dimensions"]) == normalize(after["dimensions"]),
        "prior_audit_rows_unchanged": bool(old_audits_equal),
        "successful_nine_batch_reload": load["status"] == "success" and len(load["batches"]) == 9,
        "zero_inserted_all_unchanged": load["totals"]["inserted"] == 0 and load["totals"]["unchanged"] == expected_rows,
        "new_run_audit_growth_explained": deltas == expected_increase,
        "new_run_and_existing_baseline_reconcile": post_reconciliation["status"] == "complete",
    }
    return {"status": "complete" if all(checks.values()) else "failed", "checks": checks,
            "fact_fingerprint_before": fingerprint(before_facts), "fact_fingerprint_after": fingerprint(after_facts),
            "fact_rows_before": len(before_facts), "fact_rows_after": len(after_facts),
            "audit_counts_before": before["global_table_counts"], "audit_counts_after": after["global_table_counts"],
            "observed_audit_increase": deltas, "expected_audit_increase": expected_increase}


def capture(connection, ids, items):
    snapshot = read_snapshot(connection, ids, items, include_dimensions=True)
    # SQL row order is unspecified; sort every dimension table by its stable ID.
    id_columns = {"ports": "port_id", "countries": "country_id", "commodities": "commodity_id", "time_periods": "period_id"}
    snapshot["dimensions"] = {table: sorted(rows, key=lambda r: r[id_columns[table]])
                              for table, rows in snapshot["dimensions"].items()}
    return snapshot


def execute_verification(connection, scope, items, digest, checkpoint, root=ROOT):
    ids = [run["run_id"] for run in checkpoint["load_runs"]]
    before = capture(connection, ids, items)
    baseline = analyze(scope, items, checkpoint, before, root)
    require(baseline["status"] == "complete", "Baseline reconciliation failed; no reload was attempted.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    directory = Path(root) / "reports/generated/phase4/rerun" / stamp
    before_path = directory / "before.json"
    atomic_write(before_path, json_bytes(normalize(before)))
    load = execute_load(connection, scope, items, digest)
    load_path = directory / "load.json"
    atomic_write(load_path, json_bytes(load))
    require(load["status"] == "success", "Reload failed; review its saved sanitized execution report.")
    after = capture(connection, [*ids, load["run_id"]], items)
    after_path = directory / "after.json"
    atomic_write(after_path, json_bytes(normalize(after)))
    combined = {"load_runs": [*checkpoint["load_runs"], load]}
    post = analyze(scope, items, combined, after, root)
    comparison = compare_snapshots(before, after, load, post, sum(len(i["records"]) for i in items))
    return {"phase": "4.6", "verified_at_utc": datetime.now(timezone.utc).isoformat(),
            "database": before["server"]["database_name"], "mysql_version": before["server"]["version"],
            "scope_version": scope.scope_version, "scope_sha256": scope.sha256, "manifest_sha256": digest,
            **comparison, "reload_run": load,
            "baseline_reconciliation_differences": baseline["unexplained_differences"],
            "post_reload_reconciliation_differences": post["unexplained_differences"],
            "post_reload_fact_checks": post["fact_checks"],
            "post_reload_audit_counts": post["selected_run_audit_counts"],
            "files": {label: {"path": path.relative_to(root).as_posix(),
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "file_bytes": path.stat().st_size}
                      for label, path in [("before_snapshot", before_path), ("after_snapshot", after_path), ("reload_execution", load_path)]},
            "phase4_7_pilot_report": "pending"}


def report_markdown(result):
    date = datetime.fromisoformat(result["verified_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    counts = "\n".join(f"| `{t}` | {n} | {result['audit_counts_after'][t]} | {result['observed_audit_increase'][t]} |"
                       for t, n in result["audit_counts_before"].items())
    checks = "\n".join(f"- `{name}`: **{'PASS' if ok else 'FAIL'}**." for name, ok in result["checks"].items())
    load = result["reload_run"]
    return f"""# Phase 4.6 full pilot reload verification

Status: **{result['status'].upper()}**. Verified {date} (America/Los_Angeles).
The existing loader reprocessed all nine reviewed batches in MySQL run
**{load['run_id']}**, using only saved input files. It reported **{load['totals']['inserted']} inserted**
and **{load['totals']['unchanged']} unchanged facts**. No Census requests,
schema changes, deletes or fact replacements were performed.

[Machine-readable results](phase4_rerun_results.json) include the new execution
report, exact snapshot file hashes and all comparison outcomes. The full
before/after snapshots are ignored local artifacts, not committed datasets.

## Exact fact and dimension comparison

There were **{result['fact_rows_before']} facts before** and **{result['fact_rows_after']} after**.
Every fact column was compared after stable sorting, including business keys,
all four exact measures, dimension IDs, flow_id, source_file_id and loaded_at
with microsecond precision. NULL remains distinct from reported zero. Dimension
IDs and labels were compared as complete sorted rows. Existing audit rows were
also checked for changes.

Fact SHA-256 before: `{result['fact_fingerprint_before']}`.

Fact SHA-256 after: `{result['fact_fingerprint_after']}`.

{checks}

## Audit growth

| Table | Before | After | Increase |
| --- | ---: | ---: | ---: |
{counts}

The reload creates one successful run, nine source records, one staging row per
input record and two quality results per source. Existing facts retain their
original source references and load timestamps. Audit/staging growth records
the new execution and does not duplicate trade facts.

Both the old baseline and new execution were reconciled against the saved
files and database. Unexplained differences before: **{result['baseline_reconciliation_differences']}**;
after: **{result['post_reload_reconciliation_differences']}**. The post-reload
audit includes the new run's sources, staging, quality results and rejection
counts, rather than only rechecking the earlier Phase 4.4 checkpoint.

## Method and reproduction

`pipeline/verify_pilot_reload.py` verifies all 27 input hashes and the original
load reports before connecting. It takes a MySQL-enforced read-only consistent
snapshot before and after the reload, and uses the existing transactional
loader between snapshots. The snapshots' DATETIME strings describe stored UTC
values; exact DECIMAL values are serialized as strings without float conversion.
Historical Phase 4.3, 4.4 and 4.5 evidence was preserved.

Preview offline:

```bash
python -m pipeline.verify_pilot_reload
```

An explicit repeat performs another actual reload and creates another audit run:

```bash
python -m pipeline.verify_pilot_reload --execute
```

Each execution saves unique snapshots under `reports/generated/phase4/rerun/`
and regenerates the small public report/results files. A comparison failure
leaves a failed result and nonzero exit status. A failed loader execution saves
its sanitized report; previously committed batches are preserved according to
the existing loader's transaction rules. Stop other project writers while
running this comparison so their work is not mixed with the observed changes.

Phase 4.7's consolidated pilot report and full-run estimates remain pending.
"""


def run(*, execute=False, root=ROOT):
    scope, items, digest = prepare_pilot(root)
    checkpoint, checkpoint_digest = load_checkpoint(root, scope, digest)
    if not execute:
        print(f"Verified nine batches ({sum(len(i['records']) for i in items)} records); preview only, no database or API access.")
        return None
    from dotenv import load_dotenv
    load_dotenv(Path(root) / ".env", override=False)
    with connect_project_database() as connection:
        result = execute_verification(connection, scope, items, digest, checkpoint, root)
    result["load_checkpoint_sha256"] = checkpoint_digest
    atomic_write(Path(root) / "reports/phase4_rerun_results.json", json_bytes(result))
    atomic_write(Path(root) / "reports/phase4_rerun_verification.md", report_markdown(result).encode())
    print(f"Reload comparison {result['status']}: run {result['reload_run']['run_id']}; {result['fact_rows_after']} facts; checks: {result['checks']}")
    require(result["status"] == "complete", "Reload comparison failed; review the saved results.")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    try:
        run(**vars(args))
    except (ValueError, OSError, KeyError, TypeError, mysql.connector.Error):
        raise SystemExit("FAIL: Check inputs, schema/database access and saved reload evidence. Private details omitted.") from None
