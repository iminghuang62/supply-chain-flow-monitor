# Phase 10.7: Q7

**Complete: saved application SQL and independently checked output.**

**Question:** Which forecasts have the largest absolute USD differences from their recorded actuals, with model version?

**Sources:** flow_forecasts, monthly mart, optional flow_anomalies and three dimensions

**Joins:** Forecast -> summary -> dimensions; LEFT JOIN unique anomaly.forecast_id preserves unscored forecasts without multiplying rows.

**Grouping:** None: one forecast row for the explicit version.

**Filters:** Explicit model_version, inclusive range, optional port/HS2, bound row limit.

**Sorting:** Absolute USD difference descending, port, HS2, period, forecast ID.

**Units:** USD actual/prediction/difference/bounds and UTC forecast scoring time.

**Missing Zero:** Prefer historical scored snapshot including zero; unscored rows use observed live mart actual labelled live_mart_unscored. Revision flags prevent silent substitution.

SQL: [Q7](../queries/07_forecast_differences.sql). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "country", "selected_ym": 202503, "model_version": "sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e"}`.
Checked rows: 20. [Committed checked examples and parameters](phase10_7_query_results.json). Full CSV (local, Git-ignored): `reports/generated/phase10/step_7/checked_output.csv`. Regenerate with `py -m queries.workload --step 7 --start-month 2019-01 --end-month 2025-12 --row-limit 20 --model-version 'sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e'` using the restored validated database. This records the exact filters/model version; see `queries/README.md` for prerequisites. The command regenerates output from your database, not a download of the historical CSV.

The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.

Regenerate in PowerShell using the recorded-parameter commands above. No database rows are modified.
