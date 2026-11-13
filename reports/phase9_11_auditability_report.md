# Phase 9.11: score auditability after source revisions

**PASS:** all 3,600 stored forecast/score pairs reproduce from archived training, policy, predictions and actual snapshots.

- The actual used for scoring is `flow_anomalies.actual_value_snapshot`, not a fresh read of a potentially revised mart value.
- `flow_anomalies.forecast_id` identifies the forecast; `flow_forecasts.model_version` identifies its method and training/model/policy hashes. Full hashes and calibration traces are retained in immutable run evidence.
- Stored residuals equal historical actual minus stored prediction. Scores, direction, flag and bounds match independently recomputed archived evidence.
- Current actuals differing from historical snapshots: **0**. A revision does not invalidate the old calculation; it means the score describes the retained historical actual rather than today's value.
- A real-MySQL disposable test revised a source summary from 100 to 101 and attempted rescoring under the same forecast version. The write was refused and the old actual snapshot, residual, score, IDs and timestamp remained unchanged. The project dataset was not modified for that test.

## Revision procedure

After an approved source correction, refresh the mart and rebuild analysis evidence. Changed training rows produce a new training hash and model version; old rows coexist. If only a held-out actual changes, predictions and the training-based version remain unchanged. Existing scores are preserved: the same-version write refuses a conflicting actual or policy. For an explicit new scoring pass, create a new model specification version/prefix and retain the old run. Do not update a historical anomaly row in place. Record both analyses and explain the revision.

Live mart values are useful for a revision comparison, but must never be silently substituted into old score calculations. Keep the immutable run directory with database exports: the schema alone does not store training scales or full policy documents. Code and configuration are packaged in step 9.13.

Run `e95570722350ef521ff14cb1`. Current revision differences: `[]`.
Reproduce: `py -m analytics.audit_analysis`. This audit is read-only.

