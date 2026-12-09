# Database

The 12 MySQL 8.4 CREATE scripts are under `Create/`. Execute them in numeric
order using an administrator or migration account after creating `supplychain`.
The restricted `scfm_app` account is for application data access, not schema
changes. Local server files and dumps stay in the ignored `local/` and `dumps/`
folders. Creating tables does not load the historical dataset.

## Fresh database

Create the empty `supplychain` database, then run `01_create_ports.sql` through
`12_create_rejected_records.sql`. The scripts deliberately fail if tables
already exist. Do not rerun them against an existing schema or run the upgrade
migration after these corrected CREATE scripts.

The schema keeps the agreed 12 permanent conceptual tables. Operational staging
is separate and is implemented by the Phase 4 loader. The [ER diagram](ERD.md)
shows all 13 physical tables and their declared foreign keys; it describes
schema structure, not current table population. The final report explains the
fact grain, keys, normalization choices, and derived monthly mart.

## Upgrade an original Phase 3 database

This branch includes a one-time upgrade for the original schema from commit
`fa2f6a0`. It has not been applied to your existing local database.

1. Back up the database and pause writing processes.
2. Run the read-only preflight and require all three `inconsistent_rows` counts
   to be zero:

```bash
mysql --protocol=TCP -h 127.0.0.1 -u root -p < database/Migrations/001_phase3_preflight.sql
```

3. If a check finds inconsistent records, investigate their source and correct
   the data deliberately before proceeding. Do not invent zero weights or
   remove audit records just to satisfy a constraint.
4. Apply the upgrade once using your migration/admin account:

```bash
mysql --protocol=TCP -h 127.0.0.1 -u root -p < database/Migrations/001_phase3_integrity.sql
```

MySQL DDL commits implicitly. If an upgrade statement fails, inspect the
current `SHOW CREATE TABLE` definitions before retrying; prior successful
statements are not rolled back. If your tables were manually changed from the
original scripts, compare them before using this migration. Existing stored
values and timestamps are preserved. Historical timestamps recorded in a
non-UTC zone require a separately reviewed correction based on their origin;
this migration does not guess their zone.

## Integrity rules

- Each weight total is NULL exactly when its observed-weight count is zero.
  A reported numeric zero is a valid observed weight and requires a positive
  count. Counts cannot exceed the number of observed countries.
- Quality checks with a source file must use that source's run ID. The composite
  foreign key references the explicit unique parent pair `(source_file_id,
  run_id)`. A NULL source ID still supports checks for a whole run. These
  constraint-supporting indexes are part of the Phase 11 baseline.
- Anomalies marked `high` require a positive residual; `low` requires a negative
  residual. `normal` may have a nonzero residual below the scoring threshold.
  The Phase 9 application must still calculate residual as actual minus the
  stored prediction and apply its documented model-specific thresholds. No
  constraint assumes that the anomaly score itself must be nonnegative.
- Automatic DATETIME defaults explicitly use `(UTC_TIMESTAMP(6))`, so they
  produce UTC even when a client uses a different session timezone.
- `source_files.response_size_bytes` is the original HTTP response size. NULL
  means unmeasured, including the existing Phase 4 cache. Saved JSON file sizes
  are recorded separately in loader evidence; they are not HTTP measurements.

## Phase 4 pilot loading

`pipeline/load_pilot.py` verifies the nine exact inputs and all 27 file hashes
against `reports/phase4_extraction_results.json` before database access. It
performs no API calls or DDL. Preview with the agreed environment active:

```bash
python -m pipeline.load_pilot
```

For the inspected empty local `supplychain` database, an administrator creates
the corrected 12 tables and operational staging once:

```bash
bash database/setup_phase4_empty.sh
```

Run this interactively: the MySQL client prompts for the administrator password
without storing it in the script. The default client is
`/usr/local/mysql/bin/mysql` and administrator is `root`; override with
`SCFM_MYSQL_BIN` and `SCFM_ADMIN_USER` if needed. A temporary CHECK guard aborts
before permanent DDL when any table already exists. Do not use `--force`.
DDL commits implicitly; inspect the schema after any setup error before retrying.
This setup does not change users or grants. The existing project's SELECT,
INSERT and UPDATE privileges suffice for loader DML.

For an existing corrected Phase 3 schema, apply
`Migrations/002_allow_unknown_response_size.sql` once with an administrator
and create `Staging/01_create_stage_trade_flows.sql` if it is absent. Original
Phase 3 schemas need migration 001/preflight first. Fresh corrected CREATE
scripts already allow unknown sizes and do not need either migration.

Then load the first batch and expand to the nine-batch pilot:

```bash
python -m pipeline.load_pilot --execute --limit 1
python -m pipeline.load_pilot --execute
```

The first batch has 259 records. On an initially empty fact table, the first
command inserts 259 and the second inserts the other 1,975 while identifying
259 unchanged facts: 2,234 unique facts altogether. Existing different values
stop and roll back the affected batch instead of overwriting them.

Each batch uses one InnoDB transaction containing source lineage, staging,
dimension inserts, fact inserts and source-level quality results. A failed
batch is rolled back; earlier committed batches remain. The run audit is
committed before loading and updated to success/failed afterward. Messages
omit private exception details. The loader never disables foreign keys.

`stage_trade_flows` retains validated rows by source/run with a composite
foreign key to `source_files`; it is an operational table, outside the agreed
12 conceptual entities. Keeping its rows supports the pilot audit without
DELETE privileges or transactional TRUNCATE statements. Future retention
management is separate work. Unchanged facts preserve their existing source
reference and loaded timestamp while the new run still gets its own source
and staging records. Source LAST_UPDATE text (including `0`) is preserved.

This loader validates batches as a whole. Invalid inputs fail before loading;
unexpected SQL errors roll back that batch. It does not silently filter rows
or invent row-level rejection records for a batch that never committed.
Persisted row-level rejections, when present, are checked by the separate
reconciliation command below.

Phase 4.5 reconciliation is implemented separately by
`python -m pipeline.reconcile_pilot`; see the
[completed reconciliation report](../reports/phase4_reconciliation.md).
It verifies files, staging, fact keys/values and audits in a consistent
read-only snapshot. No rejection rows occurred in this pilot. Whole-batch
validation failures and rolled-back SQL batches are distinct from persisted
row-level rejections; unexplained rejection rows or failed run audits fail
reconciliation and require investigation.

Phase 4.6's [full pilot reload comparison](../reports/phase4_rerun_verification.md)
passed on the configured local database. Reproduce the offline preview with
`python -m pipeline.verify_pilot_reload`. Adding `--execute` performs another
real nine-batch reload and creates new audit records. It captures exact fact
and dimension snapshots, verifies the baseline, uses the existing loader, then
compares all fact columns (including IDs, source references and loaded_at),
dimensions and retained audit rows. It reconciles the newly created run as
well as the original baseline. Stop other writers during this comparison.
Snapshots and reload logs stay under ignored `reports/generated/phase4/rerun/`;
the small public report records their hashes and outcomes.

Per-execution reports go under ignored `reports/generated/phase4/mysql_load/`.
SQL quality results include raw file sizes, source-update tokens and flags.
Missing weights become NULL; reported zeros stay zero; measures use exact
DECIMAL(20,0) values. The writing helper sets UTC and explicit transactions.

## Writing connections and supplied timestamps

Future loaders and scoring jobs should use the shared connection helper.
The caller loads their own ignored `.env`; importing this module reads no
credentials and opens no connection.

```python
from datetime import datetime, timezone
from dotenv import load_dotenv
from pipeline.mysql_connection import connect_project_database, mysql_utc

load_dotenv()  # Run from the project root, or pass its explicit .env path.
with connect_project_database() as connection:
    try:
        with connection.cursor() as cursor:
            # Supply real parameterized INSERT/UPDATE statements here.
            retrieved_at = mysql_utc(datetime.now(timezone.utc))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
```

The helper establishes `time_zone='+00:00'`, disables autocommit, and validates
required settings without printing their values. Use `mysql_utc()` for externally
supplied timezone-aware datetimes; it converts them to UTC for DATETIME storage
and rejects naive inputs. Retain source LAST_UPDATE tokens such as `0` as text
in `source_files`; do not pass them to the datetime conversion helper.

## Verification

Offline tests, including connection/timestamp conversion checks:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

The database integration classes are skipped in an ordinary offline run.
To test both a fresh schema and the one-time upgrade using an isolated MySQL
8.4 server:

```bash
python tests/run_database_checks.py --mysqld /usr/local/mysql/bin/mysqld
```

Choose the path to your MySQL 8.4 binary on other installations. The runner
initializes a temporary data directory and a private Unix socket with TCP and
MySQL X networking disabled. It does not read `.env` or connect to your project
server. Temporary databases use unique names, and the server/data directory are
removed after the tests. The legacy SQL fixture is frozen solely to verify
migration behavior; it must not be used to initialize a new project database.

The suite tests all three weight/count pairs, same-run lineage on inserts and
updates, whole-run quality checks, anomaly directions including normal nonzero
residuals, UTC defaults for every audit table under a non-UTC session, real
connection initialization, aware-datetime round trips, preservation of existing
rows during upgrade, and the original uniqueness/foreign-key/JSON safeguards.

See [the data dictionary](../DATA_DICTIONARY.md) for all column types, units,
nullability, and defaults. Value is USD; separate transport weights are kg.
Containerized-vessel weight overlaps vessel weight and must not be added to it.

References: [MySQL default expressions](https://dev.mysql.com/doc/refman/8.4/en/data-type-defaults.html),
[foreign keys](https://dev.mysql.com/doc/refman/8.4/en/create-table-foreign-keys.html),
[CHECK constraints](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html),
and [session timezones](https://dev.mysql.com/doc/refman/8.4/en/time-zone-support.html).
