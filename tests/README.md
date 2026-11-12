# Tests

Use small fixtures for offline pipeline and analytics checks. Live API checks
should be explicitly invoked and read credentials from environment variables.

Run the offline port-ranking tests from the project root:

```bash
python -m unittest discover -s tests -p 'test_rank_ports.py'
```

These tests cover duplicate and invalid-value rejection, national-total
reconciliation, integer precision, selection-window enforcement, output files,
and cached offline reruns. Synthetic data stays inside temporary directories.

Run the port, HS2, and country ranking checks together:

```bash
python -m unittest discover -s tests -p 'test_rank_*.py'
```

HS2 checks also cover aggregation levels, country totals, leading-zero and
special chapter codes, port-month reconciliation, baseline hash protection,
and sanitized network errors.

Country checks also cover Schedule C codes, exclusion of world totals,
December-only YTD values, country-detail and monthly-baseline agreement,
exact 15-country selection, ties, coverage denominators, offline reproduction,
and source-hash protection.

Frozen-scope checks run independently with:

```bash
python -m unittest discover -s tests -p 'test_frozen_scope.py'
```

They verify immutable membership, date bounds, checksums, source drift,
non-overwriting reruns, incomplete artifact pairs, standalone loading, version
preservation, and matching a model's expected scope hash.

Monthly extraction safeguards run independently with:

```bash
python -m unittest discover -s tests -p 'test_extract_mvp.py'
```

They check all 1,260 planned requests, explicit selected-only predicates,
offline previews, invalid selectors, rejection before saving, repeated headers,
duplicate keys, exact integers, null/zero weights, cache integrity, safe retries,
secret-free artifacts, explicit no-data handling, and partial-run reporting.
They use fake responses in temporary directories and make no API calls.

Run all offline tests, including ranking, freezing, and extraction, with:

```bash
python -m unittest discover -s tests -p 'test_*.py'
```

This pattern excludes the manually invoked MySQL smoke test.

`test_quality_reconciliation.py` checks Phase 6.6 final row outcomes, warnings,
no-data responses, altered source files, missing or repeated row evidence, and
incorrect candidate counts. Fixtures run offline and never write to MySQL.

`test_quality_approval.py` checks Phase 6.7 input approval, warning handling,
rejection gates, changed audit evidence, changed source files and no-data
batches. Its temporary fixtures use no credentials, API or MySQL.

`test_full_load_preflight.py` checks Phase 7.1 approved-file hashes, frozen
batch coverage, duplicate keys, NULL versus zero, dimension-label conflicts,
unexpected existing facts and stop-before-database behavior. The tests use
temporary files and fake existing facts; the real preflight additionally reads
the local MySQL schema and facts in a read-only transaction.

`test_full_loader.py` checks Phase 7.2's one-batch input binding, exact values,
NULL versus zero, source metadata, quality rules, tamper rejection and preview
without secrets or MySQL. The live one-batch and rollback results are recorded
in the Phase 7.2 report. `test_database_full_loader.py` checks staging, same-run
quality lineage, rejection insertion and whole-batch rollback in a disposable
MySQL instance.

`test_run_full_load.py` checks the Phase 7.3 rule index and credential-free
preview. The isolated MySQL loader tests also verify that resume accepts a
completed batch only when its staging and quality evidence matches approval.
The Phase 7.4 isolated MySQL tests also reject a conflicting historical fact
without overwriting it and detect a corrupted fact during full reconciliation.

`test_mysql_connection.py` checks UTC connection initialization and timestamp
conversion offline. Database schema regressions are opt-in; their classes
are skipped in the ordinary offline run. To test fresh CREATE scripts and an
upgrade of the original Phase 3 schema in a disposable MySQL 8.4 instance:

```bash
python tests/run_database_checks.py --mysqld /usr/local/mysql/bin/mysqld
```

Adjust the binary path for your installation. The runner uses its own temporary
data directory and Unix socket, disables network listeners, and never reads
`.env` or touches the project database. See [database instructions](../database/README.md)
for regression coverage and the separate, manually applied upgrade procedure.

`test_database_pilot.py` includes offline manifest/tamper checks and opt-in
isolated MySQL tests for staging-to-fact loading, full batch rollback after
writes, preservation of earlier committed batches, precision, NULL versus
zero, UTC conversion, same-run lineage, conflicting existing facts, unchanged
reloads and migration 002. It uses a restricted SELECT/INSERT/UPDATE test user.
When the local ignored Phase 4 cache is available, it also loads the actual
2,234-record pilot into a disposable database and compares every fact key and
measure to the reviewed inputs. That real-cache test is skipped when those
local files are absent; synthetic transaction tests remain available.

`test_database_reconciliation.py` tests independent Phase 4.5 checks for
same-count value corruption, NULL/zero substitution, missing/unexpected/duplicate
fact keys, altered staging rows, wrong-run references, misleading counters,
source mismatches, failed runs and unexplained rejections. Its isolated MySQL
test revokes write privileges after loading fixtures, then reconciles with a
SELECT-only user and compares all database rows before and after. No project
data is modified by these tests.

`test_database_reload.py` tests Phase 4.6 comparisons for exact decimals,
NULL/zero substitutions, changed values/IDs/source references/timestamp
microseconds, dimension/audit changes, unexpected audit growth and failed or
inserting reloads. Preview is checked to avoid credentials and database access.
Its isolated MySQL test performs a complete nine-batch reload with the existing
loader and checks preserved fact fingerprints plus new-run reconciliation.

`smoke_test.py` is a separate manual setup check that connects to local MySQL:

```bash
python tests/smoke_test.py
```

The root `census_sample_test.py` is a manually invoked bounded API sample wrapper,
not an offline unit test. It uses the same frozen-scope safeguards as production.
