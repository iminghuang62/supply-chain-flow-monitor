"""Phase 7.1: verify approved files, schema and existing facts before any load.

Run: python -m pipeline.preflight_full_load
Only local reports are written. MySQL access is a read-only transaction.
"""

import csv
from datetime import datetime, timezone
import io
import itertools
import json
from pathlib import Path
import re

import mysql.connector

from pipeline import approve_quality
from pipeline import reconcile_quality
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import OUTPUT_FIELDS, atomic_write, json_bytes
from pipeline.load_pilot import KEY_FIELDS, VALUE_FIELDS, check_schema
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT, load_frozen_scope

RESULTS = Path("reports/phase7_preflight_results.json")
REPORT = Path("reports/phase7_preflight_verification.md")
QUALITY_PATHS = {"6.1": "reports/phase6_input_results.json",
                 "6.2": "reports/phase6_scope_results.json",
                 "6.3": "reports/phase6_value_results.json",
                 "6.4": "reports/phase6_duplicate_results.json"}


def checked_reference(root, reference, *, expected_path=None, record_count=False):
    path = reference["path"]
    if expected_path is not None:
        inputs.require(path == expected_path, "Unexpected approved evidence path.")
    content = inputs.read_local(root, path)
    inputs.require(inputs.sha(content) == reference["sha256"]
                   and len(content) == reference["bytes"],
                   "Approved file checksum or size differs.")
    if record_count:
        inputs.require(len(content.splitlines()) == reference["records"],
                       "Approved audit record count differs.")
    return content


def expected_paths(scope, batch):
    period, port = batch["period"], batch["port_code"]
    base = f"{period}/{port}_all_hs2"
    version = f"mvp_{scope.scope_version}"
    return {"raw_json": f"data/raw/{version}/{base}.json",
            "metadata_json": f"data/raw/{version}/{base}.meta.json",
            "processed_csv": f"data/processed/{version}/{base}.csv"}


def prepare_inputs(root, scope):
    """Verify all Phase 6 bindings and the exact frozen month-port inventory."""
    root = Path(root)
    approved_bytes = inputs.read_local(root, approve_quality.APPROVED)
    approved = json.loads(approved_bytes)
    inputs.require(approved["status"] == "approved_for_phase7"
                   and approved["ready_for_mysql"] is True
                   and approved["scope_sha256"] == scope.sha256
                   and approved["approved_row_count"] == approved["row_outcomes"]["accepted_rows"]
                   and approved["approved_row_count"] == approved["quality_summary"]["observed_business_keys"]
                   and approved["row_outcomes"]["rejected_rows"] == 0
                   and approved["quality_summary"]["failed_rules"] == 0,
                   "Phase 6 approval does not authorize this snapshot.")
    candidate = json.loads(checked_reference(root, approved["candidate_manifest"],
                        expected_path="reports/phase6_candidate_input_manifest.json"))
    reconciliation = json.loads(checked_reference(root, approved["phase6_6_reconciliation"],
                               expected_path="reports/phase6_reconciliation_results.json"))
    inputs.require(candidate["status"] == "candidate_pending_phase6_6_and_6_7"
                   and candidate["scope_sha256"] == approved["scope_sha256"]
                   and candidate["dataset_fingerprint_sha256"] == approved["dataset_fingerprint_sha256"]
                   and candidate["candidate_rows"] == approved["approved_row_count"]
                   and reconciliation["status"] == "complete"
                   and reconciliation["candidate_manifest_sha256"] == approved["candidate_manifest"]["sha256"]
                   and reconciliation["dataset_fingerprint_sha256"] == approved["dataset_fingerprint_sha256"]
                   and reconciliation["totals"]["accepted_rows"] == approved["approved_row_count"]
                   and reconciliation["totals"]["batches"] == approved["approved_batch_count"]
                   and all(reconciliation["checks"].values()),
                   "Approved manifest, candidate list and reconciliation disagree.")
    inputs.require(set(approved["prior_quality_results"]) == set(QUALITY_PATHS)
                   and set(approved["local_row_evidence"]) == {"6.2", "6.3", "6.4"},
                   "Phase 6 audit references are incomplete.")
    for phase, path in QUALITY_PATHS.items():
        ref = approved["prior_quality_results"][phase]
        inputs.require(ref["results_path"] == path, "Unexpected quality result path.")
        content = inputs.read_local(root, path)
        inputs.require(inputs.sha(content) == ref["results_sha256"],
                       "Phase 6 quality evidence changed.")
    artifacts = {"rules": approved["local_rule_evidence"],
                 **approved["local_row_evidence"]}
    for ref in artifacts.values():
        inputs.require(re.fullmatch(r"reports/generated/phase6/[^/]+/[^/]+/[^/]+\.jsonl",
                                    ref["path"]) is not None,
                       "Unexpected local audit artifact path.")
        checked_reference(root, ref, record_count=True)

    batches = candidate["batches"]
    pairs = {(period, port) for period, port in itertools.product(scope.months, scope.ports)}
    inputs.require(candidate["batch_count"] == approved["approved_batch_count"] == len(pairs)
                   and candidate["files_per_batch"] == 3 and len(batches) == len(pairs),
                   "Approved batch inventory is incomplete.")
    seen_pairs, seen_ids, seen_paths, files = set(), set(), set(), {}
    for batch in batches:
        pair, batch_id = (batch["period"], batch["port_code"]), batch["batch_id"]
        inputs.require(pair in pairs and pair not in seen_pairs
                       and batch_id == f"{pair[0]}_{pair[1]}_all_hs2" and batch_id not in seen_ids,
                       "Approved batch has a duplicate or out-of-scope identity.")
        seen_pairs.add(pair)
        seen_ids.add(batch_id)
        expected = expected_paths(scope, batch)
        inputs.require(set(batch["files"]) == set(expected), "Approved batch files are incomplete.")
        for kind, expected_path in expected.items():
            ref = batch["files"][kind]
            inputs.require(ref["path"] not in seen_paths, "Approved file path was repeated.")
            seen_paths.add(ref["path"])
            content = checked_reference(root, ref, expected_path=expected_path)
            files[ref["path"]] = {"sha256": inputs.sha(content), "bytes": len(content)}
    inputs.require(seen_pairs == pairs and len(files) == 3 * len(pairs),
                   "Some approved month-port files are absent.")
    fingerprint = inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    inputs.require(fingerprint == approved["dataset_fingerprint_sha256"],
                   "The approved dataset fingerprint changed.")
    inputs.require(sum(b["candidate_rows"] for b in batches) == approved["approved_row_count"]
                   and sum(b["raw_rows"] for b in batches) == approved["row_outcomes"]["raw_rows"]
                   and all(b["rejected_rows"] == 0 for b in batches),
                   "Approved row totals differ from batch inventory.")
    return approved, candidate, {"approved_manifest_sha256": inputs.sha(approved_bytes),
                                  "candidate_manifest_sha256": approved["candidate_manifest"]["sha256"],
                                  "dataset_fingerprint_sha256": fingerprint,
                                  "files_checked": len(files), "batches_checked": len(batches)}


def read_existing_facts(connection):
    """Inspect the prepared schema, then take a read-only snapshot of facts."""
    check_schema(connection)
    connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION(), DATABASE()")
            version, database = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM trade_flows")
            total_fact_rows = cursor.fetchone()[0]
        facts = {}
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("""SELECT t.report_year,t.report_month,p.port_code,p.port_name,
                c.country_code,c.country_name,h.hs2_code,h.hs2_description,
                f.general_import_value_usd,f.vessel_shipping_weight_kg,
                f.air_shipping_weight_kg,f.containerized_vessel_shipping_weight_kg
                FROM trade_flows f JOIN ports p USING (port_id)
                JOIN countries c USING (country_id) JOIN commodities h USING (commodity_id)
                JOIN time_periods t USING (period_id)""")
            for row in cursor:
                key = (f"{row['report_year']:04d}-{row['report_month']:02d}",
                       row["port_code"], row["country_code"], row["hs2_code"])
                inputs.require(key not in facts, "Existing facts contain duplicate business keys.")
                facts[key] = {"measures": tuple(row[field] for field in VALUE_FIELDS),
                              "labels": (row["port_name"], row["country_name"], row["hs2_description"])}
        inputs.require(len(facts) == total_fact_rows,
                       "Fact joins concealed database rows; inspect referential integrity.")
        return {"version": version, "database": database, "facts": facts}
    finally:
        connection.rollback()


def exact_measure(value, *, required=False):
    if value == "" and not required:
        return None
    inputs.require(isinstance(value, str) and re.fullmatch(r"[0-9]+", value) is not None
                   and len(value.lstrip("0") or "0") <= 20,
                   "Approved CSV contains an invalid exact-integer measure.")
    number = int(value)
    inputs.require(number < 10**20, "Approved CSV measure exceeds DECIMAL(20,0).")
    return number


def compare_csv_to_facts(root, scope, approved, candidate, existing):
    """Stream approved CSVs; compare all existing keys, labels and exact values."""
    seen_keys, matched = set(), 0
    facts = existing["facts"]
    for batch in candidate["batches"]:
        content = checked_reference(root, batch["files"]["processed_csv"])
        reader = csv.DictReader(io.StringIO(content.decode("utf-8"), newline=""), strict=True)
        inputs.require(reader.fieldnames == list(OUTPUT_FIELDS), "Approved CSV header changed.")
        count = 0
        for row in reader:
            count += 1
            key = tuple(row[field] for field in KEY_FIELDS)
            inputs.require(key not in seen_keys, "Approved CSV has a duplicate business key.")
            seen_keys.add(key)
            scope.validate_membership(period=key[0], port_code=key[1],
                                      country_code=key[2], hs2_code=key[3])
            inputs.require(key[:2] == (batch["period"], batch["port_code"])
                           and row["scope_version"] == scope.scope_version
                           and row["scope_sha256"] == scope.sha256,
                           "Approved CSV row is outside its bound batch or scope.")
            measures = tuple(exact_measure(row[field], required=(field == VALUE_FIELDS[0]))
                             for field in VALUE_FIELDS)
            labels = (row["port_name"], row["country_name"], row["hs2_description"])
            if key in facts:
                found = facts[key]
                inputs.require(found["measures"] == measures,
                               "Existing pilot fact conflicts with approved measures, including NULL versus zero.")
                inputs.require(found["labels"] == labels,
                               "Existing dimension label conflicts with an approved row.")
                matched += 1
        inputs.require(count == batch["candidate_rows"],
                       "Approved CSV row count differs from its batch count; review excluded-row mapping.")
    inputs.require(len(seen_keys) == approved["approved_row_count"],
                   "Approved CSV total differs from Phase 6 approval.")
    inputs.require(matched == len(facts),
                   "Existing database contains a fact outside the approved dataset.")
    return {"approved_csv_rows": len(seen_keys), "existing_fact_rows": len(facts),
            "matching_existing_facts": matched, "conflicting_existing_facts": 0,
            "unexpected_existing_facts": 0, "candidate_new_facts": len(seen_keys) - matched}


def recheck_files(root, candidate, fingerprint):
    files = {}
    for batch in candidate["batches"]:
        for ref in batch["files"].values():
            content = checked_reference(root, ref)
            files[ref["path"]] = {"sha256": inputs.sha(content), "bytes": len(content)}
    inputs.require(inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
                   == fingerprint, "Source files changed during Phase 7 preflight.")


def audit(root, scope, connection):
    root = Path(root)
    approved, candidate, file_checks = prepare_inputs(root, scope)
    existing = read_existing_facts(connection)
    counts = compare_csv_to_facts(root, scope, approved, candidate, existing)
    recheck_files(root, candidate, file_checks["dataset_fingerprint_sha256"])
    return {"phase": "7.1", "status": "go", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "scope_sha256": scope.sha256, **file_checks, "approved_rows": approved["approved_row_count"],
            "mysql_version": existing["version"], "database": existing["database"],
            "mysql_schema": "pass", "approved_file_checks": "pass",
            "pilot_overlap": "pass", "counts": counts,
            "database_writes": 0, "http_calls": 0,
            "note": "Read-only snapshot; Phase 7.2 must rerun this gate immediately before writing."}


def report_markdown(result):
    counts = result["counts"]
    return f"""# Phase 7.1 full-load preflight

**GO** at {result['checked_at_utc']} (UTC). The approved Phase 6 snapshot,
MySQL schema and existing fact overlap passed the read-only checks.
[Structured results](phase7_preflight_results.json) contain the counts and
source fingerprints.

| Check | Result |
| --- | ---: |
| Approved month-port batches | {result['batches_checked']:,} |
| Verified raw, metadata and CSV files | {result['files_checked']:,} |
| Approved CSV rows | {counts['approved_csv_rows']:,} |
| Existing facts | {counts['existing_fact_rows']:,} |
| Existing facts matching approved keys, labels and measures | {counts['matching_existing_facts']:,} |
| Conflicting / unexpected existing facts | {counts['conflicting_existing_facts']:,} / {counts['unexpected_existing_facts']:,} |
| Candidate new facts | {counts['candidate_new_facts']:,} |

The schema check passed on MySQL {result['mysql_version']} in database
`{result['database']}`. Existing fact comparisons use exact integers and keep
NULL distinct from reported zero. Source files were hashed before and after
the comparison. No API calls or database writes occurred. This is a snapshot,
not the full load: Phase 7.2 must rerun the gate just before writing, then
apply one transactional batch at a time. A changed file, missing constraint,
conflicting fact or unexpected existing key stops preflight.
"""


def run(*, root=ROOT, connection=None, scope=None):
    root = Path(root)
    if scope is None:
        scope = load_frozen_scope(root / "config/frozen_scope_v1.json")
    owned = connection is None
    if owned:
        from dotenv import load_dotenv
        load_dotenv(root / ".env", override=False)
        connection = connect_project_database()
    try:
        result = audit(root, scope, connection)
    finally:
        if owned:
            connection.close()
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 7.1 GO: {result['files_checked']:,} files, {result['approved_rows']:,} approved rows, "
          f"{result['counts']['matching_existing_facts']:,} matching existing facts; see {REPORT}.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, KeyError, TypeError, UnicodeError, csv.Error,
            mysql.connector.Error):
        raise SystemExit("STOP: Phase 7.1 preflight failed. No database writes were made. "
                         "Review approved files, schema and existing facts.") from None


if __name__ == "__main__":
    main()
