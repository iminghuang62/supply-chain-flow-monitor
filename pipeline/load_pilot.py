"""Verify the fixed Phase 4 pilot offline; load MySQL only with --execute.

No Census requests or DDL. A failed batch rolls back; earlier commits survive.
"""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import mysql.connector

from pipeline.extract_mvp import (
    API_URL, Batch, MEASURES, OUTPUT_FIELDS, atomic_write, cache_paths,
    json_bytes, parse_payload, request_params,
)
from pipeline.mysql_connection import connect_project_database, mysql_utc
from pipeline.scope import ROOT, load_frozen_scope

PILOT_MONTHS = ("2019-01", "2020-04", "2025-12")
PILOT_PORTS = ("2704", "1012", "2304")
VALUE_FIELDS = tuple(MEASURES.values())
KEY_FIELDS = ("period", "port_code", "country_code", "hs2_code")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prepare_pilot(root=ROOT):
    """Authenticate all 27 saved files before any database access or writes."""
    root = Path(root)
    scope = load_frozen_scope()
    manifest_path = root / "reports/phase4_extraction_results.json"
    manifest = json.loads(manifest_path.read_text())
    require(manifest.get("status") == "complete" and manifest.get("batch_count") == 9,
            "Pilot extraction must be complete before loading.")
    require(manifest.get("scope_sha256") == scope.sha256 and manifest.get("scope_version") == scope.scope_version,
            "Pilot manifest has the wrong scope.")
    require(manifest.get("selected_hs2_codes") == list(scope.hs2_codes)
            and manifest.get("selected_country_codes") == list(scope.country_codes), "Pilot lists changed.")
    expected = [(m, p) for m in PILOT_MONTHS for p in PILOT_PORTS]
    entries = manifest.get("batches", [])
    require([(e.get("period"), e.get("port_code")) for e in entries] == expected, "Expected the exact nine pilot batches.")
    prepared, seen = [], set()
    for entry in entries:
        batch = Batch(entry["period"], entry["port_code"], scope.hs2_codes)
        paths = cache_paths(root, scope, batch)
        for label, path in zip(("raw_json", "metadata_json", "processed_csv"), paths):
            item = entry["files"][label]
            require(item["path"] == path.relative_to(root).as_posix(), "Unexpected pilot file path.")
            require(path.resolve().is_relative_to(root.resolve()), "Pilot file is outside the project.")
            content = path.read_bytes()
            require(hashlib.sha256(content).hexdigest() == item["sha256"]
                    and len(content) == item["file_bytes"], "Pilot file differs from the reviewed manifest.")
        raw, meta, processed = paths
        metadata = json.loads(meta.read_text())
        params = request_params(scope, batch)
        require(metadata["request"] == entry["request"] == params and metadata["endpoint"] == API_URL,
                "Pilot request metadata differs.")
        require(metadata["scope_sha256"] == scope.sha256 and metadata["scope_version"] == scope.scope_version,
                "Pilot metadata has the wrong scope.")
        require(metadata["payload_sha256"] == entry["files"]["raw_json"]["sha256"], "Payload hash differs.")
        require(metadata["http_status"] == entry["http_status"], "HTTP status differs.")
        records = parse_payload(json.loads(raw.read_bytes()), scope, batch, status=metadata["http_status"])
        require(len(records) == metadata["row_count"] == entry["raw_rows"] == entry["clean_rows"], "Pilot counts differ.")
        with processed.open(newline="") as handle:
            reader = csv.DictReader(handle)
            require(reader.fieldnames == list(OUTPUT_FIELDS), "Processed header differs.")
            csv_rows = list(reader)
        require(csv_rows == [{k: "" if v is None else str(v) for k, v in row.items()} for row in records],
                "CSV and raw records differ.")
        for row in records:
            key = tuple(row[k] for k in KEY_FIELDS)
            require(key not in seen, "Duplicate pilot business key.")
            seen.add(key)
            for field in VALUE_FIELDS:
                value = row[field]
                require(value is None or (type(value) is int and 0 <= value < 10**20), "Measure exceeds SQL precision.")
            require(bool(row["port_name"]) and len(row["port_name"]) <= 255
                    and bool(row["country_name"]) and len(row["country_name"]) <= 255
                    and bool(row["hs2_description"]), "Missing or oversized dimension label.")
            require(row["source_last_update"] is None or len(row["source_last_update"]) <= 64,
                    "Source update token exceeds SQL length.")
        retrieved = mysql_utc(datetime.fromisoformat(metadata["retrieved_at_utc"]))
        prepared.append(dict(batch=batch, metadata=metadata, records=records, retrieved_at=retrieved,
                             raw_path=raw.relative_to(root).as_posix(), raw_file_bytes=raw.stat().st_size))
    require(len(seen) == manifest["total_clean_rows"], "Pilot total differs.")
    return scope, prepared, hashlib.sha256(manifest_path.read_bytes()).hexdigest()


def check_schema(connection):
    """Refuse an unprepared/original schema; never create or alter tables."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT @@session.time_zone, @@autocommit, @@foreign_key_checks, @@sql_mode")
        zone, autocommit, foreign_keys, mode = cursor.fetchone()
        require(zone == "+00:00" and not autocommit and foreign_keys == 1
                and ("STRICT_TRANS_TABLES" in mode or "STRICT_ALL_TABLES" in mode),
                "UTC, transactions, foreign keys and strict SQL mode are required.")
        tables = {"ports", "countries", "commodities", "time_periods", "pipeline_runs", "source_files",
                  "trade_flows", "port_commodity_monthly", "flow_forecasts", "flow_anomalies",
                  "data_quality_results", "rejected_records", "stage_trade_flows"}
        cursor.execute("SELECT table_name, engine FROM information_schema.tables WHERE table_schema=DATABASE()")
        engines = dict(cursor.fetchall())
        require(all(engines.get(t) == "InnoDB" for t in tables), "Install corrected Phase 3 tables and Phase 4 staging first.")
        cursor.execute("""SELECT is_nullable FROM information_schema.columns
                          WHERE table_schema=DATABASE() AND table_name='source_files' AND column_name='response_size_bytes'""")
        require(cursor.fetchone() == ("YES",), "Apply migration 002 or the corrected fresh schema for unknown HTTP bytes.")
        cursor.execute("SELECT constraint_name FROM information_schema.table_constraints WHERE table_schema=DATABASE()")
        constraints = {r[0] for r in cursor.fetchall()}
        require({"uq_trade_business_key", "uq_source_id_run", "fk_quality_source_run", "fk_stage_source_run",
                 "chk_monthly_vessel_observation", "chk_monthly_air_observation",
                 "chk_monthly_container_observation", "chk_anomaly_residual_direction"} <= constraints,
                "Required Phase 3 integrity fixes or staging constraints are absent.")
        for table, column in (("pipeline_runs", "started_at"), ("trade_flows", "loaded_at"),
                              ("port_commodity_monthly", "refreshed_at"), ("flow_forecasts", "scored_at"),
                              ("flow_anomalies", "scored_at"), ("data_quality_results", "checked_at"),
                              ("rejected_records", "rejected_at")):
            cursor.execute("""SELECT column_default FROM information_schema.columns
                              WHERE table_schema=DATABASE() AND table_name=%s AND column_name=%s""", (table, column))
            default = cursor.fetchone()[0]
            require(default and "utc_timestamp" in default.lower(), "Install the Phase 3 UTC defaults first.")
    connection.rollback()  # End the read-only schema inspection transaction.


def dimension_id(cursor, table, id_column, code_column, label_column, code, label):
    # Identifiers come only from the hard-coded call sites below; values are parameters.
    cursor.execute(f"SELECT {id_column} FROM {table} WHERE {code_column}=%s", (code,))
    found = cursor.fetchone()
    if found:
        return found[0]
    cursor.execute(f"INSERT INTO {table} ({code_column},{label_column}) VALUES (%s,%s)", (code, label))
    return cursor.lastrowid


def load_batch(connection, run_id, item, *, failure_hook=None):
    """One DML-only InnoDB transaction: lineage + staging + dimensions + facts."""
    batch, metadata, records = item["batch"], item["metadata"], item["records"]
    try:
        connection.start_transaction()
        with connection.cursor() as cursor:
            updates = sorted({r["source_last_update"] for r in records if r["source_last_update"] is not None})
            source_update = updates[0] if len(updates) == 1 else None
            cursor.execute("""INSERT INTO source_files
                (run_id,file_path,endpoint,request_parameters,retrieved_at,source_last_update,
                 payload_sha256,response_size_bytes,http_status,raw_row_count)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (run_id, item["raw_path"], metadata["endpoint"], json.dumps(metadata["request"]),
                 item["retrieved_at"], source_update, metadata["payload_sha256"],
                 None, metadata["http_status"], len(records)))
            source_id = cursor.lastrowid
            stage_sql = """INSERT INTO stage_trade_flows
                (run_id,source_file_id,source_row_number,period,port_code,country_code,hs2_code,
                 general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                 containerized_vessel_shipping_weight_kg,quality_flags)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"""
            if records:
                cursor.executemany(stage_sql, [(run_id, source_id, number,
                    *(row[k] for k in KEY_FIELDS), *(row[k] for k in VALUE_FIELDS), row["quality_flags"] or None)
                    for number, row in enumerate(records, 1)])
            cursor.execute("SELECT COUNT(*) FROM stage_trade_flows WHERE source_file_id=%s", (source_id,))
            staged = cursor.fetchone()[0]
            require(staged == len(records), "Staging row count differs.")
            # Read fact measures/keys from SQL staging, not directly from the CSV.
            cursor.execute("""SELECT source_row_number,period,port_code,country_code,hs2_code,
                general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                containerized_vessel_shipping_weight_kg FROM stage_trade_flows
                WHERE source_file_id=%s ORDER BY source_row_number""", (source_id,))
            staged_rows = cursor.fetchall()
            port_ids, country_ids, commodity_ids, period_ids = {}, {}, {}, {}
            inserted = unchanged = 0
            for number, period, port, country, hs2, *values in staged_rows:
                original = records[number - 1]
                if port not in port_ids:
                    port_ids[port] = dimension_id(cursor, "ports", "port_id", "port_code", "port_name", port, original["port_name"])
                if country not in country_ids:
                    country_ids[country] = dimension_id(cursor, "countries", "country_id", "country_code", "country_name", country, original["country_name"])
                if hs2 not in commodity_ids:
                    commodity_ids[hs2] = dimension_id(cursor, "commodities", "commodity_id", "hs2_code", "hs2_description", hs2, original["hs2_description"])
                if period not in period_ids:
                    year, month = map(int, period.split("-"))
                    cursor.execute("SELECT period_id FROM time_periods WHERE report_year=%s AND report_month=%s", (year, month))
                    found = cursor.fetchone()
                    if found:
                        period_ids[period] = found[0]
                    else:
                        cursor.execute("INSERT INTO time_periods (report_year,report_month) VALUES (%s,%s)", (year, month))
                        period_ids[period] = cursor.lastrowid
                ids = (port_ids[port], country_ids[country], commodity_ids[hs2], period_ids[period])
                cursor.execute("""SELECT general_import_value_usd,vessel_shipping_weight_kg,
                    air_shipping_weight_kg,containerized_vessel_shipping_weight_kg FROM trade_flows
                    WHERE port_id=%s AND country_id=%s AND commodity_id=%s AND period_id=%s FOR UPDATE""", ids)
                existing = cursor.fetchone()
                if existing is not None:
                    require(tuple(existing) == tuple(values), "Existing fact conflicts with the reviewed pilot; batch rolled back.")
                    unchanged += 1
                else:
                    cursor.execute("""INSERT INTO trade_flows
                        (port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd,
                         vessel_shipping_weight_kg,air_shipping_weight_kg,containerized_vessel_shipping_weight_kg)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (*ids, source_id, *values))
                    inserted += 1
            for rule, status, affected in (("pilot_source_staging_facts", "pass", 0),
                                          ("pilot_quality_flags", "warning" if any(r["quality_flags"] for r in records) else "pass",
                                           sum(bool(r["quality_flags"]) for r in records))):
                cursor.execute("""INSERT INTO data_quality_results
                    (run_id,source_file_id,rule_name,status,affected_rows,details) VALUES (%s,%s,%s,%s,%s,%s)""",
                    (run_id, source_id, rule, status, affected, json.dumps({"rows": len(records),
                     "staged": staged, "inserted": inserted, "unchanged": unchanged,
                     "raw_json_file_bytes": item["raw_file_bytes"], "http_response_bytes": None,
                     "quality_flags": sorted({flag for r in records for flag in r["quality_flags"].split(";") if flag}),
                     "source_last_update_tokens": updates})))
            if failure_hook:
                failure_hook()  # Test-only injection after all writes, before commit.
        connection.commit()
        return {"period": batch.period, "port_code": batch.port_code, "source_file_id": source_id,
                "source_rows": len(records), "staged_rows": staged, "inserted": inserted,
                "unchanged": unchanged, "excluded": 0, "rejected": 0, "status": "committed"}
    except Exception:
        connection.rollback()
        raise


def execute_load(connection, scope, items, manifest_sha256, *, failure_hook=None):
    check_schema(connection)
    report = {"status": "running", "scope_version": scope.scope_version, "scope_sha256": scope.sha256,
              "manifest_sha256": manifest_sha256, "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "batches": [], "http_response_bytes": None}
    with connection.cursor() as cursor:
        cursor.execute("SELECT VERSION()")
        report["mysql_version"] = cursor.fetchone()[0]
        cursor.execute("""INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256)
                          VALUES ('phase4_pilot_load',%s,%s)""", (scope.scope_version, scope.sha256))
        run_id = cursor.lastrowid
    connection.commit()  # Run audit survives a later rolled-back batch.
    report["run_id"] = run_id
    try:
        for item in items:
            report["batches"].append(load_batch(connection, run_id, item, failure_hook=failure_hook))
        report["status"] = "success"
    except Exception:
        report["status"] = "failed"
        report["failed_batch"] = {"period": item["batch"].period, "port_code": item["batch"].port_code}
        report["error"] = "Batch failed and was rolled back; earlier committed batches remain. Private details omitted."
    finally:
        report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE pipeline_runs SET status=%s,finished_at=%s,error_message=%s WHERE run_id=%s",
                           (report["status"], mysql_utc(datetime.now(timezone.utc)), report.get("error"), run_id))
        connection.commit()
    report["totals"] = {key: sum(b[key] for b in report["batches"])
                        for key in ("source_rows", "staged_rows", "inserted", "unchanged", "excluded", "rejected")}
    return report


def run(*, execute=False, limit=None, root=ROOT):
    scope, items, digest = prepare_pilot(root)
    require(limit is None or (type(limit) is int and 1 <= limit <= 9), "Limit must be between 1 and 9.")
    selected = items if limit is None else items[:limit]
    if not execute:
        print(f"Verified all nine pilot inputs ({sum(len(i['records']) for i in items)} records).")
        print(f"Selected {len(selected)} batches; preview only, no database or API access.")
        return None
    from dotenv import load_dotenv
    load_dotenv(Path(root) / ".env", override=False)
    with connect_project_database() as connection:
        report = execute_load(connection, scope, selected, digest)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = Path(root) / "reports/generated/phase4/mysql_load" / f"load_{stamp}.json"
    atomic_write(path, json_bytes(report))
    print(f"Load {report['status']}; run {report['run_id']}; totals: {report['totals']}")
    print(f"Load evidence: {path.relative_to(root)}")
    require(report["status"] == "success", "Pilot load failed; check the sanitized execution report.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--limit", type=int, help="First 1-9 manifest batches; omit for all nine.")
    args = parser.parse_args()
    try:
        run(**vars(args))
    except (ValueError, OSError, KeyError, TypeError, mysql.connector.Error):
        raise SystemExit("FAIL: Check reviewed inputs, schema setup and database access. Private details omitted.") from None


if __name__ == "__main__":
    main()
