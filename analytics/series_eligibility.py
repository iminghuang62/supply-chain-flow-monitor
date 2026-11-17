"""Phase 9.4: training-only method eligibility and explicit sparse-series fallback.

Run: py -m analytics.series_eligibility
Writes a series eligibility table and report; never fits models or writes MySQL.
"""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import itertools
import json
from pathlib import Path

from analytics.explore_monthly_mart import csv_bytes, read_mart
from analytics.monthly_growth import previous_month
from pipeline.date_range import month_range
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT, load_frozen_scope


POLICY = Path("config/phase9_evaluation_policy_v1.json")
OUTPUT = Path("reports/generated/phase9/step_4")


def validate_policy(scope, policy):
    if policy["scope_version"] != scope.scope_version or policy["scope_sha256"] != scope.sha256:
        raise ValueError("Eligibility policy does not match the frozen scope.")
    training = month_range(policy["training_start"], policy["training_end"])
    holdout = month_range(policy["holdout_start"], policy["holdout_end"])
    if (training + holdout != list(scope.months)
            or previous_month(holdout[0], 1) != training[-1]):
        raise ValueError("Training and holdout must partition the frozen calendar chronologically.")
    if (policy["season_length_months"] != 12 or len(holdout) > 12
            or policy["minimum_consecutive_training_months"] < 24
            or policy["fallback_max_age_months_at_origin"] < 0
            or not 1 <= policy["minimum_observed_holdout_months_for_series_evaluation"] <= len(holdout)):
        raise ValueError("Unsupported season, history, staleness or evaluation-coverage policy.")
    expected = {"forecast_protocol": "fixed_origin_multi_step", "primary_candidate": "seasonal_naive_12",
                "fallback_candidate": "last_observed_naive", "no_recent_history_policy": "abstain",
                "missing_actual_policy": "exclude_missing_months_without_zero_imputation",
                "zero_actual_policy": "retain_as_observed"}
    if any(policy.get(k) != v for k, v in expected.items()):
        raise ValueError("Unsupported eligibility or missing-data behavior.")
    return training, holdout


def assess_series(observed, training, holdout, policy):
    """Method choice uses training presence only, never held-out values or scores."""
    train_seen = [month for month in training if observed.get(month) is not None]
    holdout_seen = [month for month in holdout if observed.get(month) is not None]
    tail = 0
    for month in reversed(training):
        if observed.get(month) is None:
            break
        tail += 1
    latest = train_seen[-1] if train_seen else None
    age = len(training) - 1 - training.index(latest) if latest else None
    primary = tail >= policy["minimum_consecutive_training_months"]
    recent = age is not None and age <= policy["fallback_max_age_months_at_origin"]
    if primary:
        method, reason = policy["primary_candidate"], "sufficient_consecutive_training_history"
    elif recent:
        method, reason = policy["fallback_candidate"], "short_or_gapped_training_with_recent_observation"
    else:
        method = "abstain"
        reason = "no_training_observations" if latest is None else "training_history_too_stale"
    enough_actuals = len(holdout_seen) >= policy["minimum_observed_holdout_months_for_series_evaluation"]
    eligible = method != "abstain" and enough_actuals
    return {
        "training_start": training[0], "training_end": training[-1],
        "training_calendar_months": len(training), "training_observed_months": len(train_seen),
        "training_missing_months": len(training) - len(train_seen),
        "training_missing_month_list": ";".join(m for m in training if observed.get(m) is None),
        "training_reported_zero_months": sum(observed.get(m) == 0 for m in training),
        "consecutive_observed_training_months_at_origin": tail,
        "latest_training_observation": latest, "latest_training_age_months": age,
        "seasonal_anchor_observed_months": sum(observed.get(previous_month(m, 12)) is not None for m in holdout),
        "primary_history_eligible": primary, "method_at_origin": method, "method_reason": reason,
        "holdout_start": holdout[0], "holdout_end": holdout[-1],
        "holdout_calendar_months": len(holdout), "holdout_observed_months": len(holdout_seen),
        "holdout_missing_months": len(holdout) - len(holdout_seen),
        "holdout_missing_month_list": ";".join(m for m in holdout if observed.get(m) is None),
        "heldout_actual_coverage_sufficient": enough_actuals,
        "series_evaluation_eligible": eligible,
        "evaluation_status": "eligible" if eligible else "abstain_no_recent_training" if method == "abstain"
            else "insufficient_observed_holdout_months",
        "potential_scoreable_observed_months": len(holdout_seen) if method != "abstain" else 0,
    }


def eligibility_rows(scope, source, policy):
    training, holdout = validate_policy(scope, policy)
    groups = {key: {} for key in itertools.product(scope.ports, scope.hs2_codes)}
    for row in source:
        key, month = (row["port_code"], row["hs2_code"]), row["period"]
        if key not in groups or month not in scope.months or month in groups[key]:
            raise ValueError("Duplicate or out-of-scope eligibility input.")
        value = row["import_value_usd"]
        if not isinstance(value, int) or value < 0:
            raise ValueError("Observed series values must be nonnegative integer USD amounts.")
        groups[key][month] = value
    return [{"port_code": port, "hs2_code": hs2,
             **assess_series(values, training, holdout, policy)} for (port, hs2), values in groups.items()]


def run():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    scope = load_frozen_scope()
    policy_bytes = (ROOT / POLICY).read_bytes()
    policy = json.loads(policy_bytes)
    validate_policy(scope, policy)
    source = read_mart(scope)
    snapshot = csv_bytes(source)
    rows = eligibility_rows(scope, source, policy)
    methods = dict(sorted(Counter(r["method_at_origin"] for r in rows).items()))
    evaluation = dict(sorted(Counter(r["evaluation_status"] for r in rows).items()))
    folder = ROOT / OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / "mart_snapshot.csv", snapshot)
    atomic_write(folder / "series_eligibility.csv", csv_bytes(rows))
    metadata = {"phase": "9.4", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "read_only": True, "source_table": "port_commodity_monthly", "target": "total_general_import_value",
                "scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                "policy_path": POLICY.as_posix(), "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
                "policy": policy, "input_csv_sha256": hashlib.sha256(snapshot).hexdigest(),
                "series": len(rows), "observed_rows": len(source), "method_counts": methods,
                "evaluation_status_counts": evaluation,
                "observed_training_rows": sum(r["training_observed_months"] for r in rows),
                "observed_holdout_rows": sum(r["holdout_observed_months"] for r in rows),
                "potential_scoreable_observed_holdout_rows": sum(r["potential_scoreable_observed_months"] for r in rows),
                "artifacts": [(OUTPUT / name).as_posix() for name in ("mart_snapshot.csv", "series_eligibility.csv")]}
    atomic_write(ROOT / "reports/phase9_4_eligibility_results.json", json_bytes(metadata))
    lines = ["# Phase 9.4: series eligibility and sparse-history fallback", "",
             "**Complete: explicit eligibility policy and per-series coverage audit. No forecasts were fitted or stored.**", "",
             "## Fixed policy", "",
             f"Policy: `{policy['policy_version']}` in [phase9_evaluation_policy_v1.json](../config/phase9_evaluation_policy_v1.json). "
             "These are transparent project design choices, not statistically proven guarantees or parameters selected by comparing holdout accuracy.", "",
             "| Rule | Decision |", "| --- | --- |",
             f"| Training history | {policy['training_start']} through {policy['training_end']} ({rows[0]['training_calendar_months']} calendar months) |",
             f"| Evaluation window | {policy['holdout_start']} through {policy['holdout_end']} ({rows[0]['holdout_calendar_months']} calendar months) |",
             "| Forecast protocol | One fixed origin at the end of training; no held-out actual becomes a predictor |",
             f"| Primary history requirement | At least {policy['minimum_consecutive_training_months']} consecutive observed months ending at the training cutoff, covering two full 12-month cycles |",
             f"| Fallback recency | Latest training observation at most {policy['fallback_max_age_months_at_origin']} calendar months before the cutoff |",
             f"| Per-series evaluation coverage | At least {policy['minimum_observed_holdout_months_for_series_evaluation']} observed holdout months |",
             "| Zero handling | Reported zero counts as observed; no positivity requirement |",
             "| Missing handling | Do not impute observations; evaluate only existing actual mart rows |", "",
             "With a 12-month fixed-origin horizon, every seasonal reference month is in the final training year. "
             "Two complete annual cycles are a conservative minimum-history rule for this baseline candidate, "
             "not a claim that seasonality has been established. The six-month evaluation-coverage minimum "
             "permits a sparse series to be summarized without requiring a complete year; its observation count "
             "must accompany later accuracy metrics.", "",
             "## Training-only method decision and fallback", "",
             "1. If the consecutive-history rule passes, assign `seasonal_naive_12` as the primary candidate. "
             "The planned baseline uses the same calendar month from the final training year; the full model "
             "and uncertainty specification belongs to 9.5.",
             "2. Otherwise, if a recent training observation exists, assign `last_observed_naive`: "
             "carry that one value across the fixed holdout horizon. For this cutoff, observations in "
             "October, November or December 2024 meet the recency rule. A zero latest value is valid.",
             "3. With no training observations, or only stale training history, assign `abstain`. "
             "Do not invent a zero prediction or borrow a different series.", "",
             "Method choice depends only on training availability, not holdout values, trends, seasonality "
             "screens, concentration, or forecast errors. Actual holdout coverage separately determines "
             "whether a series has enough observations for the planned per-series evaluation. "
             "A series with only one to five observed holdout months may still have predictions for those "
             "existing rows, but is not eligible for the headline per-series evaluation under this policy. "
             "Per-month scoreability and per-series evaluation eligibility are separate fields.", "",
             "## Eligibility results", "", "| Check | Result |", "| --- | ---: |",
             f"| Frozen port-HS2 series | {len(rows):,} |",
             f"| Primary seasonal candidate | {methods.get('seasonal_naive_12', 0):,} |",
             f"| Latest-observed fallback | {methods.get('last_observed_naive', 0):,} |",
             f"| Abstain for absent or stale history | {methods.get('abstain', 0):,} |",
             f"| Eligible for per-series evaluation | {evaluation.get('eligible', 0):,} |",
             f"| Insufficient observed holdout coverage | {evaluation.get('insufficient_observed_holdout_months', 0):,} |",
             f"| Observed training rows | {metadata['observed_training_rows']:,} |",
             f"| Observed holdout rows | {metadata['observed_holdout_rows']:,} |",
             f"| Potential scoreable observed holdout rows | {metadata['potential_scoreable_observed_holdout_rows']:,} |", "",
             "Eligibility does not imply that the baseline will be accurate, that intervals will be calibrated, "
             "or that anomalies have been identified. Those require the later model, evaluation and scoring steps.", "",
             "## Leakage and interpretation limits", "",
             "The 2019-2023 period used to select the frozen population is separate from this training/evaluation "
             "split. Membership stays fixed across both windows. Forecast inputs, scale estimates, residual "
             "calibration and thresholds must use training data only in subsequent steps. The eligibility "
             "function is tested to keep the method decision unchanged when holdout values or presence change; "
             "only evaluation coverage may change when held-out rows are absent.", "",
             "Phase 9.1 already explored the full dataset, including 2025. This is therefore a chronological "
             "backtest on an explored dataset, not an untouched prospective test. The policy is fixed before "
             "computing forecast accuracy; later held-out results must not be used to retune it or select "
             "thresholds. This step defines the split for eligibility; the full prediction/input lineage "
             "audit remains step 9.6.", "",
             "## Outputs and reproduction", "",
             "- [Series eligibility table](generated/phase9/step_4/series_eligibility.csv): training coverage, "
             "consecutive history, recency, seasonal anchors, selected method, reason and holdout coverage.",
             "- [Input snapshot](generated/phase9/step_4/mart_snapshot.csv) and "
             "[run metadata](phase9_4_eligibility_results.json), including the policy, scope and input hashes.", "",
             "From the project directory in PowerShell:", "", "```powershell",
             "py -m analytics.series_eligibility",
             "py -m unittest discover -s tests -p test_series_eligibility.py -v", "```", "",
             f"Policy SHA-256: `{metadata['policy_sha256']}`. "
             f"Input snapshot SHA-256: `{metadata['input_csv_sha256']}`. "
             "No database rows changed. Package `reports/generated/phase9/step_4/` with this report when sharing results. "
             "The next task is 9.5: formal baseline and uncertainty specification.", ""]
    atomic_write(ROOT / "reports/phase9_4_eligibility_report.md", "\n".join(lines).encode("utf-8"))
    print(f"Phase 9.4 complete: {len(rows)} series; {methods.get('seasonal_naive_12', 0)} primary, "
          f"{methods.get('last_observed_naive', 0)} fallback, {methods.get('abstain', 0)} abstain; "
          f"{evaluation.get('eligible', 0)} evaluation eligible.")
    print("Results: reports/phase9_4_eligibility_report.md and reports/generated/phase9/step_4/series_eligibility.csv")
    return metadata


if __name__ == "__main__":
    run()
