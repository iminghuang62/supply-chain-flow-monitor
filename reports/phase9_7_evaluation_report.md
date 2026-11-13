# Phase 9.7: forecast accuracy versus naive reference

**Complete:** paired chronological evaluation on 3,600 observed 2025 actuals across 300 eligible series.

| Metric | Seasonal/fallback baseline | Last-observed reference |
| --- | ---: | ---: |
| MAE (USD) | 122,880,575.33 | 123,911,759.44 |
| RMSE (USD) | 735,372,990.43 | 697,686,492.01 |
| Bias, actual minus predicted (USD) | 24,979,280.34 | -155,597.07 |
| Actuals with bounds | 3600 | 3600 |
| Empirical coverage | 86.06% | 86.14% |
| Mean band width (USD) | 305,720,032.40 | 296,290,913.32 |

MAE = mean(abs(actual - prediction)); RMSE = sqrt(mean((actual - prediction)^2)). Positive bias means underprediction. Each paired observed month gets equal weight. Large-dollar series can dominate pooled USD metrics; per-series results are provided separately. Zero actuals remain in all dollar-error metrics. No percentage-error metric divides by zero.

By per-series MAE, the main baseline wins 111 series, loses 189 and ties 0. Main pooled MAE improvement versus reference: 0.8321922930057844260943222745%. Negative improvement means the reference is better. The seasonal baseline is retained as the prespecified explainable method; no post-hoc switch or parameter tuning is performed.

Both models use the same fixed 2024-12 origin and identical observed eligible targets. Interval coverage uses only rows with both bounds, with availability shown above. Empirical bands are not guaranteed 90% intervals; observed coverage is a diagnostic. No actuals were invented, imputed, or dropped because they were zero. This is a backtest on an already explored dataset, not untouched prospective validation.

Run `e95570722350ef521ff14cb1`. Detailed `evaluation_by_series.csv`, `evaluation_by_horizon.csv` and `evaluation.json` are retained in its immutable evidence directory. No database writes. Reproduce: `py -m analytics.evaluate_forecasts`.

