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

`smoke_test.py` is a separate manual setup check that connects to local MySQL:

```bash
python tests/smoke_test.py
```

The root `census_sample_test.py` is a manually invoked bounded API sample wrapper,
not an offline unit test. It uses the same frozen-scope safeguards as production.
