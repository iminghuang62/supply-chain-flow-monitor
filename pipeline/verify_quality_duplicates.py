"""Phase 6.4: audit duplicate business keys and observed scope coverage offline."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_scope as scope_audit
from pipeline import verify_quality_values as values_audit
from pipeline.extract_mvp import MEASURES, atomic_write, json_bytes
from pipeline.scope import ROOT

RESULTS = Path("reports/phase6_duplicate_results.json")
REPORT = Path("reports/phase6_duplicate_verification.md")
POLICY_VERSION = "duplicates_v1"
BUSINESS_KEY_FIELDS = ("period", "port_code", "country_code", "hs2_code")


def business_key(row):
    return (row["YEAR"] + "-" + row["MONTH"], row["PORT"], row["CTY_CODE"], row["I_COMMODITY"])


def load_signature(row, clean):
    """Compare exact fact measures and dimension labels; LAST_UPDATE belongs to source metadata."""
    return tuple(clean[field] for field in MEASURES.values()) + tuple(
        row[field] for field in ("PORT_NAME", "CTY_NAME", "I_COMMODITY_LDESC"))


def prepare(root):
    prepared = values_audit.prepare(root)
    scope, manifest, baseline, earlier = prepared
    saved_bytes = inputs.read_local(root, values_audit.RESULTS)
    saved = json.loads(saved_bytes)
    current = values_audit.audit(root, *prepared, lambda record: None)
    inputs.require(saved["status"] == current["status"] == "complete"
        and saved["quality_status"] == current["quality_status"]
        and current["csv_matches"] is True
        and saved["policy_version"] == values_audit.POLICY_VERSION
        and saved["scope_sha256"] == scope.sha256
        and saved["dataset_fingerprint_sha256"] == current["dataset_fingerprint_sha256"]
        and saved["preflight"]["phase6_2_results_sha256"] == earlier["phase6_2_results_sha256"]
        and saved["totals"] == current["totals"] and saved["batches"] == current["batches"]
        and saved["measure_profiles"] == current["measure_profiles"]
        and saved["warning_counts"] == current["warning_counts"],
        "Phase 6.3 evidence does not approve the rechecked snapshot.")
    artifact = saved["evidence_artifact"]
    content = inputs.read_local(root, artifact["path"])
    inputs.require(inputs.sha(content) == artifact["sha256"] and len(content) == artifact["bytes"]
        and len(content.splitlines()) == artifact["records"], "Phase 6.3 evidence artifact changed.")
    return scope, manifest, baseline, {"phase6_3_results_path": str(values_audit.RESULTS),
        "phase6_3_results_sha256": inputs.sha(saved_bytes),
        "dataset_fingerprint_sha256": current["dataset_fingerprint_sha256"],
        "value_totals": current["totals"], "value_batches": current["batches"]}


def audit(root, scope, manifest, baseline, preflight, evidence_sink):
    inventory = {batch["batch_id"]: batch for batch in baseline["batches"]}
    prior = {batch["batch_id"]: batch for batch in preflight["value_batches"]}
    # Memory is proportional to distinct keys. Raw records are re-read only for
    # duplicate exceptions, so the 325k passing rows are not copied into RAM.
    groups = {}
    observed_by_batch = Counter()
    for planned in manifest["batches"]:
        batch_id = planned["batch_id"]
        raw_path = planned["files"]["raw_json"]
        meta_path = planned["files"]["metadata_json"]
        raw = inputs.read_local(root, raw_path)
        metadata_bytes = inputs.read_local(root, meta_path)
        for kind, content in (("raw_json", raw), ("metadata_json", metadata_bytes)):
            ref = inventory[batch_id]["files"][kind]
            inputs.require(inputs.sha(content) == ref["sha256"] and len(content) == ref["bytes"],
                           "Source changed during duplicate audit.")
        metadata = json.loads(metadata_bytes)
        payload = json.loads(raw)
        raw_count, _ = inputs.raw_structure(payload, metadata["http_status"])
        count = 0
        for position, values in enumerate(payload[1:] if payload is not None else [], 1):
            row = dict(zip(payload[0], values))
            if scope_audit.classify(row, scope, planned)[0] != "scope_pass":
                continue
            clean, reasons, _ = values_audit.validate_values(row)
            if reasons:
                continue
            count += 1
            key, signature = business_key(row), load_signature(row, clean)
            reference = {"batch_id": batch_id, "source_path": raw_path,
                "source_sha256": metadata["payload_sha256"], "source_row_number": position}
            group = groups.get(key)
            if group is None:
                groups[key] = [signature, reference, None, False]
                observed_by_batch[batch_id] += 1
            else:
                if group[2] is None:
                    group[2] = []
                group[2].append(reference)
                if signature != group[0]:
                    group[3] = True
        inputs.require(raw_count == prior[batch_id]["raw_rows"]
            and count == prior[batch_id]["value_passing_rows"],
            "Raw or value-passing counts differ from Phase 6.3.")

    counts = {batch["batch_id"]: Counter() for batch in manifest["batches"]}
    by_month, by_port, by_hs2, by_country = (Counter() for _ in range(4))
    duplicate_keys = conflicting_keys = 0
    source_cache = {}

    def with_raw(reference, outcome, reason, key):
        path = reference["source_path"]
        if path not in source_cache:
            content = inputs.read_local(root, path)
            inputs.require(inputs.sha(content) == reference["source_sha256"],
                           "Duplicate source changed during evidence creation.")
            source_cache[path] = json.loads(content)
        payload = source_cache[path]
        position = reference["source_row_number"]
        row = dict(zip(payload[0], payload[position]))
        evidence_sink({**reference, "business_key": dict(zip(BUSINESS_KEY_FIELDS, key)),
            "outcome": outcome, "reason": reason, "raw_record": row})

    for key, (_, first, extras, conflict) in groups.items():
        if extras:
            duplicate_keys += 1
        if conflict:
            conflicting_keys += 1
            for reference in (first, *(extras or [])):
                counts[reference["batch_id"]]["conflicting_rows_rejected"] += 1
                with_raw(reference, "rejected", "conflicting_duplicate_key", key)
        else:
            counts[first["batch_id"]]["accepted_rows"] += 1
            month, port, country, hs2 = key
            by_month[month] += 1
            by_port[port] += 1
            by_country[country] += 1
            by_hs2[hs2] += 1
            for reference in extras or []:
                counts[reference["batch_id"]]["identical_duplicates_excluded"] += 1
                with_raw(reference, "excluded", "identical_duplicate_key", key)

    batches = []
    for planned in manifest["batches"]:
        batch_id = planned["batch_id"]
        old, now = prior[batch_id], counts[batch_id]
        batches.append({"batch_id": batch_id, "source_path": old["source_path"],
            "source_sha256": old["source_sha256"], "raw_rows": old["raw_rows"],
            "previously_excluded_rows": old["prior_excluded_rows"],
            "previously_rejected_rows": old["prior_rejected_rows"] + old["newly_rejected_rows"],
            "value_passing_rows": old["value_passing_rows"],
            "accepted_rows": now["accepted_rows"],
            "identical_duplicates_excluded": now["identical_duplicates_excluded"],
            "conflicting_rows_rejected": now["conflicting_rows_rejected"],
            "observed_distinct_keys": observed_by_batch[batch_id],
            "reconciled": old["raw_rows"] == old["prior_excluded_rows"]
                + old["prior_rejected_rows"] + old["newly_rejected_rows"]
                + now["accepted_rows"] + now["identical_duplicates_excluded"]
                + now["conflicting_rows_rejected"]})

    files = {}
    for planned in manifest["batches"]:
        for relative in planned["files"].values():
            content = inputs.read_local(root, relative)
            files[relative] = {"sha256": inputs.sha(content), "bytes": len(content)}
    fingerprint = inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    possible = scope.logical_combination_count
    totals = {"planned_batches": len(manifest["batches"]), "audited_batches": len(batches),
        "raw_rows": sum(b["raw_rows"] for b in batches),
        "previously_excluded_rows": sum(b["previously_excluded_rows"] for b in batches),
        "previously_rejected_rows": sum(b["previously_rejected_rows"] for b in batches),
        "value_passing_rows": sum(b["value_passing_rows"] for b in batches),
        "accepted_rows": sum(b["accepted_rows"] for b in batches),
        "identical_duplicates_excluded": sum(b["identical_duplicates_excluded"] for b in batches),
        "conflicting_rows_rejected": sum(b["conflicting_rows_rejected"] for b in batches),
        "duplicate_keys": duplicate_keys, "conflicting_keys": conflicting_keys,
        "observed_distinct_keys": len(groups), "possible_keys": possible,
        "unobserved_keys": possible - len(groups), "accepted_key_coverage_pct": round(
            100 * sum(b["accepted_rows"] for b in batches) / possible, 4)}
    checks = {"all_batches_audited": totals["audited_batches"] == totals["planned_batches"],
        "value_count_matches_6_3": totals["value_passing_rows"] == preflight["value_totals"]["value_passing_rows"],
        "every_batch_reconciles": all(b["reconciled"] for b in batches),
        "keys_within_frozen_ceiling": totals["observed_distinct_keys"] <= possible,
        "dataset_unchanged": fingerprint == preflight["dataset_fingerprint_sha256"]}
    return {"phase": "6.4", "status": "complete" if all(checks.values()) else "failed",
        "quality_status": "fail" if conflicting_keys else "pass",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(), "policy_version": POLICY_VERSION,
        "scope_sha256": scope.sha256, "preflight": {key: val for key, val in preflight.items() if key != "value_batches"},
        "dataset_fingerprint_sha256": fingerprint, "totals": totals, "checks": checks,
        "coverage": {"definition": "Observed accepted business keys divided by possible frozen keys; not value coverage or proof of data completeness.",
            "months_with_accepted_rows": len(by_month), "ports_with_accepted_rows": len(by_port),
            "hs2_groups_with_accepted_rows": len(by_hs2), "countries_with_accepted_rows": len(by_country),
            "accepted_keys_by_month": dict(sorted(by_month.items())),
            "accepted_keys_by_port": dict(sorted(by_port.items())),
            "accepted_keys_by_hs2": dict(sorted(by_hs2.items())),
            "accepted_keys_by_country": dict(sorted(by_country.items())),
            "batches_with_no_accepted_keys": sum(b["accepted_rows"] == 0 for b in batches)},
        "batches": batches, "http_calls": 0, "credentials_read": False, "mysql_accessed": False,
        "final_row_acceptance_complete": False, "phase6_5_through_6_7_pending": True}


def report_markdown(result):
    t, c, a = result["totals"], result["coverage"], result["duplicate_artifact"]
    return f"""# Phase 6.4 duplicate and observed coverage verification

Audit **{result['status'].upper()}**; duplicate quality **{result['quality_status'].upper()}**.
Checked at {result['checked_at_utc']} (UTC). [Structured results](phase6_duplicate_results.json)
hold batch outcomes, scope coverage and the bound Phase 6.3 snapshot.

| Outcome | Count |
| --- | ---: |
| Planned / audited batches | {t['planned_batches']:,} / {t['audited_batches']:,} |
| Raw rows / value-passing rows | {t['raw_rows']:,} / {t['value_passing_rows']:,} |
| Distinct observed business keys | {t['observed_distinct_keys']:,} |
| Duplicate keys / conflicting keys | {t['duplicate_keys']:,} / {t['conflicting_keys']:,} |
| Provisional accepted rows | {t['accepted_rows']:,} |
| Identical extra rows excluded | {t['identical_duplicates_excluded']:,} |
| Conflicting rows rejected | {t['conflicting_rows_rejected']:,} |
| Previously excluded / rejected | {t['previously_excluded_rows']:,} / {t['previously_rejected_rows']:,} |

Every batch reconciles: raw = provisional accepted + previously excluded/rejected
+ identical extra rows excluded + conflicting rows rejected. Each source row has
one provisional outcome. Final approved input selection and quality-rule evidence
follow in Phase 6.5-6.7; this step has not loaded MySQL.

## Duplicate policy

The natural key is `(period, port_code, country_code, hs2_code)`, matching the
MySQL fact table's unique port-country-commodity-period grain. Only rows passing
6.2 and 6.3 enter this check. The four exact fact measures and port, country and
commodity labels must agree for a duplicate to be identical. LAST_UPDATE is
source-file metadata, not a fact value. When all load-relevant fields agree, the
earliest row in frozen manifest order and then source row order is canonical;
extra rows are excluded with an explicit reason. If any copy conflicts, **every
row with that key is rejected**, including any earlier identical copies. No
arbitrary first value is approved. Original records and source positions are
retained for review. The rule applies across all response files, even though
the current manifest assigns each month-port partition to one batch.

## Observed coverage

The frozen scope has {t['possible_keys']:,} possible month-port-country-HS2 keys.
It contains {t['observed_distinct_keys']:,} distinct observed keys; {t['unobserved_keys']:,}
possible keys had no passing source row. Provisional accepted key occupancy is
**{t['accepted_key_coverage_pct']:.2f}%**. This is key occupancy, **not** import-value
coverage or proof of API completeness. An unobserved combination is missing,
not a reported zero. Coverage includes {c['months_with_accepted_rows']} months,
{c['ports_with_accepted_rows']} ports, {c['hs2_groups_with_accepted_rows']} HS2 groups
and {c['countries_with_accepted_rows']} countries with at least one accepted row.
There are {c['batches_with_no_accepted_keys']} month-port batches with no accepted
row. Per-month, port, commodity, country and batch counts are in the JSON results.

## Evidence and reproduction

```bash
python -m pipeline.verify_quality_duplicates
```

The checker revalidates the earlier audit chain in memory, verifies source hashes
while reading, then rechecks all 3,780 files afterward. The fingerprint remains
`{result['dataset_fingerprint_sha256']}`. An ignored local JSONL artifact at
`{a['path']}` retains {a['records']:,} duplicate records ({a['bytes']:,} bytes),
SHA-256 `{a['sha256']}`. Each record has the key, source path/hash, one-based raw
row number, outcome, reason and original raw record. An empty file explicitly
records zero duplicates. The UTC audit time above applies to the artifact.

No input files were rewritten and no extra processed CSV was created. A changed
or incomplete snapshot stops before report publication; conflicting duplicates
save evidence and cause a nonzero exit. No credentials, Census requests or MySQL
connections are used. Phase 6.5-6.7 still need final evidence, reconciliation and
load approval.
"""


def run(*, root=ROOT):
    root = Path(root)
    prepared = prepare(root)
    relative = Path("reports/generated/phase6/duplicates") / uuid4().hex / "duplicates.jsonl"
    with TemporaryDirectory() as directory:
        temporary = Path(directory) / "duplicates.jsonl"
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            result = audit(root, *prepared, lambda record: stream.write(json.dumps(record, ensure_ascii=True) + "\n"))
        inputs.require(result["status"] == "complete", "Duplicate audit did not reconcile or inputs changed.")
        content = temporary.read_bytes()
    result["duplicate_artifact"] = {"path": relative.as_posix(), "sha256": inputs.sha(content),
        "bytes": len(content), "records": result["totals"]["identical_duplicates_excluded"]
                                     + result["totals"]["conflicting_rows_rejected"]}
    atomic_write(root / relative, content)
    atomic_write(root / RESULTS, json_bytes(result))
    atomic_write(root / REPORT, report_markdown(result).encode())
    print(f"Phase 6.4 {result['status']}; duplicate quality {result['quality_status']}: "
          f"{result['totals']['accepted_rows']:,} provisional keys; see {REPORT}.")
    inputs.require(result["quality_status"] == "pass", "Conflicting duplicate keys require review.")
    return result


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError):
        raise SystemExit("FAIL: Duplicate verification stopped. Review saved inputs or evidence; "
                         "private details omitted. No source data changed.") from None


if __name__ == "__main__":
    main()
