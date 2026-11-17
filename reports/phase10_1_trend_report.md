# Phase 10.1: port-HS2 monthly trend

**Complete: saved SQL, full fact-versus-mart comparison and source decision.**

## Question, parameters and sources

Question: how do monthly import values and individual shipping-weight measures change for a selected port and HS2 commodity? Parameters are port code, HS2 code and inclusive start/end months. SQL uses bound connector placeholders, not string interpolation. NULL port/HS2 parameters select all series for validation; the application runner requires a frozen selected port and commodity.

- [Fact-based draft](../queries/validation/01_monthly_trend_facts.sql) joins `trade_flows` to ports, commodities and time periods, then groups countries into one port-HS2-month row.
- [Preferred application query Q1](../queries/01_monthly_trend.sql) reads `port_commodity_monthly` and joins its three dimensions. No additional aggregation or country join is needed.

Both filter the calendar using inclusive YYYYMM bounds and sort by port code, HS2 code, year and month. Output includes USD import value, separate kg weight totals, observed-country counts and non-NULL weight counts. No weight measures are added together; containerized vessel weight overlaps vessel weight. Missing months are absent rather than manufactured as zero. An observed import zero remains a returned row. SUM ignores NULL weights and stays NULL if every weight is missing; COUNT(weight) counts observed zeros.

## Validation and checked example

Compared **25,200 monthly groups** from both sources in one consistent read-only snapshot: **zero mismatches** across keys, labels, all four measure totals and all four observation counts.

Frozen-scope gaps: 0. Observed zero-import groups: 6. Selected port `2704`, HS2 `84`, 2019-01 through 2025-12: 84 observed monthly rows; missing months: [].

[Committed parameters, SQL hashes and checked samples](phase10_1_trend_results.json) are available in the repository. Complete CSVs are local outputs, intentionally excluded from Git: `reports/generated/phase10/step_1/all_facts.csv`, `reports/generated/phase10/step_1/all_mart.csv`, and `reports/generated/phase10/step_1/selected_trend.csv`. Use the commands below with the restored validated database to regenerate them; a Git clone alone does not contain these CSVs.

Disposable MySQL fixture checks passed: missing months stay absent, reported zero remains observed, all-NULL weights remain NULL, and filtering/order agree between sources.

## Source decision and workload status

Use the validated monthly mart for this monthly trend: its grain directly matches the application question and the full results equal aggregation of facts. Retain the fact query for reconciliation and use facts for country detail. This is a correctness/source-fit decision, not a measured performance claim; physical-design and timing experiments come later. Do not sum mart totals after joining them to country-level facts, which would repeat each total.

The comments in each SQL file document parameters, tables, joins, filters, grouping, sorting, units and missing-versus-zero behavior as required by **10.8**. That documentation continues as each later query is written. **10.9 final selection remains pending** until the historical and model-result queries are ready. Q1 plus its validation alternative count as one candidate workload question.

## Reproduce in PowerShell

```powershell
py -m queries.monthly_trend
py -m queries.monthly_trend --port-code 2704 --hs2-code 84 --start-month 2019-01 --end-month 2025-12
```

Run these from the project directory. The SQL files contain application bind placeholders; execute them through this Python command rather than pasting them directly into PowerShell or `mysql>`. The command only reads MySQL and writes local evidence files. It does not change facts, summaries, forecasts or scores.
