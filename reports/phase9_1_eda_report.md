# Phase 9.1: monthly mart exploration

**Complete: read-only exploratory analysis.**

Source: `port_commodity_monthly`. Measure: general import value, USD.

| Coverage check | Result |
| --- | ---: |
| Port-HS2 series | 300 |
| Calendar months | 84 |
| Observed rows | 25,200 |
| Missing groups | 0 |
| Observed zero groups | 6 |
| Complete series | 300 |
| Candidate level shifts for review | 111 |

## Descriptive observations

Across the frozen scope, the lowest observed monthly total is 2020-02 ($65.51 billion), and the highest is 2025-03 ($144.34 billion). These totals describe the selected scope, not all US imports.

The last 12-calendar-month mean exceeds the first 12-month mean in 199 series and is lower in 101 series. This endpoint comparison summarizes change; it does not imply a smooth trend.

Averaging normalized seasonal profiles equally across series, the strongest month is 10 and the weakest is 02. Individual profiles differ, and these descriptive profiles do not establish a forecasting advantage.

The level-shift screen flags 111 series for review. The table below lists the largest ratios in either direction; those flags do not establish why a shift occurred or whether it should be considered anomalous.

## Figures and series notes

- [Monthly totals](generated/phase9/step_1/monthly_import_trend.png): observed values across the frozen scope, USD billions.
- [Coverage](generated/phase9/step_1/month_coverage.png): missing, observed zero and observed positive are separate states.
- [Seasonal profiles](generated/phase9/step_1/seasonal_profiles.png): each complete nonzero year is divided by its own monthly mean before averaging by calendar month. Missing or all-zero years are excluded; unavailable ratios remain missing.
- [All 300 series](generated/phase9/step_1/all_series_trends.pdf): one panel per frozen port-HS2 series; gaps stay gaps. Dotted lines mark review candidates.
- [Series notes](generated/phase9/step_1/series_notes.csv): coverage, zero counts, first/last observed dates, first/last 12-calendar-month means, lag-12 log1p correlation and strongest level-shift screen per series.
- [Seasonal values](generated/phase9/step_1/seasonal_profiles.csv) and [level-shift candidates](generated/phase9/step_1/level_shift_candidates.csv).

## Interpretation rules

Trend comparison uses the first and last 12 calendar months only when both windows are complete. If the first window's mean is zero, its ratio is undefined, not infinity.

Lag-12 correlation pairs observed values exactly 12 calendar months apart after log1p transformation; it requires at least 12 pairs and nonzero variance. It is descriptive: persistence or trend can also create correlation, so it does not prove seasonality.

The level-shift screen compares geometric means of (USD + 1) for six consecutive observed months before and after each eligible boundary. The largest absolute log change per series is flagged if the ratio is at least 2 or at most 0.5. The boundary month is the first month after the split. This is a transparent heuristic, not a confirmed structural break, significance test, anomaly model or causal explanation. Near-zero values can produce large ratios. Selection across many boundaries can produce false alarms.

### Strongest candidate level shifts

| Port | HS2 | Boundary month | After/before geometric-mean ratio (USD + 1) |
| --- | --- | --- | ---: |
| 1303 | 64 | 2024-03 | 0.000306 |
| 1303 | 30 | 2024-04 | 0.0008656 |
| 1303 | 71 | 2024-02 | 0.006268 |
| 1303 | 61 | 2024-02 | 0.02608 |
| 1303 | 62 | 2024-02 | 0.04478 |
| 1303 | 95 | 2024-02 | 0.05656 |
| 1303 | 40 | 2024-04 | 0.06233 |
| 2002 | 76 | 2025-04 | 0.06354 |
| 1303 | 76 | 2024-04 | 0.06605 |
| 1303 | 29 | 2024-10 | 12.32 |

## Reproducibility and next steps

Run from the project directory in PowerShell:

```powershell
py -m analytics.explore_monthly_mart
```

Install plotting dependencies if needed with `py -m pip install -r requirements-analytics.txt`.

Scope hash: `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`. Input CSV hash: `caa29d6346d1f5946cf1b9ef803528bd43d438c06fce8fd6807965f519621f4c`. The exported [mart snapshot](generated/phase9/step_1/mart_snapshot.csv) and [run metadata](phase9_1_eda_results.json) identify the analyzed inputs. Generated figures and detailed CSVs are local artifacts under `reports/generated/phase9/step_1/`; package that directory when sharing the report.

This exploration describes the full frozen 2019-2025 window. It has not trained a model, performed held-out evaluation, or written forecast/anomaly rows. For the later evaluation, specify the split and baseline independently, fit transformations and thresholds on training data only, and do not tune them using held-out outcomes or the full-window review candidates. No future or missing months have been manufactured as zero-valued actuals. Growth rates, country concentration, eligibility, forecasting and anomaly scoring remain later Phase 9 steps.
