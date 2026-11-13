# Phase 9.12: ranked anomaly review and limitations

**Complete:** reviewed 24 observations: the highest 20 absolute scores, plus the five highest high and low flags where not already included.

There are 194 flagged observations overall. Ranked scores are dimensionless training-error multiples, not probabilities. Reviews checked the forecast anchor/history, actual-minus-prediction arithmetic, current country contributions and source-file lineage, persistence across 2025, a recent training-level comparison and a prespecified naive-reference diagnostic.

- Country fact totals differing from the historical actual snapshot: **0**.
- Reviewed flags that are normal under the last-observed reference's own training-only scale: **5**.
- Reviewed flags in a series with at least six same-direction flagged months: **7**.

## Reviewed sample

| Global rank | Port | HS2 | Month | Direction | Signed score | Actual USD | Predicted USD | Review risks |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |
| 1 | 3901 | 29 | 2025-03 | high | 35.47 | 17,524,854,856 | 386,101,822.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 2 | 3901 | 29 | 2025-09 | high | 23.51 | 13,651,184,840 | 2,291,737,117.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 3 | 1012 | 71 | 2025-01 | high | 15.91 | 24,327,343,584 | 1,719,782,007.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 4 | 3901 | 29 | 2025-02 | high | 15.56 | 8,308,343,619 | 790,149,931.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 5 | 3901 | 29 | 2025-01 | high | 15.13 | 8,895,950,948 | 1,584,919,545.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 6 | 3802 | 62 | 2025-09 | high | 13.93 | 17,144,577 | 2,813,053.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 7 | 1012 | 29 | 2025-04 | high | 13.30 | 660,574,109 | 74,793,771.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 8 | 1012 | 71 | 2025-02 | high | 12.77 | 19,634,464,288 | 1,493,146,758.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 9 | 3901 | 76 | 2025-11 | high | 12.12 | 56,732,215 | 5,953,950.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 10 | 3901 | 29 | 2025-05 | high | 11.38 | 6,155,304,324 | 656,259,397.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 11 | 2304 | 84 | 2025-11 | high | 8.06 | 7,894,034,015 | 4,408,894,300.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 12 | 3801 | 61 | 2025-12 | high | 7.91 | 10,374,057 | 1,246,097.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 13 | 1012 | 71 | 2025-03 | high | 7.78 | 12,691,351,891 | 1,639,690,638.00 | model-sensitive flag: the naive-reference diagnostic is normal |
| 14 | 3901 | 29 | 2025-11 | low | -7.72 | 218,762,747 | 3,947,182,531.00 | model-sensitive flag: the naive-reference diagnostic is normal |
| 15 | 1703 | 98 | 2025-12 | high | 7.51 | 106,466,129 | 37,003,810.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 16 | 1012 | 30 | 2025-03 | high | 7.33 | 2,190,511,557 | 717,954,333.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 17 | 1703 | 98 | 2025-10 | high | 7.26 | 99,673,830 | 32,493,299.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 18 | 2002 | 64 | 2025-12 | high | 7.21 | 15,157,479 | 6,845,113.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 19 | 3901 | 76 | 2025-10 | high | 6.46 | 33,623,711 | 6,556,068.00 | unexplained statistical deviation; cannot infer a data error or causal event |
| 20 | 2720 | 84 | 2025-07 | high | 6.42 | 4,991,208,560 | 2,131,989,868.00 | persistent same-direction deviations: possible level change rather than isolated spike |
| 21 | 1601 | 30 | 2025-09 | low | -6.39 | 94,659,773 | 525,096,998.00 | model-sensitive flag: the naive-reference diagnostic is normal |
| 23 | 5301 | 22 | 2025-11 | low | -6.38 | 33,451,684 | 96,473,634.00 | model-sensitive flag: the naive-reference diagnostic is normal |
| 26 | 3901 | 29 | 2025-10 | low | -6.16 | 216,882,338 | 3,192,132,202.00 | model-sensitive flag: the naive-reference diagnostic is normal |
| 29 | 1012 | 71 | 2025-12 | low | -5.97 | 1,822,323,587 | 10,303,138,991.00 | unexplained statistical deviation; cannot infer a data error or causal event |

## Interpretation and possible false alarms

The strongest flag is port 3901 (CHICAGO, IL), HS2 29, 2025-03: actual USD 17,524,854,856 versus expected USD 386,101,822.00, score 35.47. The country-level sum is checked above. That verifies the stored arithmetic, not the correctness of the original external reports or a causal explanation.

The 5 reference-normal cases are **potential model-induced false alarms**: flagging depends on the baseline and error scale. The 7 persistent cases may reflect a sustained new trade level, for which repeating last year can repeatedly flag legitimate observations. A large 2024/2023 mean ratio identifies a recent training-level change for review; it is not a formal break test. Small scales, zero anchors and low-value series can also amplify scores. All such mechanisms are documented per observation in `reviewed_anomalies.csv`.

**Confirmed true/false labels remain unknown.** No labeled incidents, external event investigation or independent source verification is available. The report does not invent a confirmed false alarm or call legitimate trade changes data errors. Reference comparison is a review diagnostic only: no stored flag, model, threshold or held-out prediction was changed after inspecting these results. Investigate source records and operational context before taking action on a flag.

## Limitations and artifacts

The analysis covers only the frozen ports, commodities and 15 origin countries. It uses an already-explored 2025 backtest. Simple yearly repetition cannot anticipate policy changes, reporting shifts or evolving trends; the historical error scale can both suppress large-series changes and amplify stable-series changes. Thresholds have no calibrated false-positive guarantee, and reviewing many series creates multiple-comparison concerns. Current country context can diverge after a source revision; the archived actual and original score remain authoritative for historical reproduction.

The immutable run directory retains `ranked_anomalies.csv`, `reviewed_anomalies.csv`, `review_country_context.json`, and `review_series.png`. The figure shows the highest-ranked distinct series and marks the fixed training cutoff; the full ranked table includes all high and low flags. Run `e95570722350ef521ff14cb1`. No database rows changed. Reproduce: `py -m analytics.review_anomalies`.

