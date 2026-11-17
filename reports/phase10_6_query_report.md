# Phase 10.6: Q6

**Complete: saved application SQL and independently checked output.**

**Question:** What are the highest-ranked flagged anomalies for one selected month and explicit model version?

**Sources:** flow_anomalies, flow_forecasts, port_commodity_monthly, ports, commodities, time_periods

**Joins:** Anomaly -> forecast -> summary -> dimensions; no country-level fanout.

**Grouping:** None: one stored anomaly per forecast.

**Filters:** Explicit model_version and selected_ym, flagged only, optional port/HS2, bound row limit.

**Sorting:** Absolute signed score descending, absolute USD residual descending, port, HS2, period, forecast ID.

**Units:** USD snapshot/prediction/residual; signed dimensionless training-error score; UTC scored_at.

**Missing Zero:** Use historical actual snapshot even when zero; show current actual/revision flag separately. Unscored forecasts are not assigned zero anomaly scores.

SQL: [Q6](../queries/06_ranked_anomalies.sql). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "country", "selected_ym": 202503, "model_version": "sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e"}`.
Checked rows: 19. [Committed checked examples and parameters](phase10_6_query_results.json). Full CSV (local, Git-ignored): `reports/generated/phase10/step_6/checked_output.csv`. Regenerate with `py -m queries.workload --step 6 --start-month 2019-01 --end-month 2025-12 --row-limit 20 --month 2025-03 --model-version 'sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e'` using the restored validated database. This records the exact filters/model version; see `queries/README.md` for prerequisites. The command regenerates output from your database, not a download of the historical CSV.

The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.

Regenerate in PowerShell using the recorded-parameter commands above. No database rows are modified.
