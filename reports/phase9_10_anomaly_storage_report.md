# Phase 9.10: thresholds and stored anomaly rows

**PASS:** 3,600 scored observations stored in `flow_anomalies`, including normal observations for a complete scoring audit.

| Direction | Rows |
| --- | ---: |
| High | 130 |
| Low | 64 |
| Normal | 3406 |

High means signed score >= +3; low means signed score <= -3; otherwise normal. `is_anomaly` is true only for high/low. Direction must agree with the signed residual, defined as actual minus prediction. Nonzero residuals below threshold are allowed to be normal.

The +/-3 threshold is a fixed heuristic in `phase9-anomaly-v1`, frozen before forecast evaluation. It means three times the series' typical absolute training error, **not three standard deviations**. No p-value, probability, external event cause or guaranteed false-positive rate is claimed. Thresholds have not been tuned on held-out results. Bands from 9.5 and anomaly thresholds serve different purposes.

Every row stores `actual_value_snapshot`, exact signed residual, signed dimensionless score, direction, flag, forecast ID and UTC timestamp. The forecast links to the stable summary and its training/configuration-based model version. Scales, pair traces and full hashes remain in immutable run evidence. 0 observations lack enough calibration and are explicitly unscored, not assigned zero scores.

Transactional insert-only persistence checked the live mart against the snapshot, verified stored forecasts and schema constraints, and refused conflicting historical scores. First invocation inserted 0 rows; its repeat inserted zero and preserved IDs, scores and timestamps. No trade fact, mart value or historical score was overwritten.

Run `e95570722350ef521ff14cb1`. Reproduce: `py -m analytics.store_anomalies`.

