# Phase 4.4 pilot loader verification

Status: **Phase 4.4 complete: pilot loaded into local MySQL**.
Reviewed 2026-11-08 (America/Los_Angeles).

The loader, staging DDL, unknown-response-size migration and setup instructions
are implemented. The actual 2,234-record pilot passed loading and full
key/measure comparison in both a disposable MySQL 8.4.11 instance and the
configured local `supplychain` database. The user completed the administrator
schema setup; both local load executions then succeeded with `scfm_app`.

[The load results manifest](phase4_load_results.json) records both execution
reports, run/source IDs, per-batch outcomes, database counts and verification
results. No database dump, credentials or generated datasets are included.

## Implementation

- `pipeline/load_pilot.py` verifies the fixed nine batches and all 27 file
  hashes against `phase4_extraction_results.json` before database access.
- The loader makes no API calls or schema changes. Preview is offline;
  `--execute --limit 1` loads the first batch and `--execute` loads all nine.
- One InnoDB transaction per batch contains source metadata, operational
  staging, needed dimensions, facts and quality checks. Unexpected failure
  rolls back that batch; earlier commits survive. Run status persists separately.
- Facts are read from staging. Exact DECIMAL measures, missing/zero distinctions,
  UTC timestamps, same-run lineage, source update tokens and source hashes
  are preserved. Identical existing facts are skipped; conflicts stop the batch.
- Unchanged facts keep their previous source reference and load timestamp.
  Source/staging/quality audit records can grow on a new execution.
- `stage_trade_flows` is an operational table outside the 12 conceptual entities.
  It retains validated batch rows for auditing and needs no app DELETE/DDL grant.
- Migration 002 permits NULL `source_files.response_size_bytes` for unmeasured
  HTTP sizes. Fresh CREATE scripts include this change. Known stored byte values
  survive migration; saved JSON file bytes are logged separately.

## Verification

The offline suite passed 60 tests with four opt-in database classes skipped.
The isolated MySQL suite passed 32 tests, including the empty-database setup
guard for both fresh and existing schemas.
Coverage includes:

- Corrected fresh schema and original Phase 3 upgrade regressions.
- Hash tampering and duplicate/expanded batch plans refused before connecting.
- Loading with only SELECT, INSERT and UPDATE privileges.
- All-writes failure injection rolls back source, staging, dimensions, facts
  and quality rows while retaining a sanitized failed-run record.
- A later failed batch preserves an earlier committed batch.
- Synthetic exact 20-digit values, missing weights, reported zero and UTC
  conversion, including preservation of the source token `0`.
- Same-run audit foreign keys, identical fact reloads, conflicting fact
  rollback and preservation of existing known response-size measurements.
- Actual local pilot in disposable MySQL: 259 facts inserted first, then 1,975
  inserted and 259 identified as unchanged across all nine batches. All 2,234
  fact keys and all four measures matched the reviewed input records.

The isolated test server used a temporary data directory and private Unix
socket, with network listeners disabled. It read no `.env` and did not modify
the user's project database. Synthetic rerun checks do not complete the
separate Phase 4.6 project-database reload comparison.

## Local database prerequisite and execution

The configured project user has SELECT, INSERT and UPDATE privileges, but no
table-creation privilege. The initial local database inspection found zero
tables. The user performed the prepared administrator setup in their terminal:

```bash
bash database/setup_phase4_empty.sh
```

The script prompts privately for an administrator password, creates the agreed
12 corrected tables plus staging, and stops before permanent DDL if tables
already exist. An error can leave partially created tables because DDL commits
implicitly; inspect the error and schema before retrying. Existing schemas
use the documented migrations rather than this empty-database setup.

After the corrected schema and staging passed readiness checks, these commands
were executed successfully with the project user's ignored `.env` settings:

```bash
python -m pipeline.load_pilot
python -m pipeline.load_pilot --execute --limit 1
python -m pipeline.load_pilot --execute
```

Per-execution evidence is saved under
`reports/generated/phase4/mysql_load/`.

| Execution | Run ID | Input rows | Staged rows | Inserted facts | Unchanged facts |
| --- | ---: | ---: | ---: | ---: | ---: |
| First Los Angeles batch | 1 | 259 | 259 | 259 | 0 |
| Nine-batch pilot | 2 | 2,234 | 2,234 | 1,975 | 259 |

Both runs have status `success`, with zero excluded/rejected rows. The source
file IDs and batch counts are in the results manifest. These successful inputs
produced no SQL rejection rows. Batch-level failure and conflict rollback were
tested in disposable MySQL, not injected into the project database.

## Local verification results

- `trade_flows`: **2,234 unique facts**. Every joined business key and all four
  measure values matched the reviewed inputs exactly.
- Dimensions: **3 ports, 15 countries, 20 HS2 groups, 3 monthly periods**.
- Audit: **2 pipeline runs, 10 source records, 20 passing quality results**.
- Operational staging: **2,493 rows**, because it retains 259 from run 1 and
  2,234 from run 2. Audit/staging growth is intentional; facts are not duplicated.
- Run 2's first source has 259 unchanged facts that retain their run 1 source
  references. The new run still records its own source and staging evidence.
- All ten source records have NULL HTTP response sizes, reflecting unmeasured
  observations; saved raw file sizes are recorded separately in quality details.
- No cross-run quality/source references. The writing session was UTC with
  autocommit disabled, and foreign-key and Phase 3 integrity checks remained on.
- Monthly summaries, forecasts and anomalies remain empty for their later phases.

The original extraction manifest records its earlier extraction-only checkpoint;
its historical `mysql_loaded=false` is not rewritten. The newer load manifest
here records the successful database load.

**Phase 4.4 is complete.** Detailed Phase 4.5 reconciliation, the all-nine-batch
Phase 4.6 project reload comparison and the final pilot report remain separate
work. The first-batch overlap check and isolated rerun tests do not substitute
for the Phase 4.6 comparison of the entire local pilot before and after reload.
