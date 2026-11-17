# Phase 10.3: Q3

**Complete: saved application SQL and independently checked output.**

**Question:** Which observed port-HS2 months have the largest year-over-year percentage import-value declines?

**Sources:** Preferred: port_commodity_monthly and its dimensions; validation draft: aggregated trade_flows and dimensions.

**Joins:** Exact same port/HS2 and calendar month index minus 12; dimension joins are one-to-one.

**Grouping:** Mart is already monthly; the fact draft first sums observed countries by port-HS2-month.

**Filters:** Displayed date range, optional port/HS2, positive base and negative USD change; base may precede display range.

**Sorting:** YoY percent ascending, USD change ascending, port, HS2, period; bound row limit.

**Units:** USD change and percentage change from same month one year earlier.

**Missing Zero:** Missing current/base months are omitted; zero bases have undefined percentages; positive base to observed zero is -100%.

SQL: [Q3](../queries/03_yoy_declines.sql). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "country", "selected_ym": 202503, "model_version": "sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e"}`.
Checked rows: 20. [Committed checked examples and parameters](phase10_3_query_results.json). Full CSV (local, Git-ignored): `reports/generated/phase10/step_3/checked_output.csv`. Regenerate with `py -m queries.workload --step 3 --start-month 2019-01 --end-month 2025-12 --row-limit 20` using the restored validated database. This records the exact filters/model version; see `queries/README.md` for prerequisites. The command regenerates output from your database, not a download of the historical CSV.

All 10,242 ranked and unranked decline rows match between historical fact aggregation and the validated mart. The mart is the preferred application source; retain the [fact draft](../queries/validation/03_yoy_declines_facts.sql) for reconciliation.

The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.

Regenerate in PowerShell using the recorded-parameter commands above. No database rows are modified.
