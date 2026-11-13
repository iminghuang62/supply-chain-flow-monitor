# Phase 9.9: signed residual and comparable anomaly score

**PASS:** 3,600 signed residual scores calculated; 0 unscored for insufficient training pairs.

```text
residual = actual_value_snapshot - predicted_value
training_scale = max(mean(abs(training forecast errors)), USD 1)
signed_score = residual / training_scale
ranking_score = abs(signed_score)
```

Historical errors use the exact calibration lag and observed training pairs recorded for each forecast. The seasonal baseline uses 12-month errors; a last-observed fallback uses its horizon plus anchor age. At least 12 training pairs are required. Both scale and signed score are rounded half-even to 12 decimal places. The residual is exact to cents; the actual remains an integer USD snapshot.

Dividing USD residuals by a series-specific USD error scale makes scores dimensionless and comparable in units of typical training error. This is **not a Gaussian z-score, probability, p-value or guarantee of an equal false-alarm rate**. The USD 1 floor avoids division by zero on perfectly constant training data; small historical scales can still produce very large scores. Large training changes can inflate scale and hide later changes. The training scale is not fitted to held-out errors.

Policy `phase9-anomaly-v1` was frozen before evaluation in step 9.6. All input and calibration hashes are verified. `scores.json` and `scores.csv` are immutable run artifacts. No anomaly database rows were written in this step; threshold classification and persistence are step 9.10.

Run `e95570722350ef521ff14cb1`. Reproduce: `py -m analytics.anomaly_scoring`.

