# Phase 9: Data Science Analysis

**Complete: all steps 9.1-9.13 have evidence.**

The validated monthly mart supports an explainable fixed-origin seasonal baseline, paired evaluation, versioned stored forecasts and auditable signed anomaly scores. The analysis uses the frozen 15 ports, 20 HS2 commodities, 15 countries and 84 months.

| Step | Deliverable | Evidence |
| --- | --- | --- |
| 9.1 | EDA figures and series notes | [Report](phase9_1_eda_report.md) |
| 9.2 | MoM and YoY growth | [Report](phase9_2_growth_report.md) |
| 9.3 | Origin-country concentration | [Report](phase9_3_concentration_report.md) |
| 9.4 | Eligibility and fallback | [Report](phase9_4_eligibility_report.md) |
| 9.5 | Model specification | [Report](phase9_5_model_specification.md) |
| 9.6 | Chronological split and leakage | [Report](phase9_6_chronological_report.md) |
| 9.7 | Accuracy versus naive reference | [Report](phase9_7_evaluation_report.md) |
| 9.8 | Stored forecasts and schema | [Report](phase9_8_forecast_storage_report.md) |
| 9.9 | Residual and comparable score | [Report](phase9_9_scoring_report.md) |
| 9.10 | Stored high/low/normal scores | [Report](phase9_10_anomaly_storage_report.md) |
| 9.11 | Revision auditability | [Report](phase9_11_auditability_report.md) |
| 9.12 | Ranked review and limitations | [Report](phase9_12_review_report.md) |
| 9.13 | Repeatable commands and checked package | [Commands](../analytics/PHASE9_COMMANDS.md), [packaging report](phase9_13_reproducibility_report.md) |

## Results

- 300 complete port-HS2 series and 25,200 monthly summaries; six reported zero import values remain observations.
- 2019-2024 training: 21,600 observed rows. 2025 evaluation: 3,600 observed rows. All 300 series meet the prespecified history/coverage rules.
- Main pooled MAE: USD 122,880,575.33; RMSE: USD 735,372,990.43. Reference MAE: USD 123,911,759.44; RMSE: USD 697,686,492.01.
- The main model has lower per-series MAE on 111 of 300 series. Its pooled advantage does not establish consistent superiority across series; no post-hoc model switch was made.
- Main empirical band coverage: 86.06%; reference coverage: 86.14%. These are empirical training-error bands, not guaranteed confidence intervals.
- `flow_forecasts`: 3,600 main-model rows for observed held-out summaries. Reference forecasts are retained in evaluation evidence.
- `flow_anomalies`: 3,600 scored observations: **130 high, 64 low, 3406 normal**. Only 194 rows have `is_anomaly=1`.
- Forecast and anomaly reruns insert no duplicates and preserve IDs, values and timestamps. Historical conflicts stop writes.
- The 24-case review includes highest absolute and directional scores; 5 are model-sensitive potential false alarms. No ground-truth true/false labels or causal claims are invented.

## Reproduce and inspect

From the project directory in PowerShell:

```powershell
py tests/run_phase9_checks.py
py tests/run_mart_checks.py --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe" --pattern test_phase9_storage.py
py -m analytics.run_phase9
```

The full command runs every numbered step in order. Steps 9.8 and 9.10 insert versioned rows into the matching project database; identical reruns are no-ops for existing data. No trade fact or monthly mart value is changed. See the commands guide for individual steps, setup, partial runs and read-only calculation options.

Current immutable run: `e95570722350ef521ff14cb1` under `reports/generated/phase9/runs/`. The manifest identifies training and actual snapshots, model/policy hashes, reference anchors and exact calibration pairs. Model versions depend on training/configuration, not held-out actuals. Stored actual snapshots preserve historical scores after source revisions; explicit new versions are required for conflicting rescoring. Keep the evidence package with database exports.

## Limits

This is a chronological backtest of a dataset already explored in full, not untouched prospective evaluation. The baseline cannot anticipate new regimes. Country concentration covers only the frozen origin population. Scores are multiples of typical training absolute error, not z-scores, probabilities or calibrated false-positive rates. The +/-3 thresholds were frozen before accuracy/score evaluation. Reviewed flags need source and domain investigation before being interpreted as errors or operational events.
