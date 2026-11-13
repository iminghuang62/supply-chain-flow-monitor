# Phase 8: Monthly Analytical Mart

**Status: complete.** The `supplychain.port_commodity_monthly` table contains
25,200 validated monthly summaries derived from 325,287 `trade_flows` records.
The initial build, group reconciliation, coverage check, transactional refresh,
unchanged rerun and disposable revised-fact tests passed.

## Completion evidence

| Step | Result | Evidence |
| --- | --- | --- |
| 8.1 Build | 25,200 observed groups loaded using the existing schema and constraints | [Aggregation SQL](../database/Mart/08_1_build_port_commodity_monthly.sql), [validation counts](phase8_2_mart_validation_results.json) |
| 8.2 Reconcile and check coverage | No incorrect, missing, extra or duplicate summaries; no frozen-scope gaps | [Validation SQL](../database/Mart/08_2_validate_port_commodity_monthly.sql), [validation report](phase8_2_mart_validation.md), [validation results](phase8_2_mart_validation_results.json) |
| 8.3 Refresh and test | Existing IDs preserved; unchanged project rerun passed; six disposable MySQL tests passed | [Refresh implementation](../pipeline/refresh_monthly_mart.py), [project refresh results](phase8_3_refresh_results.json), [test results](phase8_3_refresh_test_results.json) |
| 8.4 Document | Counts, validation, refresh, units, derived lineage and query-source notes recorded | This report |

The live database was checked again when preparing this report. Its validation
counts still match the saved 8.2 results, and its complete mart fingerprint still
matches the saved 8.3 rerun result. These report-preparation checks only read the
database.

## Grain and scope

One mart row represents **one port, one HS2 commodity and one calendar month**.
Its business key is `(port_id, commodity_id, period_id)`. Countries are combined
within each group. `summary_id` is the stable row identifier used by downstream
forecasts; the unique business-key constraint prevents duplicate summaries.

The frozen scope in [frozen_scope_v1.json](../config/frozen_scope_v1.json) contains
15 ports, 20 HS2 commodities and 84 months, January 2019 through December 2025:

**15 x 20 x 84 = 25,200 potential port-HS2-month groups.**

| Check | Expected | Observed |
| --- | ---: | ---: |
| Detailed trade facts | 325,287 | 325,287 |
| Observed fact groups | 25,200 | 25,200 |
| Monthly summary rows | 25,200 | 25,200 |
| Missing summaries for observed groups | 0 | 0 |
| Summaries with incorrect totals or observation counts | 0 | 0 |
| Extra summaries without matching facts | 0 | 0 |
| Duplicate summary groups | 0 | 0 |
| Frozen-scope groups without a summary | 0 | 0 |

All expected groups have observations in this dataset. Coverage is checked
separately from aggregation: no synthetic zero-valued rows are inserted for
missing groups. Coverage at the summary grain does not mean every possible
country combination is observed or every weight is available.

## Measures, units and missing values

All measures below are aggregated within the three-column business key.

| Mart field | Derivation from `trade_flows` | Unit |
| --- | --- | --- |
| `total_general_import_value` | `SUM(general_import_value_usd)` | USD |
| `total_vessel_shipping_weight_kg` | `SUM(vessel_shipping_weight_kg)` | kg |
| `total_air_shipping_weight_kg` | `SUM(air_shipping_weight_kg)` | kg |
| `total_containerized_vessel_shipping_weight_kg` | `SUM(containerized_vessel_shipping_weight_kg)` | kg |
| `observed_country_count` | `COUNT(DISTINCT country_id)` | observed countries |
| `vessel_weight_observed_count` | `COUNT(vessel_shipping_weight_kg)` | non-NULL observations |
| `air_weight_observed_count` | `COUNT(air_shipping_weight_kg)` | non-NULL observations |
| `container_weight_observed_count` | `COUNT(containerized_vessel_shipping_weight_kg)` | non-NULL observations |
| `refreshed_at` | UTC timestamp of insertion or a change to stored aggregates/counts | UTC datetime |

SQL SUM ignores NULL values. If every weight in a group is NULL, its weight
total remains NULL and its weight-observation count is zero. A reported zero is
a known observation: it contributes zero to the sum and one to COUNT(weight).
A partially observed weight total sums the available observations; its count
shows how many were present. Missing weights are never replaced with zero.

The source business key permits at most one fact per country in each group, so
each weight count also represents the number of countries with that weight
reported. Each count must be no greater than `observed_country_count`.

Weights are kept as separate measures. Containerized vessel weight overlaps
vessel weight; do not add the three weight totals together. Monetary and weight
totals use the existing exact `DECIMAL(24, 0)` columns. The existing nonnegative,
observation-count and NULL-consistency CHECK constraints remain in place.

## Validation method

The 8.2 SQL recalculates every group directly from `trade_flows` in one
consistent, read-only snapshot and compares all four measure totals and all
four observation counts with the mart. NULL-safe equality distinguishes missing
weights from numeric zero. Separate checks detect missing summaries, extra
summaries and duplicate business keys.

Coverage is checked against the cross product of the frozen ports, HS2 codes
and months. Dimension counts must be 15, 20 and 84, and the cross product must
contain 25,200 groups. The result is a group-by-group reconciliation, not merely
agreement between grand totals or row counts. This validates derivation from
the restored facts; it does not independently verify the external source data.

## Refresh behavior and tests

From the project folder in PowerShell:

```powershell
py -m pipeline.refresh_monthly_mart --verify-rerun
```

The routine serializes its refresh callers with a database-specific advisory
lock, reads facts in a repeatable-read snapshot, locks the current summaries,
updates changed aggregates in place and inserts newly observed groups. It checks
the resulting values and existing IDs before committing. An error rolls back
the entire refresh. It never updates `trade_flows`, deletes summary rows or
replaces the mart table. If a summary loses all its facts, it stops for
investigation instead of deleting a row that forecasts may reference.

Existing `summary_id` values are preserved. An unchanged row retains every
column, including `refreshed_at`. If an underlying revision leaves all stored
totals and counts unchanged, that summary is also left untouched; the timestamp
is not a record of every source edit or every attempted refresh.

The successful project run and its repeat each reported:

| Outcome | Count |
| --- | ---: |
| Summary rows | 25,200 |
| Inserted | 0 |
| Updated | 0 |
| Unchanged | 25,200 |

The before/after fingerprints, including IDs, measures, counts and timestamps,
were identical:

```text
fa7dee00d34c612628b44cd694777c63a8bce37ccc76bf97029a4ec8ad1db681
```

The [six tests](../tests/test_monthly_mart.py) ran on a separate disposable
MySQL server, without using project credentials or changing approved facts:

1. Initial aggregation distinguishes NULL weights from reported zero.
2. An unchanged rerun preserves every summary column.
3. A revised fact changes the correct total/counts while preserving the summary
   ID and a forecast's foreign-key reference.
4. A newly observed group inserts a summary without replacing existing rows.
5. A constraint failure after an earlier update rolls back all summary changes.
6. A disappeared group stops the refresh without deleting its summary.

All six passed. Use [run_mart_checks.py](../tests/run_mart_checks.py) to reproduce
them; invocation details are in the [mart README](../database/Mart/README.md).

The dataset is currently fixed, so no scheduled refresh is needed. Rerun the
routine after approved fact additions or corrections, while fact loading is
idle. Refreshing the mart does not regenerate forecasts; downstream modeling
must be rerun separately when its inputs change.

## Derived lineage and query-source notes

The mart has foreign keys to `ports`, `commodities` and `time_periods`, and
**no direct foreign key to `trade_flows`**. Each summary derives from multiple
fact rows, so its lineage is expressed by the common port, commodity and period
keys, the aggregation SQL and the reconciliation evidence. For source lineage,
join matching facts to `source_files` using `source_file_id`, and then to
`pipeline_runs` using the source's `run_id`.

| Question | Query source |
| --- | --- |
| How does monthly import value change for a port and commodity? | `port_commodity_monthly` with its three dimensions |
| What monthly series should feed forecasts or anomaly models? | `port_commodity_monthly`; keep `summary_id` with each observation |
| Which countries contributed, and how much did each contribute? | `trade_flows` joined to `countries` and the relevant dimensions |
| Which source files and loading runs produced a summary? | Match `trade_flows` on the summary's three keys, then join `source_files` and `pipeline_runs` |

For monthly trends, use the mart directly. This example selects port code 2704
and HS2 code 84; change the codes to inspect another series:

```sql
SELECT m.summary_id, p.port_code, h.hs2_code,
       t.report_year, t.report_month,
       m.total_general_import_value,
       m.total_vessel_shipping_weight_kg,
       m.observed_country_count, m.vessel_weight_observed_count
FROM port_commodity_monthly m
JOIN ports p ON p.port_id = m.port_id
JOIN commodities h ON h.commodity_id = m.commodity_id
JOIN time_periods t ON t.period_id = m.period_id
WHERE p.port_code = '2704' AND h.hs2_code = '84'
ORDER BY t.report_year, t.report_month;
```

For country detail, use the facts. This example explains January 2019 for the
same port and commodity:

```sql
SELECT c.country_code, c.country_name,
       f.general_import_value_usd, f.vessel_shipping_weight_kg,
       f.air_shipping_weight_kg, f.containerized_vessel_shipping_weight_kg
FROM trade_flows f
JOIN ports p ON p.port_id = f.port_id
JOIN commodities h ON h.commodity_id = f.commodity_id
JOIN time_periods t ON t.period_id = f.period_id
JOIN countries c ON c.country_id = f.country_id
WHERE p.port_code = '2704' AND h.hs2_code = '84'
  AND t.report_year = 2019 AND t.report_month = 1
ORDER BY c.country_code;
```

Joining a summary to its country facts repeats the summary once per matching
fact. Do not sum mart totals after that join, because that would count the same
monthly total multiple times. Country totals must be calculated from facts.
