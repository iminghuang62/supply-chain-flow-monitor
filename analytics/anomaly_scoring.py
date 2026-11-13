"""Phase 9.9: signed residuals scaled by training-only absolute errors."""

from decimal import Decimal, localcontext
import json

from analytics.explore_monthly_mart import csv_bytes
from analytics.phase9_common import complete, digest, immutable, load_run, serializable
from pipeline.extract_mvp import json_bytes


def validate_anomaly_policy(policy):
    expected = {"residual": "actual_value_snapshot_minus_predicted_value",
                "scale": "mean_absolute_training_error_at_forecast_calibration_lag",
                "minimum_training_pairs": 12, "scale_floor_usd": "1.00", "scale_decimal_places": 12,
                "score": "signed_residual_divided_by_training_scale", "score_decimal_places": 12,
                "high_threshold_inclusive": "3.0", "low_threshold_inclusive": "-3.0",
                "ranking": "absolute_score_descending",
                "insufficient_scale_policy": "no_anomaly_row_record_unscored_reason",
                "revision_policy": "never_overwrite_conflicting_historical_scores"}
    if any(policy.get(k) != v for k, v in expected.items()):
        raise ValueError("Anomaly policy differs from the supported prespecified formulas.")


def score_observation(actual, predicted, absolute_training_errors, policy):
    validate_anomaly_policy(policy)
    if actual < 0 or Decimal(actual) != int(actual) or Decimal(predicted) < 0:
        raise ValueError("Actual and predicted USD values are invalid.")
    if any(e < 0 for e in absolute_training_errors):
        raise ValueError("Absolute training errors cannot be negative.")
    with localcontext() as context:
        context.prec = 65
        residual = (Decimal(actual) - Decimal(predicted)).quantize(Decimal("0.01"))
        if abs(residual) >= Decimal(10) ** 22:
            raise ValueError("Residual exceeds DECIMAL(24,2).")
        result = {"actual_value_snapshot": int(actual), "predicted_value": str(predicted),
                  "residual": str(residual), "training_pair_count": len(absolute_training_errors),
                  "training_scale_usd": None, "signed_score": None, "ranking_abs_score": None,
                  "score_status": "insufficient_training_pairs"}
        if len(absolute_training_errors) < policy["minimum_training_pairs"]:
            return result
        mean_error = sum(Decimal(e) for e in absolute_training_errors) / len(absolute_training_errors)
        scale = max(mean_error, Decimal(policy["scale_floor_usd"])).quantize(Decimal("0.000000000001"))
        score = (residual / scale).quantize(Decimal("0.000000000001"))
        result.update({"training_scale_usd": str(scale), "signed_score": str(score),
                       "ranking_abs_score": str(abs(score)), "score_status": "scored"})
        return result


def classify_score(score, policy):
    value = Decimal(score)
    direction = ("high" if value >= Decimal(policy["high_threshold_inclusive"]) else
                 "low" if value <= Decimal(policy["low_threshold_inclusive"]) else "normal")
    return {"direction": direction, "is_anomaly": direction != "normal"}


def calculate(pairs, calibration, policy):
    scores = []
    for row in pairs:
        model = row["main"]
        errors = calibration[model["calibration_key"]]
        if digest(json_bytes(errors)) != model["calibration_sha256"]:
            raise ValueError("Calibration trace does not match this prediction.")
        score = score_observation(row["actual_value_snapshot"], model["predicted_value"],
                                  [e["absolute_error_usd"] for e in errors], policy)
        scores.append({"summary_id": row["summary_id"], "port_code": row["port_code"],
                       "hs2_code": row["hs2_code"], "period": row["period"],
                       "model_version": model["model_version"], "calibration_key": model["calibration_key"],
                       "calibration_sha256": model["calibration_sha256"], **score})
    return scores


def run():
    folder, manifest, pairs = load_run()
    policy = json.loads((folder / "anomaly_policy.json").read_bytes())
    calibration = json.loads((folder / "calibration_pairs.json").read_bytes())
    scores = calculate(pairs, calibration, policy)
    immutable(folder / "scores.json", json_bytes(scores))
    immutable(folder / "scores.csv", csv_bytes(scores))
    scored = sum(r["score_status"] == "scored" for r in scores)
    body = f"""**PASS:** {scored:,} signed residual scores calculated; {len(scores) - scored} unscored for insufficient training pairs.

```text
residual = actual_value_snapshot - predicted_value
training_scale = max(mean(abs(training forecast errors)), USD 1)
signed_score = residual / training_scale
ranking_score = abs(signed_score)
```

Historical errors use the exact calibration lag and observed training pairs recorded for each forecast. The seasonal baseline uses 12-month errors; a last-observed fallback uses its horizon plus anchor age. At least 12 training pairs are required. Both scale and signed score are rounded half-even to 12 decimal places. The residual is exact to cents; the actual remains an integer USD snapshot.

Dividing USD residuals by a series-specific USD error scale makes scores dimensionless and comparable in units of typical training error. This is **not a Gaussian z-score, probability, p-value or guarantee of an equal false-alarm rate**. The USD 1 floor avoids division by zero on perfectly constant training data; small historical scales can still produce very large scores. Large training changes can inflate scale and hide later changes. The training scale is not fitted to held-out errors.

Policy `{policy['policy_version']}` was frozen before evaluation in step 9.6. All input and calibration hashes are verified. `scores.json` and `scores.csv` are immutable run artifacts. No anomaly database rows were written in this step; threshold classification and persistence are step 9.10.

Run `{manifest['run_id']}`. Reproduce: `py -m analytics.anomaly_scoring`.
"""
    result = complete(9, "scoring", "signed residual and comparable anomaly score", body,
                      {"run_id": manifest["run_id"], "scored": scored, "unscored": len(scores) - scored,
                       "anomaly_policy_sha256": manifest["anomaly_policy_sha256"],
                       "scores_sha256": digest(json_bytes(scores)), "database_writes": 0}, folder=folder)
    print(f"Phase 9.9 PASS: {scored:,} signed residual scores; training-only scales.")
    return result


if __name__ == "__main__":
    run()
