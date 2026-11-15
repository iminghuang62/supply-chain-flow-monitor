# Phase 10: Application SQL Workload

**Complete: seven saved, validated application queries.**

| Step | Query or deliverable | Evidence |
| --- | --- | --- |
| 10.1 | Q1 monthly port-HS2 trends | [Report](phase10_1_trend_report.md) |
| 10.2 | Q2: Which commodities depend most on one origin country within the selected ports and months? | [Report](phase10_2_query_report.md) |
| 10.3 | Q3: Which observed port-HS2 months have the largest year-over-year percentage import-value declines? | [Report](phase10_3_query_report.md) |
| 10.4 | Q4: Which port-HS2 series have maximal runs of at least three consecutive months of YoY declines? | [Report](phase10_4_query_report.md) |
| 10.5 | Q5: Which ports are most diversified by observed origin-country or commodity import-value shares? | [Report](phase10_5_query_report.md) |
| 10.6 | Q6: What are the highest-ranked flagged anomalies for one selected month and explicit model version? | [Report](phase10_6_query_report.md) |
| 10.7 | Q7: Which forecasts have the largest absolute USD differences from their recorded actuals, with model version? | [Report](phase10_7_query_report.md) |
| 10.8 | Parameters, sources, joins, filters, grouping, sorting, units and missing/zero rules documented per query | [Documentation check](phase10_8_documentation_report.md) |
| 10.9 | Final set: Q1-Q7, five historical and two model-result questions | [Selection report](phase10_9_selection_report.md), [query set](phase10_final_query_set.json) |

Q1 and Q3 use the validated mart after full fact-versus-mart comparisons. Q4 reuses the exact Q3 calendar-change CTE and requires at least three consecutive months; missing months break runs. Q2 and Q5 retain country-level facts. Q6 ranks absolute signed anomaly scores; Q7 ranks absolute USD differences. Both require an explicit model version and preserve historical actual snapshots.

All saved outputs and deterministic ordering matched independent Python calculations. Zero totals and zero denominators remain undefined rather than synthetic zero shares/growth. A zero actual remains observed. Q5 country and commodity modes are one parameterized query; fact validation drafts do not increase the final count.

The queries are selected for the dashboard, physical-design experiments and report. Selection is based on task coverage and correctness; no index, performance or dashboard-completion claim is made here. True/false anomaly labels remain unverified as documented in Phase 9.

## Repeat in PowerShell

```powershell
py -m queries.workload
py tests/run_mart_checks.py --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe" --pattern test_phase10_queries.py
```

The first command executes 10.1-10.7 in order, verifies notes/tests for 10.8, and records the seven-query selection for 10.9. Use `--step N` for one numbered step. Parameters and exact checked examples are in each JSON result. Queries only read the project database; edge cases are tested on a separate disposable server.
