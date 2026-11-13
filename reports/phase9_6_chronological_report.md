# Phase 9.6: chronological split and leakage audit

**PASS:** 3,600 main/reference forecast pairs for existing observed held-out summaries.

- History: 2019-01 through 2024-12, 21,600 observed rows.
- Targets: 2025-01 through 2025-12; 3,600 observed actuals; 0 abstentions.
- Every forecast anchor and every calibration pair ends at or before the training cutoff.
- All predictors are passed as training-only mappings; main and reference forecasts share the same fixed origin.
- Missing held-out months produce no fake zero actual, summary or persistence candidate.
- Full training rows, anchor summary IDs, calibration pairs, actual snapshots and configuration hashes are retained in the immutable [run directory](generated/phase9/runs/e95570722350ef521ff14cb1/).
- The model version depends on training and model/policy hashes, not on held-out actual values. Revising held-out values cannot change predictions.
- The anomaly policy was frozen here before evaluating held-out accuracy or scores; its heuristic thresholds are not fitted to 2025 outcomes.

Training SHA-256: `bee9d892e6d83636150da66c2479ba09fe5c54fc76b566fad0e363e95a087697`. Run: `e95570722350ef521ff14cb1`.

This is a chronological backtest of an already explored dataset, not an untouched prospective test. No database writes were made. Accuracy comparison is step 9.7.

Reproduce: `py -m analytics.chronological_forecasts`.

