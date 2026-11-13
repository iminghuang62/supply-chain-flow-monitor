"""Phase 9.6: fixed-origin forecasts, observed targets and training lineage."""

from collections import defaultdict
import json

from analytics.explore_monthly_mart import csv_bytes, read_mart
from analytics.forecast_baseline import load_specification, forecast_from_training
from analytics.monthly_growth import previous_month
from analytics.phase9_common import complete, digest, immutable, serializable
from analytics.series_eligibility import eligibility_rows
from pipeline.extract_mvp import json_bytes
from pipeline.scope import ROOT, load_frozen_scope


SCORING_POLICY = "config/phase9_anomaly_policy_v1.json"


def prepare(scope, source, policy, spec, policy_hash, spec_hash):
    eligibility = eligibility_rows(scope, source, policy)
    eligible = {(r["port_code"], r["hs2_code"]): r for r in eligibility}
    training_rows = sorted([r for r in source if r["period"] <= policy["training_end"]],
                           key=lambda r: (r["port_code"], r["hs2_code"], r["period"]))
    training_payload = {"scope_sha256": scope.sha256, "training_start": policy["training_start"],
                        "training_end": policy["training_end"], "rows": [
                            [r["port_code"], r["hs2_code"], r["period"], r["summary_id"], r["import_value_usd"]]
                            for r in training_rows]}
    training_hash = digest(json_bytes(training_payload))
    series = defaultdict(dict)
    for row in training_rows:
        series[(row["port_code"], row["hs2_code"])][row["period"]] = row
    pairs, calibration, unforecastable = [], {}, []
    for row in sorted(source, key=lambda r: (r["port_code"], r["hs2_code"], r["period"])):
        if not policy["holdout_start"] <= row["period"] <= policy["holdout_end"]:
            continue
        key = (row["port_code"], row["hs2_code"])
        train = series[key]
        values = {m: r["import_value_usd"] for m, r in train.items()}
        predictions = [forecast_from_training(values, row["period"], policy, spec, reference=reference)
                       for reference in (False, True)]
        if predictions[0]["method"] == "abstain":
            unforecastable.append({"summary_id": row["summary_id"], "port_code": key[0], "hs2_code": key[1],
                                   "period": row["period"], "reason": eligible[key]["method_reason"]})
            continue
        result = {"summary_id": row["summary_id"], "port_code": key[0], "hs2_code": key[1],
                  "period": row["period"], "actual_value_snapshot": row["import_value_usd"],
                  "series_evaluation_eligible": eligible[key]["series_evaluation_eligible"],
                  "training_sha256": training_hash}
        for name, pred in zip(("main", "reference"), predictions):
            anchor = train[pred["reference_period"]]
            lag = pred["calibration_lag_months"]
            calibration_key = f"{key[0]}_{key[1]}_lag{lag}"
            if calibration_key not in calibration:
                errors = []
                for month, target in sorted(train.items()):
                    base_month = previous_month(month, lag)
                    if base_month in train:
                        base = train[base_month]
                        errors.append({"target_period": month, "target_summary_id": target["summary_id"],
                                       "base_period": base_month, "base_summary_id": base["summary_id"],
                                       "target_value_usd": target["import_value_usd"], "base_value_usd": base["import_value_usd"],
                                       "absolute_error_usd": abs(target["import_value_usd"] - base["import_value_usd"])})
                calibration[calibration_key] = errors
            errors = calibration[calibration_key]
            if (pred["reference_period"] > policy["training_end"]
                    or any(e["target_period"] > policy["training_end"] or e["base_period"] > policy["training_end"] for e in errors)
                    or len(errors) != pred["calibration_pair_count"]):
                raise ValueError("Forecast or calibration lineage crossed the training cutoff.")
            version = f"{pred['model_version_prefix']}-{training_hash[:12]}-{spec_hash[:8]}-{policy_hash[:8]}"
            if len(version) > 100:
                raise ValueError("Model version exceeds the database field.")
            result[name] = {**serializable(pred), "model_version": version,
                            "reference_summary_id": anchor["summary_id"],
                            "reference_value_usd": anchor["import_value_usd"],
                            "calibration_key": calibration_key, "calibration_sha256": digest(json_bytes(errors))}
        pairs.append(result)
    if not pairs:
        raise ValueError("No observed held-out rows have usable training history.")
    return training_rows, training_hash, pairs, calibration, unforecastable


def run():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    scope = load_frozen_scope()
    policy, spec, policy_bytes, spec_bytes = load_specification(scope)
    source = read_mart(scope)
    policy_hash, spec_hash = digest(policy_bytes), digest(spec_bytes)
    training, training_hash, pairs, calibration, abstentions = prepare(scope, source, policy, spec, policy_hash, spec_hash)
    scoring_bytes = (ROOT / SCORING_POLICY).read_bytes()
    # Freeze scoring policy before evaluating forecast accuracy or held-out scores.
    code_paths = ["analytics/chronological_forecasts.py", "analytics/forecast_baseline.py", "analytics/series_eligibility.py"]
    code = {name: digest((ROOT / name).read_bytes()) for name in code_paths}
    artifacts = {"mart_snapshot.csv": csv_bytes(source), "training_snapshot.csv": csv_bytes(training),
                 "forecast_pairs.json": json_bytes(pairs), "calibration_pairs.json": json_bytes(calibration),
                 "abstentions.json": json_bytes(abstentions), "evaluation_policy.json": policy_bytes,
                 "model_specification.json": spec_bytes, "anomaly_policy.json": scoring_bytes}
    flat = []
    for row in pairs:
        flat.append({**{k: v for k, v in row.items() if k not in ("main", "reference")},
                     **{f"{name}_{k}": v for name in ("main", "reference") for k, v in row[name].items()}})
    artifacts["forecast_pairs.csv"] = csv_bytes(flat)
    artifact_hashes = {name: digest(content) for name, content in artifacts.items()}
    identity = {"scope_sha256": scope.sha256, "artifact_sha256": artifact_hashes, "implementation_sha256": code}
    run_id = digest(json_bytes(identity))[:24]
    folder = ROOT / "reports/generated/phase9/runs" / run_id
    manifest = {"run_id": run_id, **identity, "training_sha256": training_hash,
                "policy_sha256": policy_hash, "specification_sha256": spec_hash,
                "anomaly_policy_sha256": digest(scoring_bytes), "policy": policy,
                "series": len(scope.ports) * len(scope.hs2_codes), "training_rows": len(training),
                "observed_holdout_rows": sum(policy["holdout_start"] <= r["period"] <= policy["holdout_end"] for r in source),
                "forecast_pairs": len(pairs), "abstentions": len(abstentions), "leakage_checks_pass": True}
    for name, content in artifacts.items():
        immutable(folder / name, content)
    immutable(folder / "manifest.json", json_bytes(manifest))
    body = f"""**PASS:** {len(pairs):,} main/reference forecast pairs for existing observed held-out summaries.

- History: {policy['training_start']} through {policy['training_end']}, {len(training):,} observed rows.
- Targets: {policy['holdout_start']} through {policy['holdout_end']}; {manifest['observed_holdout_rows']:,} observed actuals; {len(abstentions)} abstentions.
- Every forecast anchor and every calibration pair ends at or before the training cutoff.
- All predictors are passed as training-only mappings; main and reference forecasts share the same fixed origin.
- Missing held-out months produce no fake zero actual, summary or persistence candidate.
- Full training rows, anchor summary IDs, calibration pairs, actual snapshots and configuration hashes are retained in the immutable [run directory](generated/phase9/runs/{run_id}/).
- The model version depends on training and model/policy hashes, not on held-out actual values. Revising held-out values cannot change predictions.
- The anomaly policy was frozen here before evaluating held-out accuracy or scores; its heuristic thresholds are not fitted to 2025 outcomes.

Training SHA-256: `{training_hash}`. Run: `{run_id}`.

This is a chronological backtest of an already explored dataset, not an untouched prospective test. No database writes were made. Accuracy comparison is step 9.7.

Reproduce: `py -m analytics.chronological_forecasts`.
"""
    result = complete(6, "chronological", "chronological split and leakage audit", body,
                      {**manifest, "run_directory": folder.relative_to(ROOT).as_posix(),
                       "manifest_sha256": digest(json_bytes(manifest)), "database_writes": 0})
    print(f"Phase 9.6 PASS: {len(pairs):,} observed forecast pairs; training-only anchors and calibration; run {run_id}.")
    return result


if __name__ == "__main__":
    run()
