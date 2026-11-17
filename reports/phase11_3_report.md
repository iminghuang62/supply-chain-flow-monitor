# Phase 11.3: anomaly-leaderboard table indexes

**Complete:** warmed timings and EXPLAIN ANALYZE plans saved for every tested design.

| Design | Case | Returned rows | Median ms | Min ms | Max ms |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | anomaly_march | 19 | 11.564 | 10.764 | 15.193 |
| baseline | anomaly_april | 20 | 12.090 | 11.020 | 15.619 |
| baseline | anomaly_december | 18 | 11.525 | 10.627 | 15.716 |
| absolute_only | anomaly_march | 19 | 2.680 | 2.416 | 8.933 |
| absolute_only | anomaly_april | 20 | 2.493 | 2.309 | 2.982 |
| absolute_only | anomaly_december | 18 | 2.567 | 2.339 | 2.986 |
| signed_only | anomaly_march | 19 | 2.678 | 2.342 | 3.381 |
| signed_only | anomaly_april | 20 | 2.793 | 2.362 | 3.488 |
| signed_only | anomaly_december | 18 | 2.628 | 2.319 | 2.977 |
| together_signed | anomaly_march | 19 | 2.259 | 2.075 | 2.746 |
| together_signed | anomaly_april | 20 | 2.369 | 2.054 | 3.196 |
| together_signed | anomaly_december | 18 | 2.371 | 2.130 | 9.188 |
| together_absolute | anomaly_march | 19 | 2.916 | 2.213 | 3.609 |
| together_absolute | anomaly_april | 20 | 3.323 | 2.173 | 4.088 |
| together_absolute | anomaly_december | 18 | 2.511 | 2.211 | 5.080 |
| month_only | anomaly_march | 19 | 2.731 | 2.542 | 3.766 |
| month_only | anomaly_april | 20 | 2.885 | 2.471 | 7.440 |
| month_only | anomaly_december | 18 | 2.696 | 2.505 | 3.938 |
| version_only | anomaly_march | 19 | 3.249 | 2.643 | 5.209 |
| version_only | anomaly_april | 20 | 3.468 | 2.509 | 7.760 |
| version_only | anomaly_december | 18 | 3.187 | 2.722 | 5.819 |
| baseline_after | anomaly_march | 19 | 4.654 | 3.279 | 5.457 |
| baseline_after | anomaly_april | 20 | 4.343 | 2.815 | 7.994 |
| baseline_after | anomaly_december | 18 | 4.914 | 3.114 | 6.105 |

All seven samples, access/sort counters, row hashes, raw plans, index inventories, build seconds and per-index pages are in `reports/generated/phase11/runs/20261115T075455822399Z`.

period_id is on port_commodity_monthly; anomaly_score is on flow_anomalies. One ordinary composite index cannot span those tables. Tested separate month/series, model-version and anomaly-filter/score indexes, then combinations. The workload orders by ABS(score), not signed score, so an ordinary signed-score index cannot directly provide the full requested ordering. An expression-index trial tests ABS(score), but cross-table tie ordering and joins can still require a sort. All tests use one explicit model version and selected months.


## Observations from the saved measurements

### baseline: March median 11.56 ms
```text
-> Table scan on f  (cost=357 rows=3495) (actual time=0.0427..0.891 rows=3600 loops=1)
-> Single-row index lookup on a using uq_anomaly_forecast (forecast_id = f.forecast_id)  (cost=0.25 rows=1) (actual time=0.00207..0.0021 rows=1 loops=3600)
-> Single-row index lookup on m using PRIMARY (summary_id = f.summary_id)  (cost=0.253 rows=1) (actual time=0.00175..0.00178 rows=1 loops=194)
-> Sort: `abs(a.anomaly_score)` DESC, `abs(a.residual)` DESC, p.port_code, h.hs2_code, period, f.forecast_id, limit input to 20 row(s) per chunk  (actual time=11.5..11.5 rows=19 loops=1)
```

### baseline_after: March median 4.65 ms
```text
-> Table scan on a  (cost=365 rows=3600) (actual time=0.0612..0.825 rows=3600 loops=1)
-> Single-row index lookup on f using PRIMARY (forecast_id = a.forecast_id)  (cost=0.25 rows=1) (actual time=0.0014..0.00142 rows=1 loops=194)
-> Single-row index lookup on m using PRIMARY (summary_id = f.summary_id)  (cost=0.253 rows=1) (actual time=0.00162..0.00165 rows=1 loops=194)
-> Sort: `abs(a.anomaly_score)` DESC, `abs(a.residual)` DESC, p.port_code, h.hs2_code, period, f.forecast_id, limit input to 20 row(s) per chunk  (actual time=2.22..2.23 rows=19 loops=1)
```

### signed_only: March median 2.68 ms
```text
-> Index lookup on a using p11_anomaly_signed (is_anomaly = 1)  (cost=34.4 rows=194) (actual time=0.131..0.525 rows=194 loops=1)
-> Single-row index lookup on f using PRIMARY (forecast_id = a.forecast_id)  (cost=0.25 rows=1) (actual time=0.00198..0.00202 rows=1 loops=194)
-> Single-row index lookup on m using PRIMARY (summary_id = f.summary_id)  (cost=0.255 rows=1) (actual time=0.00229..0.00233 rows=1 loops=194)
-> Sort: `abs(a.anomaly_score)` DESC, `abs(a.residual)` DESC, p.port_code, h.hs2_code, period, f.forecast_id, limit input to 20 row(s) per chunk  (actual time=2.46..2.47 rows=19 loops=1)
```

### absolute_only: March median 2.68 ms
```text
-> Index lookup on a using p11_anomaly_abs (is_anomaly = 1)  (cost=34.4 rows=194) (actual time=0.233..0.779 rows=194 loops=1)
-> Single-row index lookup on f using PRIMARY (forecast_id = a.forecast_id)  (cost=0.25 rows=1) (actual time=0.00387..0.00394 rows=1 loops=194)
-> Single-row index lookup on m using PRIMARY (summary_id = f.summary_id)  (cost=0.255 rows=1) (actual time=0.00448..0.00454 rows=1 loops=194)
-> Sort: `abs(a.anomaly_score)` DESC, `abs(a.residual)` DESC, p.port_code, h.hs2_code, period, f.forecast_id, limit input to 20 row(s) per chunk  (actual time=4.59..4.6 rows=19 loops=1)
```

### together_absolute: March median 2.92 ms
```text
-> Index lookup on a using p11_anomaly_abs (is_anomaly = 1)  (cost=34.4 rows=194) (actual time=0.0829..0.287 rows=194 loops=1)
-> Single-row index lookup on f using PRIMARY (forecast_id = a.forecast_id)  (cost=0.25 rows=1) (actual time=0.00136..0.00139 rows=1 loops=194)
-> Single-row index lookup on m using PRIMARY (summary_id = f.summary_id)  (cost=0.251 rows=1) (actual time=0.00149..0.00152 rows=1 loops=194)
-> Sort: `abs(a.anomaly_score)` DESC, `abs(a.residual)` DESC, p.port_code, h.hs2_code, period, f.forecast_id, limit input to 20 row(s) per chunk  (actual time=1.73..1.73 rows=19 loops=1)
```

The required-only controls changed join order: the initial plan starts with forecasts and probes anomalies; the later control starts by filtering anomalies before looking up forecasts. Thus part of the elapsed-time change occurs without any new index. Refreshed sampled estimates can alter that choice; cache/load variability is also not excluded. The result is not evidence that an unused month or version index caused the gain.

The anomaly expression-index plan uses its is_anomaly prefix to retrieve flagged rows, but the complete ABS(score)/ABS(residual)/cross-table tie ordering still has a Sort node. A signed-score index and the expression index both provide filtering access here; do not claim that either eliminates the full leaderboard sort. Candidates not used in a material-gain plan are excluded by the conservative attribution check.

## Shared evidence and verification

`reports/generated/phase11/` is ignored by Git. A clone includes the
[representative evidence](phase11_evidence/README.md): 12 original plans and
84 recorded timings, with environment details and a frozen snapshot manifest.

Repository-only verification (Python standard library; no MySQL or `.env`):

```powershell
py experiments/verify_phase11_delivery.py --representative
```

For complete evidence, obtain the entire `reports/generated/phase11/` folder
privately and place it at the same path in the checkout. Keep both run
subdirectories and the snapshots; the later run does not replace the first.
Then install the project dependencies and run:

```powershell
py -m experiments.verify_physical_design
```

This checks recorded plans, timing summaries and result equivalence without
starting MySQL. It does not re-execute SQL or reproduce identical timings.
See the representative README for original-snapshot rerun instructions.
Do not run `freeze` to verify the old snapshot: it creates a new snapshot.
