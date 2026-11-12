"""Phase 6.7: approve the verified dataset snapshot for Phase 7 loading.

Run: python -m pipeline.approve_quality
No API, credentials or MySQL connection is used. The loader must recheck hashes.
"""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from pipeline import prepare_quality_handoff as handoff
from pipeline import reconcile_quality as reconciliation
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT

APPROVED = Path("reports/phase6_approved_input_manifest.json")
REPORT = Path("reports/phase6_quality_report.md")
POLICY_VERSION = "phase6_final_approval_v1"
PHASES = ("6.1", "6.2", "6.3", "6.4")


def linked_result(root, reference):
    content = inputs.read_local(root, reference["results_path"])
    inputs.require(inputs.sha(content) == reference["results_sha256"],
                   "Earlier quality result changed after Phase 6.5.")
    return json.loads(content)


def evaluate(root, prepared, current):
    """Return an approved manifest only if every quality gate is evidenced."""
    root = Path(root)
    handoff_bytes = inputs.read_local(root, handoff.RESULTS)
    saved_handoff = json.loads(handoff_bytes)
    saved_6_6_bytes = inputs.read_local(root, reconciliation.RESULTS)
    saved_6_6 = json.loads(saved_6_6_bytes)
    inputs.require(saved_6_6["status"] == "complete"
                   and saved_6_6["input_approval"] == "pending_phase6_7_review"
                   and saved_6_6["ready_for_mysql"] is False
                   and all(saved_6_6["checks"].values())
                   and saved_6_6["totals"] == current["totals"]
                   and saved_6_6["batches"] == current["batches"]
                   and saved_6_6["candidate_manifest_sha256"] == current["candidate_manifest_sha256"]
                   and saved_6_6["phase6_5_results_sha256"] == inputs.sha(handoff_bytes)
                   and saved_6_6["dataset_fingerprint_sha256"] == current["dataset_fingerprint_sha256"],
                   "Saved Phase 6.6 reconciliation differs from the rechecked dataset.")
    candidate_ref = saved_handoff["candidate_manifest"]
    candidate = json.loads(reconciliation.checked_bytes(root, candidate_ref))
    sources = {phase: linked_result(root, saved_handoff["prior_evidence"][phase])
               for phase in PHASES}
    scope = prepared[0]
    fingerprint = current["dataset_fingerprint_sha256"]
    inputs.require(candidate["scope_sha256"] == scope.sha256
                   and candidate["dataset_fingerprint_sha256"] == fingerprint
                   and len(candidate["batches"]) == current["totals"]["batches"]
                   and len(candidate["batches"]) == len(scope.months) * len(scope.ports),
                   "Candidate manifest does not match the reconciled snapshot.")
    for phase, evidence in sources.items():
        inputs.require(evidence["status"] == "complete"
                       and evidence["scope_sha256"] == scope.sha256
                       and evidence["dataset_fingerprint_sha256"] == fingerprint,
                       f"Phase {phase} did not approve this dataset snapshot.")
    inputs.require(sources["6.1"]["totals"]["failed_batches"] == 0
                   and sources["6.1"]["totals"]["verified_batches"] == len(candidate["batches"])
                   and sources["6.1"]["totals"]["files_read"] == 3 * len(candidate["batches"])
                   and sources["6.1"]["inputs_unchanged_during_check"]
                   and not sources["6.1"]["global_issues"],
                   "Input structure or completeness gate failed.")
    for phase in ("6.2", "6.3", "6.4"):
        evidence = sources[phase]
        inputs.require(evidence["quality_status"] == "pass"
                       and all(evidence["checks"].values()),
                       f"Phase {phase} quality gate failed.")
    values, duplicates = sources["6.3"], sources["6.4"]
    inputs.require(values["csv_matches"] is True
                   and values["totals"]["csv_mismatch_rows"] == 0
                   and duplicates["totals"]["conflicting_keys"] == 0
                   and duplicates["totals"]["conflicting_rows_rejected"] == 0,
                   "CSV or duplicate-conflict gate failed.")
    rule_ref = saved_handoff["quality_rule_artifact"]
    rules_data = reconciliation.checked_bytes(root, rule_ref)
    rules = [json.loads(line) for line in rules_data.splitlines()]
    statuses = Counter(rule["status"] for rule in rules)
    inputs.require(len(rules) == rule_ref["records"]
                   and len(rules) == len(candidate["batches"]) * len(handoff.RULES)
                   and statuses == Counter(saved_handoff["totals"]["rule_status_counts"])
                   and not statuses["fail"], "Unresolved quality-rule failure.")
    totals = current["totals"]
    inputs.require(totals["raw_rows"] == sources["6.1"]["totals"]["raw_rows"]
                   and totals["accepted_rows"] == candidate["candidate_rows"]
                   and totals["accepted_rows"] == duplicates["totals"]["accepted_rows"]
                   and totals["accepted_rows"] == duplicates["totals"]["observed_distinct_keys"]
                   and totals["accepted_rows"] > 0
                   and totals["rejected_rows"] == 0,
                   "Unresolved rejections, missing observations or mismatched final counts.")
    profiles = values["measure_profiles"]
    for name in ("GEN_VAL_MO", "VES_WGT_MO", "AIR_WGT_MO", "CNT_WGT_MO"):
        p = profiles[name]
        inputs.require(p["observed"] + p["missing"] == values["totals"]["value_passing_rows"]
                       and 0 <= p["zero"] <= p["observed"]
                       and (p["min"] is None or 0 <= p["min"] <= p["max"] < 10**20),
                       "Measure profile is inconsistent with validated rows.")
    coverage = duplicates["coverage"]
    observed = {"months": coverage["months_with_accepted_rows"],
                "ports": coverage["ports_with_accepted_rows"],
                "hs2_groups": coverage["hs2_groups_with_accepted_rows"],
                "countries": coverage["countries_with_accepted_rows"]}
    inputs.require(observed["months"] <= len(scope.months)
                   and observed["ports"] <= len(scope.ports)
                   and observed["hs2_groups"] <= len(scope.hs2_codes)
                   and observed["countries"] <= len(scope.country_codes)
                   and duplicates["totals"]["observed_distinct_keys"]
                   + duplicates["totals"]["unobserved_keys"] == scope.logical_combination_count,
                   "Observed code coverage exceeds the frozen scope.")
    checked_at = datetime.now(timezone.utc).isoformat()
    return {"phase": "6.7", "schema_version": 1, "policy_version": POLICY_VERSION,
            "status": "approved_for_phase7", "ready_for_mysql": True,
            "approved_at_utc": checked_at, "scope_sha256": scope.sha256,
            "dataset_fingerprint_sha256": fingerprint,
            "candidate_manifest": candidate_ref,
            "phase6_6_reconciliation": {"path": str(reconciliation.RESULTS),
                                        "sha256": inputs.sha(saved_6_6_bytes),
                                        "bytes": len(saved_6_6_bytes)},
            "prior_quality_results": {phase: {key: ref[key] for key in ("results_path", "results_sha256")}
                                      for phase, ref in saved_handoff["prior_evidence"].items()},
            "local_rule_evidence": rule_ref,
            "local_row_evidence": {phase: saved_handoff["prior_evidence"][phase]["row_artifact"]
                                   for phase in ("6.2", "6.3", "6.4")},
            "approved_batch_count": totals["batches"],
            "approved_row_count": totals["accepted_rows"],
            "row_outcomes": {key: totals[key] for key in ("raw_rows", "accepted_rows",
                                                        "excluded_rows", "rejected_rows", "warning_rows")},
            "quality_summary": {"failed_rules": statuses["fail"],
                                "warning_rules": statuses["warning"],
                                "passed_rules": statuses["pass"],
                                "csv_mismatch_rows": values["totals"]["csv_mismatch_rows"],
                                "duplicate_keys": duplicates["totals"]["duplicate_keys"],
                                "conflicting_keys": duplicates["totals"]["conflicting_keys"],
                                "observed_codes": observed,
                                "possible_business_keys": scope.logical_combination_count,
                                "observed_business_keys": duplicates["totals"]["observed_distinct_keys"],
                                "unobserved_business_keys": duplicates["totals"]["unobserved_keys"],
                                "accepted_key_occupancy_pct": duplicates["totals"]["accepted_key_coverage_pct"],
                                "measure_profiles": profiles,
                                "rejection_reasons": {"scope": sources["6.2"]["reason_counts"],
                                                      "values": values["reason_counts"]},
                                "warning_reasons": values["warning_counts"]},
            "http_calls": 0, "credentials_read": False, "mysql_accessed": False}


def report_markdown(approval):
    q, rows = approval["quality_summary"], approval["row_outcomes"]
    profiles = "\n".join(
        f"| {name} | {p['observed']:,} | {p['missing']:,} | {p['zero']:,} | "
        f"{p['min'] if p['min'] is not None else '—'} | {p['max'] if p['max'] is not None else '—'} |"
        for name, p in q["measure_profiles"].items())
    return f"""# Phase 6.7 final data-quality review

**Decision: GO for Phase 7 input loading.** At {approval['approved_at_utc']} (UTC),
the [approved input manifest](phase6_approved_input_manifest.json) bound the
verified Phase 6.5 candidate manifest and Phase 6.6 reconciliation by SHA-256.
The approved input is {approval['approved_batch_count']:,} month-port batches
with {approval['approved_row_count']:,} accepted rows. Phase 7 still must implement
and run the full MySQL loader and recheck every referenced file before writing.

## Completeness and final outcomes

| Check | Result |
| --- | ---: |
| Verified batches / source files | {approval['approved_batch_count']:,} / {approval['approved_batch_count'] * 3:,} |
| Raw source rows | {rows['raw_rows']:,} |
| Accepted / excluded / rejected | {rows['accepted_rows']:,} / {rows['excluded_rows']:,} / {rows['rejected_rows']:,} |
| Rows with warnings (not another outcome) | {rows['warning_rows']:,} |
| Passed / warning / failed rule results | {q['passed_rules']:,} / {q['warning_rules']:,} / {q['failed_rules']:,} |
| Processed CSV field mismatches | {q['csv_mismatch_rows']:,} |
| Duplicate / conflicting business keys | {q['duplicate_keys']:,} / {q['conflicting_keys']:,} |

Every batch reconciles: raw = accepted + excluded + rejected. Confirmed
aggregate and identical duplicate exclusions are tracked separately from
invalid rows. There are no unresolved rejected rows or failed quality rules.
Rejection reasons: `{json.dumps(q['rejection_reasons'], sort_keys=True)}`.
Warning reasons: `{json.dumps(q['warning_reasons'], sort_keys=True)}`.

## Completeness of observed codes and business keys

The frozen scope contains 84 months, 15 ports, 20 HS2 groups and 15 countries.
Observed accepted rows cover {q['observed_codes']['months']} months,
{q['observed_codes']['ports']} ports, {q['observed_codes']['hs2_groups']} HS2 groups
and {q['observed_codes']['countries']} countries. There are
{q['observed_business_keys']:,} observed keys of {q['possible_business_keys']:,}
possible frozen combinations ({q['accepted_key_occupancy_pct']:.2f}% occupancy).
The {q['unobserved_business_keys']:,} unobserved combinations are **missing
observations, not reported zeros**. Occupancy is not import-value coverage or
proof that every possible country/commodity combination traded.

## Value ranges, zeros and missingness

These source fields were validated as separate exact whole-number measures.
Import value is USD; vessel, air and containerized vessel weights are separate
kg fields. Zeros are reported values and are not counted as missing.

| Source field | Observed | Missing | Reported zeros | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
{profiles}

Missing optional weights remain NULL, while missing required import value is
rejected. No missing values were converted to zero. Containerized vessel weight
overlaps vessel weight and must not be added to it.

## Loading handoff

Phase 7 should read `phase6_approved_input_manifest.json`, verify its referenced
candidate manifest and reconciliation hashes, then verify each listed raw,
metadata and processed CSV file before loading. Keep the ignored local row and
rule JSONL evidence with the matching dataset snapshot; a Git clone alone lacks
the downloaded source files. Register the run and source files in MySQL first,
then map batch/path/checksum references to database IDs and persist rejection
and quality evidence with the same-run relationship enforced. The Phase 7 loader
must preserve NULL weights, exact integer values and one fact per business key.

Repeat this offline decision with `python -m pipeline.approve_quality`. It
recomputes reconciliation and checks the prior audit chain without changing
source files or accessing credentials, the Census API or MySQL.
"""


def run(*, root=ROOT):
    root = Path(root)
    prepared = handoff.prepare(root)
    current = reconciliation.audit(root, prepared=prepared)
    approval = evaluate(root, prepared, current)
    atomic_write(root / APPROVED, json_bytes(approval))
    atomic_write(root / REPORT, report_markdown(approval).encode())
    print(f"Phase 6.7 approved {approval['approved_row_count']:,} rows in "
          f"{approval['approved_batch_count']:,} batches; see {REPORT}.")
    return approval


def main():
    try:
        run()
    except (ValueError, OSError, TypeError, KeyError, json.JSONDecodeError):
        raise SystemExit("FAIL: Phase 6.7 approval stopped. No new approved input was published.") from None


if __name__ == "__main__":
    main()
