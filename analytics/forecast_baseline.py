"""Phase 9.5: transparent seasonal-naive baseline and training-only error bands.

Run: py -m analytics.forecast_baseline
The command validates and documents the specification; it reads no database.
Pure prediction functions are used by the later chronological evaluation step.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_EVEN, localcontext
import hashlib
import json
from pathlib import Path

from analytics.monthly_growth import previous_month
from analytics.series_eligibility import POLICY, assess_series, validate_policy
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT, load_frozen_scope


SPECIFICATION = Path("config/phase9_baseline_model_v1.json")


def validate_specification(spec, policy):
    expected = {
        "target": "total_general_import_value", "target_unit": "USD",
        "primary_method": policy["primary_candidate"], "fallback_method": policy["fallback_candidate"],
        "reference_method": "last_observed_naive", "season_length_months": 12,
        "forecast_protocol": "fixed_origin_multi_step",
        "interval_method": "symmetric_empirical_absolute_error_band",
        "interval_empirical_quantile": "0.90", "interval_quantile_rule": "nearest_rank_ceiling_q_times_n",
        "minimum_calibration_pairs": 12, "primary_calibration_lag_months": 12,
        "fallback_calibration_lag": "horizon_plus_training_anchor_age",
        "missing_calibration_policy": "exact_calendar_observed_pairs_only",
        "insufficient_calibration_policy": "both_bounds_null_keep_point_prediction",
        "lower_bound_floor_usd": 0, "output_decimal_places": 2,
        "output_rounding": "ROUND_HALF_EVEN",
        "revision_policy": "model_version_includes_training_and_configuration_hashes",
    }
    if any(spec.get(k) != value for k, value in expected.items()):
        raise ValueError("Baseline specification conflicts with supported formulas or eligibility policy.")
    for key in ("primary_model_version_prefix", "fallback_model_version_prefix", "reference_model_version_prefix"):
        if not isinstance(spec.get(key), str) or not 1 <= len(spec[key]) <= 50:
            raise ValueError("Model-version prefix is missing or too long.")
    if len({spec[k] for k in ("primary_model_version_prefix", "fallback_model_version_prefix", "reference_model_version_prefix")}) != 3:
        raise ValueError("Primary, fallback and reference model prefixes must be distinct.")


def load_specification(scope):
    policy_bytes = (ROOT / POLICY).read_bytes()
    spec_bytes = (ROOT / SPECIFICATION).read_bytes()
    policy, spec = json.loads(policy_bytes), json.loads(spec_bytes)
    validate_policy(scope, policy)
    if spec["evaluation_policy_path"] != POLICY.as_posix() or spec["evaluation_policy_sha256"] != hashlib.sha256(policy_bytes).hexdigest():
        raise ValueError("The model specification's recorded evaluation-policy checksum differs.")
    validate_specification(spec, policy)
    return policy, spec, policy_bytes, spec_bytes


def training_absolute_errors(training_values, lag):
    """Only exact-calendar pairs from the supplied training observations."""
    return [abs(value - training_values[base]) for period, value in sorted(training_values.items())
            if (base := previous_month(period, lag)) in training_values]


def empirical_quantile(values, quantile):
    if not values:
        raise ValueError("Cannot calculate a quantile without calibration errors.")
    rank = int((Decimal(quantile) * len(values)).to_integral_value(rounding=ROUND_CEILING))
    if not 1 <= rank <= len(values):
        raise ValueError("Empirical quantile must lie in (0, 1].")
    return sorted(values)[rank - 1]


def money(value):
    with localcontext() as context:
        context.prec = 65
        result = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    if not 0 <= result < Decimal(10) ** 22:
        raise ValueError("Prediction or bound does not fit nonnegative DECIMAL(24,2).")
    return result


def forecast_from_training(training_values, target_month, policy, spec, *, reference=False):
    """Predict one fixed-origin target, with no held-out actual-value argument.

    Training values are an observed-month -> integer USD mapping. Missing
    observations are omitted. Reject all keys outside the training window.
    """
    from pipeline.date_range import month_range

    training = month_range(policy["training_start"], policy["training_end"])
    holdout = month_range(policy["holdout_start"], policy["holdout_end"])
    if target_month not in holdout:
        raise ValueError("Target must be within the configured fixed-origin holdout horizon.")
    if any(month not in training for month in training_values):
        raise ValueError("Predictors contain a month outside training; held-out values are forbidden.")
    if any(not isinstance(v, int) or v < 0 for v in training_values.values()):
        raise ValueError("Training observations must be nonnegative integer USD values.")
    validate_specification(spec, policy)
    eligibility = assess_series(training_values, training, holdout, policy)
    method = eligibility["method_at_origin"]
    if reference and method != "abstain":
        method = "last_observed_naive"
    result = {"target_month": target_month, "forecast_origin": training[-1],
              "horizon_months": holdout.index(target_month) + 1, "method": method,
              "model_version_prefix": None, "reference_period": None,
              "predicted_value": None, "prediction_lower_bound": None, "prediction_upper_bound": None,
              "calibration_lag_months": None, "calibration_pair_count": 0,
              "empirical_absolute_error_quantile_usd": None, "interval_status": "abstain"}
    if method == "abstain":
        return result
    if method == "seasonal_naive_12":
        anchor = previous_month(target_month, 12)
        lag = spec["primary_calibration_lag_months"]
        prefix = spec["primary_model_version_prefix"]
    else:
        anchor = eligibility["latest_training_observation"]
        lag = result["horizon_months"] + eligibility["latest_training_age_months"]
        prefix = spec["reference_model_version_prefix"] if reference else spec["fallback_model_version_prefix"]
    point = training_values[anchor]
    errors = training_absolute_errors(training_values, lag)
    result.update({"model_version_prefix": prefix, "reference_period": anchor,
                   "predicted_value": money(point), "calibration_lag_months": lag,
                   "calibration_pair_count": len(errors), "interval_status": "insufficient_training_pairs"})
    if len(errors) >= spec["minimum_calibration_pairs"]:
        width = empirical_quantile(errors, spec["interval_empirical_quantile"])
        result.update({"empirical_absolute_error_quantile_usd": width,
                       "prediction_lower_bound": money(max(0, point - width)),
                       "prediction_upper_bound": money(point + width), "interval_status": "available"})
    return result


def run():
    scope = load_frozen_scope()
    policy, spec, policy_bytes, spec_bytes = load_specification(scope)
    metadata = {"phase": "9.5", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "database_access": False, "forecasts_written": 0, "scope_sha256": scope.sha256,
                "policy_path": POLICY.as_posix(), "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
                "specification_path": SPECIFICATION.as_posix(), "specification_sha256": hashlib.sha256(spec_bytes).hexdigest(),
                "specification": spec}
    atomic_write(ROOT / "reports/phase9_5_model_results.json", json_bytes(metadata))
    report = """# Phase 9.5: transparent forecasting baseline specification

**Complete: versioned model specification, training-only prediction functions and method tests.**
This step does not read the database, run a held-out accuracy comparison or write forecasts.

## Target, calendar and eligibility

The target is monthly `port_commodity_monthly.total_general_import_value`, in USD,
separately for every frozen port-HS2 series. Forecasts use one origin, December
2024, to predict January-December 2025. Training observations are January 2019
through December 2024. All season lengths and gaps refer to calendar months.
The model does not use weights, country concentration, future growth rates,
full-window EDA flags or observations from other series as predictors.

The [9.4 eligibility policy](../config/phase9_evaluation_policy_v1.json) requires
24 consecutive observed training months ending at the cutoff for the seasonal
candidate. Reported zero is observed; missing values are omitted, never filled
with zero. The [eligibility report](phase9_4_eligibility_report.md) found all 300
series eligible. The history rule is a project choice, not evidence that the
baseline will outperform a simpler reference.

## Point forecast and fallback

Primary method: **seasonal naive, season length 12**.

```text
predicted_value[t] = observed_value[t - 12 calendar months]
```

For example, January 2025 uses January 2024; December 2025 uses December 2024.
No 2025 actual enters any 2025 prediction. No trend coefficient is estimated and
no parameter is selected using held-out accuracy.

If seasonal history is short or gapped, use **last-observed naive** only when
the latest observation is in October, November or December 2024. Carry that
single value across the full holdout horizon. It may legitimately be zero.
With no observation or only older history, abstain. Do not create a zero
forecast to replace an abstention.

The **simple naive reference** for the later comparison also carries the latest
eligible training observation across the horizon, including for series that
qualify for the seasonal method. It uses the same fixed origin and observed
evaluation months. On fallback series the main and reference point forecasts
will coincide; do not present those as independent competing methods.

## Prediction bounds

Bounds are symmetric **empirical training-error bands**, using the nearest-rank
90th percentile of absolute historical prediction errors. For seasonal forecasts:

```text
training_error[s] = training_value[s] - training_value[s - 12 months]
absolute_errors = abs(training_error[s]) for exact observed training pairs
n = number of pairs
q90 = sorted(absolute_errors)[ceil(0.90 * n) - 1]
lower[t] = max(0, predicted_value[t] - q90)
upper[t] = predicted_value[t] + q90
```

All calibration observations must be in training. With 72 complete training
months, there are 60 seasonal pairs per series. The same per-series seasonal
band width applies to horizons 1-12; no horizon beyond 12 is supported by this
specification. Pooling errors across training months is a transparent simplifying
assumption, not a guarantee of constant variance or stable error behavior.

For the last-observed fallback or reference, let `h` be months after the origin
and `a` be the age of its latest training observation at the origin. Calibrate
against exact-calendar training differences at lag `h + a`, rather than using
one-month errors for every horizon. Missing pairs are skipped without closing
calendar gaps. This accounts for an October or November anchor being older than
the origin month.

Require at least **12 observed calibration pairs**. Otherwise keep the point
forecast and set **both bounds to NULL**, recording the insufficient-pairs
reason. With enough pairs and zero historical errors, a zero-width band is
allowed. No arbitrary width is added. Values are rounded half-even to two
decimal USD places to match `DECIMAL(24,2)`; an overflow stops processing rather
than silently clipping an upper bound.

The 90th percentile is an empirical error-band rule. These are not confidence
intervals for a mean, not conformal intervals with a coverage guarantee, and not
proof of 90% future coverage. Historical errors overlap and behavior can shift.
Lower-bound clipping at zero can also affect coverage. Actual held-out coverage
and interval availability must be reported later; do not retune the width on
2025 results to achieve a preferred score. An observation outside this band is
not automatically a stored anomaly; residual scaling and anomaly thresholds
are separate steps 9.9-9.10.

## Leakage prevention and evaluation contract

`forecast_from_training` accepts only a mapping of observed training months and
USD values. It rejects any key outside the training window and has no argument
for the held-out target's actual value. It predicts any configured target month
independently of whether an actual later exists. The later evaluation/export
step must attach only existing held-out mart rows and leave absent actuals
missing; it must not manufacture future summary rows to satisfy foreign keys.

Step 9.6 must record the prediction origin, reference month and summary IDs,
training snapshot, calibration pair counts, method and model version. Step 9.7
must compare the two point forecasts on identical observed eligible months with
MAE and RMSE in USD. Percentage errors with a zero actual are undefined; do not
drop observed zeros from dollar-error metrics. Interval availability and
empirical coverage must accompany point accuracy. Do not assume that a seasonal
baseline beats last-observed naive before measuring it.

The dataset, including 2025, was explored in 9.1. This remains a chronological
backtest on an explored dataset, not an untouched prospective test. The method
and error-band rule are specified before computing their holdout performance.

## Versioning, persistence and auditability

The [JSON model specification](../config/phase9_baseline_model_v1.json) pins the
evaluation-policy checksum. [Run metadata](phase9_5_model_results.json) records
the model specification, policy and frozen-scope hashes. A change to any rule
requires a new specification/model version and retained prior evidence.

For later persistence, construct a model version from the method prefix plus
the training-data, model-specification and evaluation-policy hash identifiers:

```text
<method-prefix>-<training-sha256-first12>-<spec-sha256-first8>-<policy-sha256-first8>
```

Method prefixes are `sn12-emp90-v1`, `lastobs-emp90-v1`, and
`lastobs-reference-v1`. The training hash must cover the frozen-scope hash,
training dates and canonically ordered `(port, HS2, month, summary_id, USD value)`
training rows. It must not depend on held-out actual values. Retain the complete
hashes and configuration in run metadata; shortened identifiers are only labels.
The result fits `flow_forecasts.model_version` (100 characters).

Step 9.8 will store forecasts only for existing observed held-out `summary_id`
values, with prediction, paired bounds or paired NULLs, model version and UTC
`scored_at`. A revised training snapshot must receive a distinct model version.
The actual value snapshot and signed residual will be preserved in
`flow_anomalies` in subsequent scoring steps. Stable summary IDs alone do not
preserve historical actual values after a source revision.

## Implementation and verification

- [Prediction and interval functions](../analytics/forecast_baseline.py).
- [Method tests](../tests/test_forecast_baseline.py): seasonal calendar anchors,
  rejection of held-out inputs, missing-pair handling, fallback and abstention,
  calibration sample requirements, empirical quantile definition, zero-width
  bands, lower-bound clipping and schema precision.

From the project directory in PowerShell:

```powershell
py -m analytics.forecast_baseline
py -m unittest discover -s tests -p test_forecast_baseline.py -v
```

These commands validate/document the specification and test synthetic series.
No database rows change. The next task is 9.6: produce the chronological forecast
and input-lineage audit using the specified method.
"""
    atomic_write(ROOT / "reports/phase9_5_model_specification.md", report.encode("utf-8"))
    print("Phase 9.5 complete: seasonal-naive-12 baseline, recent-observation fallback and empirical error bands specified.")
    print("Specification: reports/phase9_5_model_specification.md; no database access or forecast writes.")
    return metadata


if __name__ == "__main__":
    run()
