# Phase 3 schema review

Reviewed on 2026-11-07, America/Los_Angeles.

**Follow-up:** This is the historical review of the original schema below.
Commit `618d804` addresses its four guard findings with weight/count checks,
same-run quality/source foreign keys, UTC defaults and connection helpers, and
anomaly residual-direction checks. Five focused offline tests and 21 isolated
MySQL 8.4.11 tests passed for the fixes, including the upgrade path. The local
dictionary has since been reconciled and the database README updated. An ER
diagram, normalization notes, and the Phase 4 loader remain pending. These code
changes do not mean the migration was applied to the actual project database.
See [database instructions](../database/README.md) for the current schema rules
and migration procedure; the findings and line references below describe the
older reviewed version.

Reviewed shared commit `fa2f6a045aa6963aab1c426ae95976cbe6b0d9bd` and the
unchanged 12 SQL scripts under `database/Create/`. The Phase 3 scripts were
introduced in commit `5fae16568584b6706f5b4bc448084ed59a7f6a0e`.
The latest shared dictionary was read directly from `origin/master`, because
the preserved local working copy is older and lacks its Phase 3 appendix.

## Overall result

The core schema is viable. All 12 scripts execute successfully, in numeric
order, on MySQL Community Server **8.4.11**. The saved **259 genuine pilot
records** fit the tables and aggregate into the monthly mart.

The review used a disposable, socket-only MySQL instance with its own temporary
data directory. It did not read `.env`, access the existing project database,
alter the teammate's SQL, execute a historical download, or push changes.
The temporary instance was stopped and its data directory removed afterward.
This test load is review evidence; it does not complete the project's Phase 4
load into the actual local database.

There are three integrity/loading issues to address, plus one scoring check
to implement before Phase 9. These are focused guards; a schema redesign is
not indicated for the stated historical forecasting/anomaly MVP.

## Findings

### P2: Monthly weight totals can contradict their observation counts

Location: `database/Create/08_create_port_commodity_monthly.sql`, lines 23–40.

The checks limit counts and require nonnegative weights but do not connect a
weight total's nullability to its corresponding observation count. Both of
these inconsistent updates succeeded in the disposable instance:

```sql
UPDATE port_commodity_monthly
SET vessel_weight_observed_count = 0,
    total_vessel_shipping_weight_kg = 100
WHERE summary_id = 1;

UPDATE port_commodity_monthly
SET vessel_weight_observed_count = 1,
    total_vessel_shipping_weight_kg = NULL
WHERE summary_id = 1;
```

This permits a report to say that no vessel weights were observed while
presenting a known numeric total, or vice versa. The shared dictionary labels
the totals as sums of observed weights and says fully missing weights remain
NULL. Add a consistency constraint for each of vessel, air, and containerized
vessel weight, or enforce and test the same rule in the mart builder. For
example, the vessel rule can be:

```sql
CHECK (
    (vessel_weight_observed_count = 0
        AND total_vessel_shipping_weight_kg IS NULL)
    OR
    (vessel_weight_observed_count > 0
        AND total_vessel_shipping_weight_kg IS NOT NULL)
)
```

Use explicit `IS NULL` / `IS NOT NULL` conditions: a MySQL CHECK accepts an
UNKNOWN result, so a nullable comparison alone is insufficient.
[MySQL CHECK documentation](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html).

### P2: Quality results can be assigned to a source from a different run

Location: `database/Create/11_create_data_quality_results.sql`, lines 14–22.

`run_id` and `source_file_id` have independent foreign keys. An insert using
the ID of run B and a source file belonging to run A succeeded. Both referenced
rows exist, so the current keys accept the contradictory audit relationship.

The shared dictionary already acknowledges this and requires the application
to check that the run matches. That guard has not yet been implemented in a
loader. Before Phase 4 writes audit rows, either add a tested same-run check
in the loader or enforce the pair with an appropriate composite foreign key.
Keep source_file_id nullable for checks covering the whole run.

### P2: UTC defaults depend on loader connection configuration

Location: `database/Create/05_create_pipeline_runs.sql`, line 17, and the
corresponding CURRENT_TIMESTAMP defaults in the other scripts.

The schema and dictionary describe audit times as UTC, but DATETIME does not
store a time zone and CURRENT_TIMESTAMP follows the session clock. Setting
the disposable connection to `-08:00` and inserting a default run timestamp
stored a value eight hours behind UTC. Therefore two differently configured
computers can write inconsistent audit timestamps.

The dictionary correctly calls UTC a convention rather than an automatic
guarantee. Make that convention operational: configure every writing connection
with `SET SESSION time_zone = '+00:00'`, and normalize explicitly supplied
timestamps to UTC. Add one connection/default-time test when implementing the
loader. The CREATE scripts alone cannot configure future connections.
[MySQL time-zone documentation](https://dev.mysql.com/doc/refman/8.4/en/time-zone-support.html).

### P3: Anomaly direction can contradict the residual

Location: `database/Create/10_create_flow_anomalies.sql`, lines 17–28.

The existing checks correctly pair the anomaly flag with normal/high/low, but
they still accept `direction='high', is_anomaly=1, residual=-10`. The project
defines residual as actual minus expected, so a high/low classification must
be checked against that definition and the chosen thresholds.

The dictionary already delegates residual/direction consistency to application
code. Implement and test that guard in Phase 9, or add matching SQL checks once
the scoring rule is fixed. Do not impose a nonnegative anomaly_score constraint
until deciding whether the score itself is signed or absolute.

## What is correct

- Exactly the 12 agreed permanent tables; no extra conceptual staging table.
- Compatible foreign-key types and a valid creation order.
- Unique port, country, HS2, and year-month dimensions.
- Unique country-level monthly trade keys and port-HS2-month summary keys.
- Source-file foreign keys on facts; source LAST_UPDATE is stored in source_files
  as text and can preserve the source token `0`.
- Exact integer USD and kg fact measures, separate transport weights, nullable
  missing weights, and nonnegativity checks. Containerized vessel weight is not
  added to vessel weight or hard-clipped by an unexplained constraint.
- Wider exact aggregate columns and counts of observed countries/weights.
- Named prediction bounds, unique summary/model forecasts, paired/ordered bounds.
- Actual-value snapshots and at most one anomaly per forecast.
- JSON types for request parameters and rejected raw records.
- No direct foreign key from facts to the derived monthly mart, matching the plan.
- Only required primary, unique, and foreign-key-supporting indexes initially;
  analytical index choices can be tested later in Phase 11.

## Remaining Phase 3 deliverables and integration notes

1. **ER diagram and normalization notes remain pending.** The teammate's shared
   checklist correctly marks 3.10 and 3.12 Pending. Provide the diagram with
   optional child cardinalities and a short functional-dependency/1NF/2NF review.
2. **Constraint test evidence should be shared.** The dictionary reports prior
   evidence only for invalid-month and duplicate-period tests and explicitly
   says the remaining tests were not yet confirmed. Several checklist rows name
   duplicate/lineage/JSON tests as completion evidence. This review now supplies
   additional local test evidence, but it is not a committed automated test suite.
3. **Operational staging DDL is not in this copy.** The dictionary records the
   intended design and excludes staging from the 12 permanent conceptual tables.
   Implement the temporary/operational table when building the Phase 4 loader.
4. **The shared dictionary is newer than the local one.** Its Phase 3 appendix
   exists on GitHub, including all table columns, types, nullability, defaults,
   and known loading contracts. Reconcile the local edit before committing it
   so that the appendix is preserved. It was not overwritten during this review.
5. **database/README.md is stale.** Lines 14–15 still say table DDL does not exist.
   Update the run order and validation status when sharing the final Phase 3 work.
6. **Future targets need an explicit scope decision.** Forecasts currently require
   an existing monthly summary with a non-NULL observed value and at least one
   observed country. This fits historical evaluation/anomaly scoring in the
   proposal. If predicting months before actual observations exist is added,
   agree a target-key design first; do not invent zero-valued mart rows. This is
   already noted in the shared dictionary and is not a blocker for the current
   historical MVP.

## Validation performed

- MySQL Community Server 8.4.11; all 12 scripts ran unchanged.
- All 259 real pilot records loaded into the disposable fact table; monthly
  aggregation succeeded.
- **33 normal valid-input/constraint checks passed**, covering dimension and
  business-key uniqueness, month bounds, all five fact foreign keys, negative
  measures, NULL versus zero weights, source/run linkage, JSON syntax, monthly
  count bounds, forecast uniqueness/bounds, and anomaly uniqueness/flag rules.
- **Four separate gap demonstrations** succeeded: cross-run quality lineage,
  both contradictory weight-count/null combinations, and high/negative residual.
- A separate timezone check reproduced the eight-hour offset under a `-08:00`
  session. These gap demonstrations are not claims that the invalid states
  should be accepted.

Local evidence is under ignored `reports/generated/phase3_review/`:

- `check_schema.py`: disposable-server review procedure.
- `results.json`: per-case outcomes and reviewed DDL hashes.
- `temporary_server.log`: confirms temporary-server startup and clean shutdown.

The source SQL and the user's pre-existing working edits were left unchanged.
