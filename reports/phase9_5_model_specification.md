# Phase 9.5: transparent forecasting baseline specification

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
