"""Phase 6.3: offline numeric, missingness and SQL-field compatibility audit."""

from collections import Counter
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from uuid import uuid4

from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_scope as scope_audit
from pipeline.extract_mvp import MEASURES, OUTPUT_FIELDS, atomic_write, json_bytes
from pipeline.scope import ROOT

RESULTS = Path("reports/phase6_value_results.json")
REPORT = Path("reports/phase6_value_verification.md")
POLICY_VERSION = "values_v1"


def validate_values(row):
    """Return exact values, rejection reasons and independent warnings; never repair input."""
    clean, reasons, warnings = {}, [], []
    for source, target in MEASURES.items():
        value = row.get(source)
        if value is None or value == "":
            if source == "GEN_VAL_MO":
                reasons.append("missing_" + source)
            else:
                clean[target] = None
                warnings.append("missing_" + source)
        elif not isinstance(value, str) or re.fullmatch(r"[0-9]+", value) is None:
            reasons.append("invalid_integer_" + source)
        else:
            # Bound significant digits before int(): huge strings must not crash an audit.
            digits = value.lstrip("0") or "0"
            if len(digits) > 20:
                reasons.append("decimal_overflow_" + source)
            else:
                clean[target] = int(digits)
    for field, limit in (("PORT_NAME", 255), ("CTY_NAME", 255), ("I_COMMODITY_LDESC", None)):
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            reasons.append("missing_or_invalid_" + field)
            continue
        try:
            size = len(value.encode("utf-8"))
        except UnicodeEncodeError:
            reasons.append("invalid_encoding_" + field)
            continue
        if (limit is not None and len(value) > limit) or (limit is None and size > 65535):
            reasons.append("field_too_long_" + field)
    update = row.get("LAST_UPDATE")
    if update is not None:
        if not isinstance(update, str):
            reasons.append("invalid_LAST_UPDATE")
        else:
            try:
                update.encode("utf-8")
            except UnicodeEncodeError:
                reasons.append("invalid_encoding_LAST_UPDATE")
            if len(update) > 64:
                reasons.append("field_too_long_LAST_UPDATE")
    vessel = clean.get("vessel_shipping_weight_kg")
    container = clean.get("containerized_vessel_shipping_weight_kg")
    if vessel is not None and container is not None and container > vessel:
        warnings.append("container_weight_exceeds_vessel_weight")
    return clean, reasons, warnings


def expected_csv(row, clean, warnings, scope):
    record = dict(clean, period=row["YEAR"] + "-" + row["MONTH"], port_code=row["PORT"],
        country_code=row["CTY_CODE"], hs2_code=row["I_COMMODITY"], port_name=row["PORT_NAME"],
        country_name=row["CTY_NAME"], hs2_description=row["I_COMMODITY_LDESC"],
        source_last_update=row["LAST_UPDATE"], quality_flags=";".join(warnings),
        scope_version=scope.scope_version, scope_sha256=scope.sha256)
    return {key: "" if record[key] is None else str(record[key]) for key in OUTPUT_FIELDS}


def prepare(root):
    prepared = scope_audit.prepare(root)
    scope, manifest, baseline, earlier = prepared
    saved_bytes = inputs.read_local(root, scope_audit.RESULTS)
    saved = json.loads(saved_bytes)
    current = scope_audit.audit(root, *prepared, lambda record: None)
    inputs.require(saved["status"] == current["status"] == "complete"
        and saved["policy_version"] == scope_audit.POLICY_VERSION
        and saved["scope_sha256"] == scope.sha256
        and saved["dataset_fingerprint_sha256"] == current["dataset_fingerprint_sha256"]
        and saved["preflight"]["phase6_1_results_sha256"] == earlier["phase6_1_results_sha256"]
        and saved["totals"] == current["totals"] and saved["batches"] == current["batches"],
        "Phase 6.2 evidence does not match the rechecked snapshot.")
    artifact = saved["exception_artifact"]
    content = inputs.read_local(root, artifact["path"])
    inputs.require(inputs.sha(content) == artifact["sha256"] and len(content) == artifact["bytes"],
                   "Phase 6.2 exception evidence changed.")
    return scope, manifest, baseline, {
        "phase6_2_results_path": str(scope_audit.RESULTS), "phase6_2_results_sha256": inputs.sha(saved_bytes),
        "dataset_fingerprint_sha256": current["dataset_fingerprint_sha256"],
        "scope_totals": current["totals"], "scope_batches": current["batches"]}


def audit(root, scope, manifest, baseline, preflight, evidence_sink):
    inventory = {b["batch_id"]: b for b in baseline["batches"]}
    prior = {b["batch_id"]: b for b in preflight["scope_batches"]}
    batches, reasons_all, warnings_all = [], Counter(), Counter()
    profiles = {field: {"observed": 0, "missing": 0, "zero": 0, "min": None, "max": None}
                for field in MEASURES}
    for planned in manifest["batches"]:
        contents = {}
        for kind, relative in planned["files"].items():
            content = inputs.read_local(root, relative)
            ref = inventory[planned["batch_id"]]["files"][kind]
            inputs.require(inputs.sha(content) == ref["sha256"] and len(content) == ref["bytes"],
                           "Inputs changed after preflight.")
            contents[kind] = content
        payload, meta = json.loads(contents["raw_json"]), json.loads(contents["metadata_json"])
        raw_count, _ = inputs.raw_structure(payload, meta["http_status"])
        inputs.csv_structure(contents["processed_csv"])
        csv_rows = list(csv.DictReader(io.StringIO(contents["processed_csv"].decode("utf-8"), newline="")))
        counts, reasons, warnings = Counter(), Counter(), Counter()
        csv_index = 0
        for position, values in enumerate(payload[1:] if payload is not None else [], 1):
            row = dict(zip(payload[0], values))
            outcome, _ = scope_audit.classify(row, scope, planned)
            counts[outcome] += 1
            if outcome != "scope_pass":
                continue
            clean, row_reasons, row_warnings = validate_values(row)
            counts["value_rejected" if row_reasons else "value_pass"] += 1
            counts["warning_rows"] += bool(row_warnings)
            counts["passing_warning_rows"] += bool(row_warnings) and not row_reasons
            reasons.update(row_reasons)
            warnings.update(row_warnings)
            mismatch = []
            if not row_reasons:
                expected = expected_csv(row, clean, row_warnings, scope)
                actual = csv_rows[csv_index] if csv_index < len(csv_rows) else {}
                mismatch = [key for key in OUTPUT_FIELDS if actual.get(key) != expected[key]]
                counts["csv_mismatch_rows"] += bool(mismatch)
                # Profiles cover value-passing raw rows, regardless of CSV mismatch.
                for source, target in MEASURES.items():
                    value, profile = clean[target], profiles[source]
                    if value is None:
                        profile["missing"] += 1
                    else:
                        profile["observed"] += 1
                        profile["zero"] += value == 0
                        profile["min"] = value if profile["min"] is None else min(profile["min"], value)
                        profile["max"] = value if profile["max"] is None else max(profile["max"], value)
            csv_index += 1
            if row_reasons or row_warnings or mismatch:
                counts["evidence_records"] += 1
                evidence_sink({"batch_id": planned["batch_id"], "source_path": planned["files"]["raw_json"],
                    "source_sha256": meta["payload_sha256"], "source_row_number": position,
                    "outcome": "rejected" if row_reasons else "value_pass", "reasons": row_reasons,
                    "warnings": row_warnings, "csv_mismatched_fields": mismatch, "raw_record": row})
        previous = prior[planned["batch_id"]]
        scope_matches = (raw_count == previous["raw_rows"] and counts["scope_pass"] == previous["scope_passing_rows"]
            and counts["excluded"] == previous["excluded_rows"] and counts["rejected"] == previous["rejected_rows"])
        batches.append({"batch_id": planned["batch_id"], "source_path": planned["files"]["raw_json"],
            "source_sha256": meta["payload_sha256"], "raw_rows": raw_count,
            "scope_passing_rows": counts["scope_pass"], "prior_excluded_rows": counts["excluded"],
            "prior_rejected_rows": counts["rejected"], "value_passing_rows": counts["value_pass"],
            "newly_rejected_rows": counts["value_rejected"], "warning_rows": counts["warning_rows"],
            "passing_warning_rows": counts["passing_warning_rows"], "evidence_records": counts["evidence_records"],
            "csv_rows": len(csv_rows), "csv_mismatch_rows": counts["csv_mismatch_rows"],
            "csv_row_count_matches": len(csv_rows) == csv_index, "scope_matches_6_2": scope_matches,
            "reconciled": raw_count == counts["value_pass"] + counts["value_rejected"] + counts["excluded"] + counts["rejected"],
            "reason_counts": dict(sorted(reasons.items())), "warning_counts": dict(sorted(warnings.items()))})
        reasons_all.update(reasons)
        warnings_all.update(warnings)
    files = {}
    for planned in manifest["batches"]:
        for relative in planned["files"].values():
            content = inputs.read_local(root, relative)
            files[relative] = {"sha256": inputs.sha(content), "bytes": len(content)}
    fingerprint = inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    totals = {"planned_batches": len(manifest["batches"]), "audited_batches": len(batches),
        **{key: sum(b[key] for b in batches) for key in ("raw_rows", "scope_passing_rows", "prior_excluded_rows",
            "prior_rejected_rows", "value_passing_rows", "newly_rejected_rows", "warning_rows",
            "passing_warning_rows", "evidence_records", "csv_rows", "csv_mismatch_rows")}}
    checks = {"all_batches_audited": totals["planned_batches"] == totals["audited_batches"],
        "scope_matches_6_2": all(b["scope_matches_6_2"] for b in batches),
        "each_batch_reconciles": all(b["reconciled"] for b in batches),
        "dataset_unchanged": fingerprint == preflight["dataset_fingerprint_sha256"]}
    csv_matches = not totals["csv_mismatch_rows"] and all(b["csv_row_count_matches"] for b in batches)
    return {"phase": "6.3", "status": "complete" if all(checks.values()) else "failed",
        "quality_status": "pass" if csv_matches and not totals["newly_rejected_rows"] else "fail",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(), "policy_version": POLICY_VERSION,
        "scope_sha256": scope.sha256, "preflight": preflight,
        "dataset_fingerprint_sha256": fingerprint, "totals": totals, "checks": checks,
        "csv_matches": csv_matches, "reason_counts": dict(sorted(reasons_all.items())),
        "warning_counts": dict(sorted(warnings_all.items())), "measure_profiles": profiles, "batches": batches,
        "http_calls": 0, "credentials_read": False, "mysql_accessed": False,
        "final_row_acceptance_complete": False, "phase6_4_through_6_7_pending": True}


def report_markdown(result):
    t, a = result["totals"], result["evidence_artifact"]
    profile_rows = "\n".join(f"| {field} | {p['observed']:,} | {p['missing']:,} | {p['zero']:,} | {p['min']} | {p['max']} |"
                             for field, p in result["measure_profiles"].items())
    return f"""# Phase 6.3 numeric and SQL compatibility verification

Audit **{result['status'].upper()}**; value/CSV quality **{result['quality_status'].upper()}**.
Checked at {result['checked_at_utc']} (UTC). [Structured results](phase6_value_results.json)
contain all batch counts and bind this audit to the historical 6.2 evidence.

| Outcome | Count |
| --- | ---: |
| Planned / audited batches | {t['planned_batches']:,} / {t['audited_batches']:,} |
| Raw rows / scope-passing rows | {t['raw_rows']:,} / {t['scope_passing_rows']:,} |
| Previously excluded / rejected | {t['prior_excluded_rows']:,} / {t['prior_rejected_rows']:,} |
| Value-passing rows | {t['value_passing_rows']:,} |
| Newly rejected rows | {t['newly_rejected_rows']:,} |
| Rows with warnings / passing rows with warnings | {t['warning_rows']:,} / {t['passing_warning_rows']:,} |
| CSV field mismatches | {t['csv_mismatch_rows']:,} |

All input checks passed: **{all(result['checks'].values())}**. All CSV fields and
row counts match the derived representation: **{result['csv_matches']}**.
Raw rows = value-passing + newly rejected + previously excluded + previously rejected.
Each row has one outcome; reasons and warnings can overlap. Warnings are not
additional rejected rows. Final acceptance awaits 6.4-6.7, including duplicates.

## Value and missingness policy

Policy `{POLICY_VERSION}` accepts ASCII digit strings as exact Python integers,
with 0 <= value < 10^20 for the four DECIMAL(20,0) fact measures. No float
conversion is used. Leading numeric zeros do not change the number; identifiers
retain their original string form. Negative, fractional, scientific notation,
comma-formatted, whitespace-only and malformed values are rejected, not repaired.
JSON numbers/booleans and text placeholders such as N/A are rejected too.

GEN_VAL_MO is required and stays in USD. VES_WGT_MO, AIR_WGT_MO and CNT_WGT_MO
remain separate kg measures; container weight overlaps vessel weight and must
not be added to it. Empty strings or JSON null weights become None/SQL NULL
with a warning, while a reported zero stays zero. Missing import value is rejected.
Absent observations are never synthesized as zero-valued records. Container
weight above observed vessel weight is a warning; neither number is clipped.

PORT_NAME and CTY_NAME must be nonblank UTF-8 strings of at most 255 characters.
I_COMMODITY_LDESC must be nonblank UTF-8 text of at most 65,535 bytes. LAST_UPDATE
is preserved as source text (including "0" or an empty string), at most 64
characters, or null. Limits match the agreed CREATE scripts; TEXT byte sizing
follows the [MySQL storage requirements](https://dev.mysql.com/doc/refman/8.4/en/storage-requirements.html).
No database connection or schema migration is performed. This step does not
certify loader-specific run/file metadata or server configuration.

## Observed measure profiles

These counts cover value-passing raw rows. Zero counts are a subset of observed
values, never of missing values. Min/max exclude missing observations.

| Source field | Observed | Missing | Zeros | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
{profile_rows}

Rejection reasons: `{json.dumps(result['reason_counts'], sort_keys=True)}`.
Warning reasons: `{json.dumps(result['warning_counts'], sort_keys=True)}`.

## Evidence and reproduction

```bash
python -m pipeline.verify_quality_values
```

The verifier rechecks 6.1 and 6.2 in memory and reuses their scope outcomes.
Only scope-passing rows receive value checks. It compares every processed field
in source order, including numeric NULL/zero representation, labels and warning
flags. CSV discrepancies block approval and remain separate from raw-row
rejections. Row-count mismatches are recorded per batch. Unusable structures or
changed inputs stop before publishing new reports; quality failures save evidence
then exit nonzero. Duplicate handling and final approved-file selection follow later.

Local evidence: `{a['path']}` ({a['records']:,} records, {a['bytes']:,} bytes),
SHA-256 `{a['sha256']}`. Each warning/rejection/CSV discrepancy record retains
batch ID, source path/hash, one-based data-row position, raw record and separate
reason/warning lists. This report's UTC time applies to the artifact. An empty
artifact documents zero exceptions. Keep this ignored file with the local snapshot
for the Phase 7 audit handoff; the reports do not contain database IDs.

All 3,780 production input files are preserved; no duplicate processed CSVs are
created. Dataset fingerprint: `{result['dataset_fingerprint_sha256']}`.
No Census calls, credentials or MySQL access were used. Phase 6.4-6.7 and the
Phase 7 database audit writes remain pending.
"""


def run(*, root=ROOT):
    root = Path(root)
    prepared = prepare(root)
    relative = Path("reports/generated/phase6/values") / uuid4().hex / "evidence.jsonl"
    with TemporaryDirectory() as directory:
        temporary = Path(directory) / "evidence.jsonl"
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            result = audit(root, *prepared, lambda record: stream.write(json.dumps(record, ensure_ascii=True) + "\n"))
        inputs.require(result["status"] == "complete", "Value audit failed reconciliation or input integrity.")
        content = temporary.read_bytes()
    result["evidence_artifact"] = {"path": relative.as_posix(), "sha256": inputs.sha(content),
        "bytes": len(content), "records": result["totals"]["evidence_records"]}
    atomic_write(root / relative, content)
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 6.3 {result['status']}; value quality {result['quality_status']}: "
          f"{result['totals']['value_passing_rows']:,} value-passing rows; see {REPORT}.")
    inputs.require(result["quality_status"] == "pass", "Review retained value/CSV quality failures.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Value verification stopped. Review saved inputs or value evidence; "
                         "private details omitted. No source data changed.") from None


if __name__ == "__main__":
    main()
