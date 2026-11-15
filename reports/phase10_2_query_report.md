# Phase 10.2: Q2

**Complete: saved application SQL and independently checked output.**

**Question:** Which commodities depend most on one origin country within the selected ports and months?

**Sources:** trade_flows, ports, commodities, countries, time_periods

**Joins:** Facts join each dimension once by foreign key; no mart join.

**Grouping:** Sum USD by HS2-country across selected ports/months; window totals and deterministic largest-country selection.

**Filters:** Inclusive range, optional port/HS2, positive commodity total, one leading country per HS2, bound row limit.

**Sorting:** Largest-country share descending, total USD descending, HS2 code.

**Units:** USD and percent of observed selected-country import value.

**Missing Zero:** Missing countries are not zero-filled; observed zero countries count; all-zero commodity shares are undefined and excluded.

SQL: [Q2](../queries/02_country_dependency.sql). The query and its result ordering matched independent Python calculations on the same consistent read-only database snapshot.

Parameters: `{"port_code": null, "hs2_code": null, "start_ym": 201901, "end_ym": 202512, "row_limit": 20, "minimum_streak": 3, "diversification_dimension": "country", "selected_ym": 202503, "model_version": "not_used_for_historical_query"}`.
Checked rows: 20. [Output CSV](generated/phase10_2/checked_output.csv).

The separately recorded disposable-MySQL tests cover missing months, zero denominators, exact calendar joins, decline runs, version filtering and historical actual snapshots. Missing rows are never manufactured as reported zeros. This correctness check makes no unmeasured performance claim. Query notes fulfill 10.8 for this query; the final workload is selected only after all candidates are ready.

Reproduce in PowerShell: `py -m queries.workload --step 2`. No database rows are modified.
