# Phase 9.4: series eligibility and sparse-history fallback

**Complete: explicit eligibility policy and per-series coverage audit. No forecasts were fitted or stored.**

## Fixed policy

Policy: `phase9-evaluation-v1` in [phase9_evaluation_policy_v1.json](../config/phase9_evaluation_policy_v1.json). These are transparent project design choices, not statistically proven guarantees or parameters selected by comparing holdout accuracy.

| Rule | Decision |
| --- | --- |
| Training history | 2019-01 through 2024-12 (72 calendar months) |
| Evaluation window | 2025-01 through 2025-12 (12 calendar months) |
| Forecast protocol | One fixed origin at the end of training; no held-out actual becomes a predictor |
| Primary history requirement | At least 24 consecutive observed months ending at the training cutoff, covering two full 12-month cycles |
| Fallback recency | Latest training observation at most 2 calendar months before the cutoff |
| Per-series evaluation coverage | At least 6 observed holdout months |
| Zero handling | Reported zero counts as observed; no positivity requirement |
| Missing handling | Do not impute observations; evaluate only existing actual mart rows |

With a 12-month fixed-origin horizon, every seasonal reference month is in the final training year. Two complete annual cycles are a conservative minimum-history rule for this baseline candidate, not a claim that seasonality has been established. The six-month evaluation-coverage minimum permits a sparse series to be summarized without requiring a complete year; its observation count must accompany later accuracy metrics.

## Training-only method decision and fallback

1. If the consecutive-history rule passes, assign `seasonal_naive_12` as the primary candidate. The planned baseline uses the same calendar month from the final training year; the full model and uncertainty specification belongs to 9.5.
2. Otherwise, if a recent training observation exists, assign `last_observed_naive`: carry that one value across the fixed holdout horizon. For this cutoff, observations in October, November or December 2024 meet the recency rule. A zero latest value is valid.
3. With no training observations, or only stale training history, assign `abstain`. Do not invent a zero prediction or borrow a different series.

Method choice depends only on training availability, not holdout values, trends, seasonality screens, concentration, or forecast errors. Actual holdout coverage separately determines whether a series has enough observations for the planned per-series evaluation. A series with only one to five observed holdout months may still have predictions for those existing rows, but is not eligible for the headline per-series evaluation under this policy. Per-month scoreability and per-series evaluation eligibility are separate fields.

## Eligibility results

| Check | Result |
| --- | ---: |
| Frozen port-HS2 series | 300 |
| Primary seasonal candidate | 300 |
| Latest-observed fallback | 0 |
| Abstain for absent or stale history | 0 |
| Eligible for per-series evaluation | 300 |
| Insufficient observed holdout coverage | 0 |
| Observed training rows | 21,600 |
| Observed holdout rows | 3,600 |
| Potential scoreable observed holdout rows | 3,600 |

Eligibility does not imply that the baseline will be accurate, that intervals will be calibrated, or that anomalies have been identified. Those require the later model, evaluation and scoring steps.

## Leakage and interpretation limits

The 2019-2023 period used to select the frozen population is separate from this training/evaluation split. Membership stays fixed across both windows. Forecast inputs, scale estimates, residual calibration and thresholds must use training data only in subsequent steps. The eligibility function is tested to keep the method decision unchanged when holdout values or presence change; only evaluation coverage may change when held-out rows are absent.

Phase 9.1 already explored the full dataset, including 2025. This is therefore a chronological backtest on an explored dataset, not an untouched prospective test. The policy is fixed before computing forecast accuracy; later held-out results must not be used to retune it or select thresholds. This step defines the split for eligibility; the full prediction/input lineage audit remains step 9.6.

## Outputs and reproduction

- [Series eligibility table](generated/phase9/step_4/series_eligibility.csv): training coverage, consecutive history, recency, seasonal anchors, selected method, reason and holdout coverage.
- [Input snapshot](generated/phase9/step_4/mart_snapshot.csv) and [run metadata](phase9_4_eligibility_results.json), including the policy, scope and input hashes.

From the project directory in PowerShell:

```powershell
py -m analytics.series_eligibility
py -m unittest discover -s tests -p test_series_eligibility.py -v
```

Policy SHA-256: `7095761e8080d7ed782eff65c1189f60a81a52c154b1d3b9616b419d7ee6d313`. Input snapshot SHA-256: `caa29d6346d1f5946cf1b9ef803528bd43d438c06fce8fd6807965f519621f4c`. No database rows changed. Package `reports/generated/phase9/step_4/` with this report when sharing results. The next task is 9.5: formal baseline and uncertainty specification.
