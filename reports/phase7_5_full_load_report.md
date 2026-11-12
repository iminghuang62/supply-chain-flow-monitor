# Phase 7.5 final MySQL load report

**PASS:** the approved full load remains reconciled. This read-only report was
measured at 2026-11-12T07:03:58.707127+00:00 against MySQL 8.4.11.
The exact Phase 7 row counts and run statuses match the Phase 7.4 reconciliation.

## Load and lineage

| Outcome | Count |
| --- | ---: |
| Approved source batches / Phase 7 source rows | 1,260 / 1,260 |
| Raw / accepted / staged rows | 325,287 / 325,287 / 325,287 |
| Excluded / rejected rows | 0 / 0 |
| New facts / unchanged pilot facts | 323,053 / 2,234 |
| Final unique facts | 325,287 |
| Phase 7 quality results | 13,860 |

The 323,053 new facts link to Phase 7 source files; the 2,234
unchanged facts retain their Phase 4 pilot source references. The Phase 7.4
[exact reconciliation](phase7_4_reconciliation_verification.md) checked every approved key, measure,
source path and quality rule, including the unchanged rerun fingerprint
`38308a65cd4765bc9b7ee8d0024d3688021297f0c45e0f415f6778740ad0172e`.

Phase 7 had 3 successful runs and
one deliberate failed rollback test (run 4).
That test left no source, staging or quality rows. There are no unresolved
Phase 6 rejections. The load used saved approved files and made no Census API
requests. The isolated conflict test rejected an unapproved historical change.

## MySQL storage at this snapshot

Exact row counts below use `COUNT(*)`. Storage comes from
`information_schema.tables`: `DATA_LENGTH` includes the InnoDB clustered index,
and `INDEX_LENGTH` represents secondary indexes. These are allocated-space
estimates, not exact file sizes or per-index byte counts. `TABLE_ROWS` is also
an estimate and is recorded only in the structured results.

| Table | Exact rows | Data MiB | Secondary indexes MiB |
| --- | ---: | ---: | ---: |
| `ports` | 15 | 0.02 | 0.02 |
| `countries` | 15 | 0.02 | 0.02 |
| `commodities` | 20 | 0.02 | 0.02 |
| `time_periods` | 84 | 0.02 | 0.02 |
| `pipeline_runs` | 7 | 0.02 | 0.00 |
| `source_files` | 1,279 | 1.52 | 0.22 |
| `trade_flows` | 325,287 | 32.56 | 43.61 |
| `port_commodity_monthly` | 0 | 0.02 | 0.05 |
| `flow_forecasts` | 0 | 0.02 | 0.02 |
| `flow_anomalies` | 0 | 0.02 | 0.02 |
| `data_quality_results` | 13,898 | 1.52 | 0.70 |
| `rejected_records` | 0 | 0.02 | 0.02 |
| `stage_trade_flows` | 330,014 | 36.58 | 18.06 |
| **Total** | **670,619** | **72.31** | **62.75** |

Estimated allocated data plus secondary index space: **135.06 MiB**.
This includes the operational staging table and historical pilot/audit rows.
It excludes MySQL logs, temporary space, and filesystem overhead.

### Fact and staging indexes

| Table | Index | Type | Columns in order |
| --- | --- | --- | --- |
| `stage_trade_flows` | `PRIMARY` | unique BTREE | `stage_id` |
| `stage_trade_flows` | `fk_stage_source_run` | nonunique BTREE | `source_file_id`, `run_id` |
| `stage_trade_flows` | `uq_stage_source_row` | unique BTREE | `source_file_id`, `source_row_number` |
| `trade_flows` | `PRIMARY` | unique BTREE | `flow_id` |
| `trade_flows` | `fk_trade_commodity` | nonunique BTREE | `commodity_id` |
| `trade_flows` | `fk_trade_country` | nonunique BTREE | `country_id` |
| `trade_flows` | `fk_trade_period` | nonunique BTREE | `period_id` |
| `trade_flows` | `fk_trade_source` | nonunique BTREE | `source_file_id` |
| `trade_flows` | `uq_trade_business_key` | unique BTREE | `port_id`, `country_id`, `commodity_id`, `period_id` |

The structured [results](phase7_5_full_load_results.json) list every table and
index. Phase 11 can compare these baseline indexes with actual query plans and
measured performance. No index was added or changed here.
