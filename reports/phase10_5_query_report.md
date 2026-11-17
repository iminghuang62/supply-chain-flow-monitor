# Phase 10.5: Q5

**Complete: saved application SQL and independently checked output.**

**Question:** Which ports are most diversified by observed origin-country or commodity import-value shares?

**Sources:** trade_flows, ports, countries, commodities, time_periods

**Joins:** Each fact joins each dimension once; country/commodity selector is an application-validated enum.

**Grouping:** Sum USD by port-category, then calculate port HHI, inverse HHI, counts and largest category share.

**Filters:** Inclusive range, optional port/HS2, positive port total, one dimension per invocation, bound row limit.

**Sorting:** HHI ascending, positive categories descending, USD total descending, port code.

**Units:** USD; dimensionless HHI on 0-1 scale and effective count; largest-category percent.

**Missing Zero:** Observed zero categories count as observed but have zero share. Missing categories are not invented; zero-total ports excluded as undefined.

SQL: [Q5](../queries/05_port_diversification.sql). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "country", "selected_ym": 202503, "model_version": "sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e"}`.
Checked rows: 15. [Committed checked examples and parameters](phase10_5_query_results.json). Full CSV (local, Git-ignored): `reports/generated/phase10/step_5/checked_output_country.csv`. Regenerate with `py -m queries.workload --step 5 --start-month 2019-01 --end-month 2025-12 --row-limit 20` using the restored validated database. This records the exact filters/model version; see `queries/README.md` for prerequisites. The command regenerates output from your database, not a download of the historical CSV.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "commodity", "selected_ym": 202503, "model_version": "sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e"}`.
Checked rows: 15. [Committed checked examples and parameters](phase10_5_query_results.json). Full CSV (local, Git-ignored): `reports/generated/phase10/step_5/checked_output_commodity.csv`. Regenerate with `py -m queries.workload --step 5 --start-month 2019-01 --end-month 2025-12 --row-limit 20` using the restored validated database. This records the exact filters/model version; see `queries/README.md` for prerequisites. The command regenerates output from your database, not a download of the historical CSV.

The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.

Regenerate in PowerShell using the recorded-parameter commands above. No database rows are modified.
