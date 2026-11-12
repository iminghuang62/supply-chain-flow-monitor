"""Phase 7.2: load one Phase 6-approved batch into MySQL.

The full 1,260-batch run belongs to Phase 7.3. This command never calls Census.
Run a read-only preview, then explicitly select one batch with --execute.
"""

import argparse
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path

import mysql.connector

from pipeline import preflight_full_load as preflight
from pipeline import prepare_quality_handoff as handoff
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import API_URL, Batch, OUTPUT_FIELDS, atomic_write, json_bytes, request_params
from pipeline.load_pilot import KEY_FIELDS, VALUE_FIELDS
from pipeline.mysql_connection import connect_project_database, mysql_utc
from pipeline.scope import ROOT, load_frozen_scope

RESULTS = Path("reports/phase7_2_loader_results.json")
REPORT = Path("reports/phase7_2_loader_verification.md")


def prepare_batch(root, scope, approved, batch):
    """Read one batch from the SHA-bound handoff, without any database access."""
    raw = preflight.checked_reference(root, batch["files"]["raw_json"])
    meta = json.loads(preflight.checked_reference(root, batch["files"]["metadata_json"]))
    csv_bytes = preflight.checked_reference(root, batch["files"]["processed_csv"])
    request = request_params(scope, Batch(batch["period"], batch["port_code"], scope.hs2_codes))
    inputs.require(meta["scope_version"] == scope.scope_version
                   and meta["scope_sha256"] == scope.sha256
                   and meta["endpoint"] == API_URL and meta["request"] == request
                   and meta["payload_sha256"] == batch["files"]["raw_json"]["sha256"]
                   and meta["http_status"] in (200, 204)
                   and meta["row_count"] == batch["raw_rows"]
                   and (meta["data_status"] == "no_data") == (batch["raw_rows"] == 0),
                   "Batch metadata differs from the approved response.")
    retrieved = datetime.fromisoformat(meta["retrieved_at_utc"])
    inputs.require(retrieved.utcoffset() is not None, "Source retrieval time has no timezone.")
    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"), newline=""), strict=True)
    inputs.require(reader.fieldnames == list(OUTPUT_FIELDS), "Approved CSV header differs.")
    rows, keys = [], set()
    labels_by_code = {"port": {}, "country": {}, "hs2": {}}
    for row in reader:
        key = tuple(row[field] for field in KEY_FIELDS)
        inputs.require(key not in keys and key[:2] == (batch["period"], batch["port_code"])
                       and row["scope_version"] == scope.scope_version
                       and row["scope_sha256"] == scope.sha256,
                       "Approved CSV contains a duplicate or out-of-batch row.")
        keys.add(key)
        scope.validate_membership(period=key[0], port_code=key[1],
                                  country_code=key[2], hs2_code=key[3])
        values = tuple(preflight.exact_measure(row[field], required=(field == VALUE_FIELDS[0]))
                       for field in VALUE_FIELDS)
        inputs.require(all(row[name] and len(row[name]) <= 255 for name in
                           ("port_name", "country_name"))
                       and row["hs2_description"]
                       and len(row["hs2_description"].encode("utf-8")) <= 65535
                       and len(row["source_last_update"]) <= 64,
                       "Approved label or source update token exceeds its SQL field.")
        labels = (row["port_name"], row["country_name"], row["hs2_description"])
        for kind, code, label in zip(("port", "country", "hs2"), (key[1], key[2], key[3]), labels):
            seen_label = labels_by_code[kind].setdefault(code, label)
            inputs.require(seen_label == label, "Approved batch has inconsistent dimension labels.")
        rows.append({"key": key, "values": values, "labels": labels,
                     "last_update": row["source_last_update"],
                     "quality_flags": row["quality_flags"] or None})
    inputs.require(len(rows) == batch["candidate_rows"]
                   and batch["raw_rows"] == len(rows) + batch["excluded_rows"] + batch["rejected_rows"],
                   "Approved row outcomes are not supported by this loading snapshot.")
    measured = meta.get("retrieval_measurements") or {}
    response_bytes = measured.get("response_body_bytes")
    inputs.require(response_bytes is None or (type(response_bytes) is int and response_bytes >= 0),
                   "Invalid original HTTP response size.")
    return {"batch": batch, "metadata": meta, "rows": rows,
            "retrieved_at": mysql_utc(retrieved), "response_bytes": response_bytes,
            "raw_file_bytes": len(raw)}


def rules_for_batch(root, approved, batch):
    content = preflight.checked_reference(root, approved["local_rule_evidence"], record_count=True)
    selected = []
    for line in content.splitlines():
        rule = json.loads(line)
        if rule["batch_id"] == batch["batch_id"]:
            inputs.require(rule["source_path"] == batch["files"]["raw_json"]["path"]
                           and rule["source_sha256"] == batch["files"]["raw_json"]["sha256"]
                           and rule["rule_name"] in handoff.RULES
                           and rule["status"] in ("pass", "warning")
                           and type(rule["affected_rows"]) is int and rule["affected_rows"] >= 0,
                           "Quality result does not belong to the approved source.")
            checked = datetime.fromisoformat(rule["checked_at_utc"])
            inputs.require(checked.utcoffset() is not None, "Quality timestamp has no timezone.")
            selected.append((rule["rule_name"], rule["status"], rule["affected_rows"], mysql_utc(checked)))
    inputs.require(len(selected) == len(handoff.RULES)
                   and {item[0] for item in selected} == set(handoff.RULES),
                   "Approved source quality rules are incomplete or repeated.")
    return selected


def rejections_for_batch(root, approved, batch):
    """Bind terminal rejection evidence to its raw source row, once per row."""
    raw = json.loads(preflight.checked_reference(root, batch["files"]["raw_json"]))
    rejected = {}
    for phase in ("6.2", "6.3", "6.4"):
        content = preflight.checked_reference(root, approved["local_row_evidence"][phase], record_count=True)
        for line in content.splitlines():
            evidence = json.loads(line)
            if evidence["batch_id"] != batch["batch_id"] or evidence["outcome"] != "rejected":
                continue
            number = evidence["source_row_number"]
            inputs.require(evidence["source_path"] == batch["files"]["raw_json"]["path"]
                           and evidence["source_sha256"] == batch["files"]["raw_json"]["sha256"]
                           and type(number) is int and 1 <= number <= batch["raw_rows"]
                           and number not in rejected,
                           "Rejected row has a duplicate or wrong source reference.")
            raw_record = dict(zip(raw[0], raw[number]))
            inputs.require(evidence["raw_record"] == raw_record,
                           "Rejected row differs from the approved raw response.")
            reasons = evidence.get("reasons", evidence.get("reason"))
            inputs.require((isinstance(reasons, list) and reasons and
                            all(isinstance(reason, str) and reason for reason in reasons))
                           or (isinstance(reasons, str) and reasons),
                           "Rejected row has no recorded reason.")
            rejected[number] = (raw_record, json.dumps({"source_row_number": number,
                             "reasons": reasons if isinstance(reasons, list) else [reasons]}, sort_keys=True))
    inputs.require(len(rejected) == batch["rejected_rows"],
                   "Rejected-row evidence count differs from the approved batch.")
    return [rejected[number] for number in sorted(rejected)]


def dimension_id(cursor, table, id_name, code_name, label_name, code, label):
    """Resolve a dimension without silently changing an existing label."""
    cursor.execute(f"SELECT {id_name},{label_name} FROM {table} WHERE {code_name}=%s FOR UPDATE", (code,))
    found = cursor.fetchone()
    if found:
        inputs.require(found[1] == label, "Existing dimension label conflicts with approved data.")
        return found[0]
    cursor.execute(f"INSERT INTO {table} ({code_name},{label_name}) VALUES (%s,%s)", (code, label))
    return cursor.lastrowid


def load_batch(connection, run_id, item, rules, rejections, *, failure_hook=None):
    """Register source, stage, load facts and quality evidence in one transaction."""
    batch, meta, rows = item["batch"], item["metadata"], item["rows"]
    inputs.require(len(rows) == batch["candidate_rows"] and len(rejections) == batch["rejected_rows"]
                   and batch["raw_rows"] == len(rows) + batch["excluded_rows"] + len(rejections),
                   "Batch row outcomes differ from approved counts.")
    updates = sorted({row["last_update"] for row in rows if row["last_update"] != ""})
    source_update = updates[0] if len(updates) == 1 else None
    try:
        connection.start_transaction()
        with connection.cursor() as cursor:
            cursor.execute("""INSERT INTO source_files
                (run_id,file_path,endpoint,request_parameters,retrieved_at,source_last_update,
                 payload_sha256,response_size_bytes,http_status,raw_row_count)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (run_id, batch["files"]["raw_json"]["path"], meta["endpoint"],
                 json.dumps(meta["request"], sort_keys=True), item["retrieved_at"], source_update,
                 meta["payload_sha256"], item["response_bytes"], meta["http_status"], batch["raw_rows"]))
            source_id = cursor.lastrowid
            if rows:
                cursor.executemany("""INSERT INTO stage_trade_flows
                    (run_id,source_file_id,source_row_number,period,port_code,country_code,hs2_code,
                     general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                     containerized_vessel_shipping_weight_kg,quality_flags)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [(run_id, source_id, number, *row["key"], *row["values"], row["quality_flags"])
                     for number, row in enumerate(rows, 1)])
            cursor.execute("SELECT COUNT(*) FROM stage_trade_flows WHERE source_file_id=%s", (source_id,))
            staged = cursor.fetchone()[0]
            inputs.require(staged == batch["candidate_rows"], "Staging count differs from approval.")
            cursor.execute("""SELECT source_row_number,period,port_code,country_code,hs2_code,
                general_import_value_usd,vessel_shipping_weight_kg,air_shipping_weight_kg,
                containerized_vessel_shipping_weight_kg FROM stage_trade_flows
                WHERE source_file_id=%s ORDER BY source_row_number""", (source_id,))
            staged_rows = cursor.fetchall()
            inputs.require(len(staged_rows) == staged, "Staged records changed during loading.")
            ids = {"ports": {}, "countries": {}, "commodities": {}, "periods": {}}
            inserted = unchanged = 0
            for number, period, port, country, hs2, *values in staged_rows:
                row = rows[number - 1]
                inputs.require((period, port, country, hs2) == row["key"]
                               and tuple(values) == row["values"],
                               "Staged key or exact measure differs from the approved CSV.")
                keys = (("ports", "port_id", "port_code", "port_name", port, row["labels"][0]),
                        ("countries", "country_id", "country_code", "country_name", country, row["labels"][1]),
                        ("commodities", "commodity_id", "hs2_code", "hs2_description", hs2, row["labels"][2]))
                resolved = []
                for table, id_name, code_name, label_name, code, label in keys:
                    if code not in ids[table]:
                        ids[table][code] = dimension_id(cursor, table, id_name, code_name, label_name, code, label)
                    resolved.append(ids[table][code])
                if period not in ids["periods"]:
                    year, month = map(int, period.split("-"))
                    cursor.execute("SELECT period_id FROM time_periods WHERE report_year=%s AND report_month=%s FOR UPDATE",
                                   (year, month))
                    found = cursor.fetchone()
                    if found:
                        ids["periods"][period] = found[0]
                    else:
                        cursor.execute("INSERT INTO time_periods (report_year,report_month) VALUES (%s,%s)",
                                       (year, month))
                        ids["periods"][period] = cursor.lastrowid
                fact_ids = (*resolved, ids["periods"][period])
                cursor.execute("""SELECT general_import_value_usd,vessel_shipping_weight_kg,
                    air_shipping_weight_kg,containerized_vessel_shipping_weight_kg FROM trade_flows
                    WHERE port_id=%s AND country_id=%s AND commodity_id=%s AND period_id=%s FOR UPDATE""", fact_ids)
                existing = cursor.fetchone()
                if existing is None:
                    cursor.execute("""INSERT INTO trade_flows
                        (port_id,country_id,commodity_id,period_id,source_file_id,general_import_value_usd,
                         vessel_shipping_weight_kg,air_shipping_weight_kg,containerized_vessel_shipping_weight_kg)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (*fact_ids, source_id, *values))
                    inserted += 1
                else:
                    inputs.require(tuple(existing) == tuple(values),
                                   "Existing fact conflicts with approved data; batch rolled back.")
                    unchanged += 1
            inputs.require(inserted + unchanged == staged, "Fact outcomes differ from staged rows.")
            cursor.executemany("""INSERT INTO data_quality_results
                (run_id,source_file_id,rule_name,status,affected_rows,checked_at)
                VALUES (%s,%s,%s,%s,%s,%s)""",
                [(run_id, source_id, *rule) for rule in rules])
            cursor.execute("SELECT COUNT(*) FROM data_quality_results WHERE run_id=%s AND source_file_id=%s",
                           (run_id, source_id))
            inputs.require(cursor.fetchone()[0] == len(rules), "Persisted quality-rule count differs.")
            if rejections:
                cursor.executemany("""INSERT INTO rejected_records
                    (source_file_id,raw_record,rejection_reason) VALUES (%s,%s,%s)""",
                    [(source_id, json.dumps(raw_record, sort_keys=True), reason)
                     for raw_record, reason in rejections])
            cursor.execute("SELECT COUNT(*) FROM rejected_records WHERE source_file_id=%s", (source_id,))
            inputs.require(cursor.fetchone()[0] == len(rejections), "Persisted rejection count differs.")
            if failure_hook:
                failure_hook()
        connection.commit()
        return {"batch_id": batch["batch_id"], "source_file_id": source_id,
                "raw_rows": batch["raw_rows"], "accepted": len(rows), "excluded": batch["excluded_rows"],
                "rejected": len(rejections), "staged": staged, "inserted": inserted, "unchanged": unchanged,
                "quality_results": len(rules), "status": "committed"}
    except Exception:
        connection.rollback()
        raise


def execute_one(connection, scope, item, rules, rejections, *, failure_hook=None):
    """A run audit survives rollback; the selected batch does not."""
    with connection.cursor() as cursor:
        cursor.execute("""INSERT INTO pipeline_runs (pipeline_name,scope_version,scope_sha256)
            VALUES ('phase7_full_load',%s,%s)""", (scope.scope_version, scope.sha256))
        run_id = cursor.lastrowid
    connection.commit()
    result = {"phase": "7.2", "run_id": run_id, "batch_id": item["batch"]["batch_id"]}
    try:
        result.update(load_batch(connection, run_id, item, rules, rejections, failure_hook=failure_hook))
        result["run_status"] = "success"
    except Exception:
        result["run_status"] = "failed"
        result["status"] = "rolled_back"
        result["error"] = "Selected batch rolled back; inspect local MySQL and approved input evidence."
    finally:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE pipeline_runs SET status=%s,finished_at=%s,error_message=%s WHERE run_id=%s",
                           (result["run_status"], mysql_utc(datetime.now(timezone.utc)), result.get("error"), run_id))
        connection.commit()
    return result


def run(*, batch_id, execute=False, root=ROOT, connection=None, failure_hook=None):
    root = Path(root)
    scope = load_frozen_scope(root / "config/frozen_scope_v1.json")
    approved, candidate, _ = preflight.prepare_inputs(root, scope)
    chosen = next((b for b in candidate["batches"] if b["batch_id"] == batch_id), None)
    inputs.require(chosen is not None, "Choose a batch ID from the approved manifest.")
    item = prepare_batch(root, scope, approved, chosen)
    rules = rules_for_batch(root, approved, chosen)
    rejections = rejections_for_batch(root, approved, chosen)
    if not execute:
        print(f"Phase 7.2 preview: {batch_id}, {len(item['rows'])} accepted rows, "
              f"{len(rules)} quality results; no database or API access.")
        return None
    owned = connection is None
    if owned:
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        connection = connect_project_database()
    try:
        # Recheck every approved file and existing fact before the first write.
        gate = preflight.audit(root, scope, connection)
        inputs.require(gate["status"] == "go", "Full-load preflight did not pass.")
        # Recheck this batch after preflight, as close as possible to the transaction.
        item = prepare_batch(root, scope, approved, chosen)
        rules = rules_for_batch(root, approved, chosen)
        rejections = rejections_for_batch(root, approved, chosen)
        result = execute_one(connection, scope, item, rules, rejections, failure_hook=failure_hook)
        result.update({"approved_manifest_sha256": gate["approved_manifest_sha256"],
                       "dataset_fingerprint_sha256": gate["dataset_fingerprint_sha256"],
                       "preflight_checked_at_utc": gate["checked_at_utc"], "http_calls": 0})
    finally:
        if owned:
            connection.close()
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 7.2 {result['run_status']}: {batch_id}; run {result['run_id']}; "
          f"see {REPORT}.")
    inputs.require(result["run_status"] == "success", "Selected batch rolled back; review the sanitized report.")
    return result


def report_markdown(result):
    if result["run_status"] != "success":
        return f"# Phase 7.2 one-batch loader\n\n**FAILED:** {result['batch_id']}; run {result['run_id']} rolled back.\n"
    rollback = result.get("rollback_test")
    rollback_section = ""
    if rollback:
        rollback_section = f"""
## Rollback check

An intentionally failed approved batch left run `{rollback['run_id']}` marked
`failed`. Its source, staging and quality row counts were each zero after
rollback; its selected month-port had zero committed facts. The failure was
injected after the attempted writes and before commit.
"""
    post = result.get("post_load_check")
    post_section = ""
    if post:
        post_section = f"""
## Post-load read-only check

The full approved-snapshot preflight passed again after this batch:
{post['matching_approved_facts']:,} existing facts matched, with zero conflicting
or unexpected facts. {post['candidate_new_facts']:,} approved facts remain to be
loaded in Phase 7.3.
"""
    return f"""# Phase 7.2 one-batch loader

**PASS:** approved batch `{result['batch_id']}` loaded in MySQL run
`{result['run_id']}` after a fresh Phase 7.1 preflight. No Census API call occurred.

| Outcome | Rows |
| --- | ---: |
| Raw source | {result['raw_rows']:,} |
| Accepted / excluded / rejected | {result['accepted']:,} / {result['excluded']:,} / {result['rejected']:,} |
| Staged | {result['staged']:,} |
| New facts / matching existing facts | {result['inserted']:,} / {result['unchanged']:,} |
| Persisted source quality results | {result['quality_results']:,} |

The source, staging rows, dimensions, new facts and quality results committed in
one transaction. The run and source IDs retain lineage. A failed batch rolls
back those writes while its failed run audit remains. This is the one-batch
Phase 7.2 test; Phase 7.3 will load the remaining approved batches.
{rollback_section}
{post_section}
""".rstrip() + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-id", required=True, help="Approved month_port_all_hs2 batch ID.")
    parser.add_argument("--execute", action="store_true", help="Write only this one batch to MySQL.")
    args = parser.parse_args()
    try:
        run(batch_id=args.batch_id, execute=args.execute)
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, csv.Error, mysql.connector.Error):
        raise SystemExit("STOP: Phase 7.2 batch was not loaded or was rolled back. "
                         "Review approved inputs, schema and the local report. Private details omitted.") from None


if __name__ == "__main__":
    main()
