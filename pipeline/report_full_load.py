"""Phase 7.5: read-only final MySQL row, lineage, and storage report."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

import mysql.connector

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.load_pilot import check_schema, require
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT

RESULTS = Path("reports/phase7_5_full_load_results.json")
REPORT = Path("reports/phase7_5_full_load_report.md")
PRIOR = Path("reports/phase7_4_reconciliation_results.json")
TABLES = (
    "ports", "countries", "commodities", "time_periods", "pipeline_runs",
    "source_files", "trade_flows", "port_commodity_monthly", "flow_forecasts",
    "flow_anomalies", "data_quality_results", "rejected_records", "stage_trade_flows",
)


def inspect_database(connection, prior):
    """Use exact COUNTs; treat information_schema sizes as InnoDB estimates."""
    check_schema(connection)
    connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE(), VERSION(), UTC_TIMESTAMP(6)")
            schema, mysql_version, measured_at = cursor.fetchone()
            cursor.execute("""SELECT table_name,engine,COALESCE(data_length,0),
                COALESCE(index_length,0),COALESCE(data_free,0),COALESCE(table_rows,0)
                FROM information_schema.tables WHERE table_schema=DATABASE()""")
            metadata = {row[0]: row for row in cursor.fetchall()}
            require(set(metadata) == set(TABLES), "Project table inventory changed since the approved load.")
            tables = []
            for name in TABLES:
                _, engine, data_bytes, index_bytes, free_bytes, estimated_rows = metadata[name]
                require(engine == "InnoDB", f"Unexpected engine for {name}.")
                cursor.execute(f"SELECT COUNT(*) FROM `{name}`")  # name is from the fixed TABLES tuple
                actual_rows = int(cursor.fetchone()[0])
                tables.append({"table": name, "exact_rows": actual_rows,
                               "data_bytes_estimate": int(data_bytes),
                               "secondary_index_bytes_estimate": int(index_bytes),
                               "free_bytes_estimate": int(free_bytes),
                               "information_schema_row_estimate": int(estimated_rows)})
            counts = {row["table"]: row["exact_rows"] for row in tables}
            for name in ("pipeline_runs", "source_files", "stage_trade_flows", "trade_flows",
                         "data_quality_results", "rejected_records"):
                require(counts[name] == prior["table_counters"][name][0],
                        f"{name} row count changed since Phase 7.4; rerun reconciliation first.")
            cursor.execute("""SELECT run_id,status FROM pipeline_runs
                WHERE pipeline_name='phase7_full_load' ORDER BY run_id""")
            runs = [{"run_id": int(rid), "status": status} for rid, status in cursor.fetchall()]
            require([r["run_id"] for r in runs] == prior["run_ids"] and
                    [r["run_id"] for r in runs if r["status"] == "success"] == prior["successful_run_ids"] and
                    [r["run_id"] for r in runs if r["status"] == "failed"] == [prior["failed_rollback_run_id"]],
                    "Phase 7 run statuses changed since reconciliation.")
            cursor.execute("""SELECT COUNT(*) FROM source_files s JOIN pipeline_runs r USING(run_id)
                WHERE r.pipeline_name='phase7_full_load'""")
            phase7_sources = int(cursor.fetchone()[0])
            cursor.execute("""SELECT COUNT(*) FROM stage_trade_flows st JOIN pipeline_runs r USING(run_id)
                WHERE r.pipeline_name='phase7_full_load'""")
            phase7_staged = int(cursor.fetchone()[0])
            cursor.execute("""SELECT COUNT(*) FROM data_quality_results q JOIN pipeline_runs r USING(run_id)
                WHERE r.pipeline_name='phase7_full_load'""")
            phase7_quality = int(cursor.fetchone()[0])
            cursor.execute("""SELECT COUNT(*) FROM trade_flows f JOIN source_files s USING(source_file_id)
                JOIN pipeline_runs r ON r.run_id=s.run_id WHERE r.pipeline_name='phase7_full_load'""")
            phase7_facts = int(cursor.fetchone()[0])
            expected = prior["counts"]
            require((phase7_sources, phase7_staged, phase7_quality, phase7_facts,
                     counts["trade_flows"] - phase7_facts) ==
                    (expected["phase7_sources"], expected["staged"], expected["quality_results"],
                     expected["inserted"], expected["unchanged"]),
                    "Phase 7 source, stage, quality, or fact lineage changed.")
            cursor.execute("""SELECT table_name,index_name,seq_in_index,column_name,non_unique,index_type
                FROM information_schema.statistics WHERE table_schema=DATABASE()
                ORDER BY table_name,index_name,seq_in_index""")
            grouped = defaultdict(list)
            for table, name, position, column, non_unique, kind in cursor.fetchall():
                require(table in TABLES and column is not None, "Unexpected index metadata.")
                grouped[(table, name, int(non_unique), kind)].append((int(position), column))
            indexes = [{"table": table, "index": name, "unique": not bool(non_unique),
                        "type": kind, "columns": [column for _, column in sorted(columns)]}
                       for (table, name, non_unique, kind), columns in sorted(grouped.items())]
            total_data = sum(row["data_bytes_estimate"] for row in tables)
            total_index = sum(row["secondary_index_bytes_estimate"] for row in tables)
            return {
                "phase": "7.5", "status": "complete", "schema": schema,
                "mysql_version": mysql_version,
                "measured_at_utc": measured_at.replace(tzinfo=timezone.utc).isoformat(),
                "phase7_runs": runs, "phase7_sources": phase7_sources,
                "phase7_staged": phase7_staged, "phase7_quality_results": phase7_quality,
                "phase7_origin_facts": phase7_facts,
                "prior_phase7_4_fact_fingerprint_sha256": prior["fact_fingerprint_sha256"],
                "counts": expected, "tables": tables, "indexes": indexes,
                "totals": {"exact_rows_across_tables": sum(counts.values()),
                           "data_bytes_estimate": total_data,
                           "secondary_index_bytes_estimate": total_index,
                           "allocated_data_and_secondary_index_bytes_estimate": total_data + total_index},
            }
    finally:
        connection.rollback()


def report_markdown(result):
    c, total = result["counts"], result["totals"]
    mib = lambda value: f"{value / 1048576:,.2f}"
    rows = "\n".join(
        f"| `{t['table']}` | {t['exact_rows']:,} | {mib(t['data_bytes_estimate'])} | "
        f"{mib(t['secondary_index_bytes_estimate'])} |"
        for t in result["tables"])
    fact_indexes = [i for i in result["indexes"] if i["table"] in ("trade_flows", "stage_trade_flows")]
    indexes = "\n".join(f"| `{i['table']}` | `{i['index']}` | "
                        f"{'unique' if i['unique'] else 'nonunique'} {i['type']} | "
                        f"{', '.join(f'`{col}`' for col in i['columns'])} |" for i in fact_indexes)
    return f"""# Phase 7.5 final MySQL load report

**PASS:** the approved full load remains reconciled. This read-only report was
measured at {result['measured_at_utc']} against MySQL {result['mysql_version']}.
The exact Phase 7 row counts and run statuses match the Phase 7.4 reconciliation.

## Load and lineage

| Outcome | Count |
| --- | ---: |
| Approved source batches / Phase 7 source rows | {c['approved_batches']:,} / {result['phase7_sources']:,} |
| Raw / accepted / staged rows | {c['raw_rows']:,} / {c['accepted']:,} / {result['phase7_staged']:,} |
| Excluded / rejected rows | {c['excluded']:,} / {c['rejected']:,} |
| New facts / unchanged pilot facts | {c['inserted']:,} / {c['unchanged']:,} |
| Final unique facts | {c['facts']:,} |
| Phase 7 quality results | {result['phase7_quality_results']:,} |

The {c['inserted']:,} new facts link to Phase 7 source files; the {c['unchanged']:,}
unchanged facts retain their Phase 4 pilot source references. The Phase 7.4
[exact reconciliation](phase7_4_reconciliation_verification.md) checked every approved key, measure,
source path and quality rule, including the unchanged rerun fingerprint
`{result['prior_phase7_4_fact_fingerprint_sha256']}`.

Phase 7 had {len([r for r in result['phase7_runs'] if r['status'] == 'success'])} successful runs and
one deliberate failed rollback test (run {next(r['run_id'] for r in result['phase7_runs'] if r['status'] == 'failed')}).
That test left no source, staging or quality rows. There are no unresolved
Phase 6 rejections. The load used saved approved files and made no Census API
requests. The isolated conflict test rejected an unapproved historical change.

## MySQL storage at this snapshot

Exact row counts below use `COUNT(*)`. Storage comes from
`information_schema.tables`: `DATA_LENGTH` includes the InnoDB clustered index,
and `INDEX_LENGTH` represents secondary indexes. These are allocated-space
estimates, not exact file sizes or per-index byte counts. `TABLE_ROWS` is also
an estimate and is recorded only in the structured results.

| Table | Exact rows | Data MiB | Secondary indexes MiB |
| --- | ---: | ---: | ---: |
{rows}
| **Total** | **{total['exact_rows_across_tables']:,}** | **{mib(total['data_bytes_estimate'])}** | **{mib(total['secondary_index_bytes_estimate'])}** |

Estimated allocated data plus secondary index space: **{mib(total['allocated_data_and_secondary_index_bytes_estimate'])} MiB**.
This includes the operational staging table and historical pilot/audit rows.
It excludes MySQL logs, temporary space, and filesystem overhead.

### Fact and staging indexes

| Table | Index | Type | Columns in order |
| --- | --- | --- | --- |
{indexes}

The structured [results](phase7_5_full_load_results.json) list every table and
index. Phase 11 can compare these baseline indexes with actual query plans and
measured performance. No index was added or changed here.
"""


def run(*, root=ROOT, connection=None):
    root = Path(root)
    prior = json.loads((root / PRIOR).read_bytes())
    require(prior.get("status") == "complete" and prior.get("repeat_check", {}).get("pass"),
            "Complete Phase 7.4 before reporting Phase 7.5.")
    owned = connection is None
    if owned:
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        connection = connect_project_database()
    try:
        result = inspect_database(connection, prior)
    finally:
        if owned:
            connection.close()
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 7.5 PASS: {result['counts']['facts']:,} facts; "
          f"{result['totals']['allocated_data_and_secondary_index_bytes_estimate'] / 1048576:,.2f} MiB "
          "estimated data and secondary index space.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        run()
    except (ValueError, OSError, KeyError, TypeError, mysql.connector.Error):
        raise SystemExit("STOP: Phase 7.5 report failed; inspect the prior reconciliation "
                         "and local MySQL database. No database writes were requested.") from None


if __name__ == "__main__":
    main()
