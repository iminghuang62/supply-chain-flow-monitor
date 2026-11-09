# Phase 4.6 full pilot reload verification

Status: **COMPLETE**. Verified 2026-11-08 (America/Los_Angeles).
The existing loader reprocessed all nine reviewed batches in MySQL run
**3**, using only saved input files. It reported **0 inserted**
and **2234 unchanged facts**. No Census requests,
schema changes, deletes or fact replacements were performed.

[Machine-readable results](phase4_rerun_results.json) include the new execution
report, exact snapshot file hashes and all comparison outcomes. The full
before/after snapshots are ignored local artifacts, not committed datasets.

## Exact fact and dimension comparison

There were **2234 facts before** and **2234 after**.
Every fact column was compared after stable sorting, including business keys,
all four exact measures, dimension IDs, flow_id, source_file_id and loaded_at
with microsecond precision. NULL remains distinct from reported zero. Dimension
IDs and labels were compared as complete sorted rows. Existing audit rows were
also checked for changes.

Fact SHA-256 before: `827d1e0b9aad88fe69fe23b7403783e3f7a3af4717830731dfac0a1d0468b70e`.

Fact SHA-256 after: `827d1e0b9aad88fe69fe23b7403783e3f7a3af4717830731dfac0a1d0468b70e`.

- `all_fact_columns_unchanged`: **PASS**.
- `fact_count_unchanged`: **PASS**.
- `dimension_rows_and_ids_unchanged`: **PASS**.
- `prior_audit_rows_unchanged`: **PASS**.
- `successful_nine_batch_reload`: **PASS**.
- `zero_inserted_all_unchanged`: **PASS**.
- `new_run_audit_growth_explained`: **PASS**.
- `new_run_and_existing_baseline_reconcile`: **PASS**.

## Audit growth

| Table | Before | After | Increase |
| --- | ---: | ---: | ---: |
| `pipeline_runs` | 2 | 3 | 1 |
| `source_files` | 10 | 19 | 9 |
| `stage_trade_flows` | 2493 | 4727 | 2234 |
| `trade_flows` | 2234 | 2234 | 0 |
| `data_quality_results` | 20 | 38 | 18 |
| `rejected_records` | 0 | 0 | 0 |

The reload creates one successful run, nine source records, one staging row per
input record and two quality results per source. Existing facts retain their
original source references and load timestamps. Audit/staging growth records
the new execution and does not duplicate trade facts.

Both the old baseline and new execution were reconciled against the saved
files and database. Unexplained differences before: **0**;
after: **0**. The post-reload
audit includes the new run's sources, staging, quality results and rejection
counts, rather than only rechecking the earlier Phase 4.4 checkpoint.

## Method and reproduction

`pipeline/verify_pilot_reload.py` verifies all 27 input hashes and the original
load reports before connecting. It takes a MySQL-enforced read-only consistent
snapshot before and after the reload, and uses the existing transactional
loader between snapshots. The snapshots' DATETIME strings describe stored UTC
values; exact DECIMAL values are serialized as strings without float conversion.
Historical Phase 4.3, 4.4 and 4.5 evidence was preserved.

Preview offline:

```bash
python -m pipeline.verify_pilot_reload
```

An explicit repeat performs another actual reload and creates another audit run:

```bash
python -m pipeline.verify_pilot_reload --execute
```

Each execution saves unique snapshots under `reports/generated/phase4/rerun/`
and regenerates the small public report/results files. A comparison failure
leaves a failed result and nonzero exit status. A failed loader execution saves
its sanitized report; previously committed batches are preserved according to
the existing loader's transaction rules. Stop other project writers while
running this comparison so their work is not mixed with the observed changes.

Phase 4.7's consolidated pilot report and full-run estimates remain pending.
