# Experiments

Keep exploratory scripts and notebooks here. Notebook checkpoints are ignored.
Clear credentials, large outputs, and embedded extracts before committing a
notebook. Move reusable logic into `pipeline/` or `analytics/`.

## Phase 11 physical-design experiments

### Verify evidence received from GitHub

`reports/generated/phase11/` is ignored by Git. A clone includes only the
[representative evidence](../reports/phase11_evidence/README.md).

```powershell
py experiments/verify_phase11_delivery.py --representative
```

This standard-library-only check needs no MySQL server, `.env` or database
package. It verifies the included subset, not the complete original run.

To verify the complete run, obtain the whole `reports/generated/phase11/`
folder privately, preserving both run directories and snapshots. Place it at
the same path in the checkout, install project dependencies, and run:

```powershell
py -m experiments.verify_physical_design
```

Do not run `freeze` to verify the original run: it creates a new snapshot.
The evidence README explains verification and original-snapshot re-execution.

### Produce a new experiment

Run from the project directory in PowerShell:

```powershell
py -m unittest discover -s tests -p test_physical_design.py -v
py -m experiments.physical_design freeze
py -m experiments.physical_design run --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
py -m experiments.summarize_physical_design
py -m experiments.verify_physical_design
```

`freeze` reads the project database using the local `.env` and freezes all 13
tables, CREATE definitions, protected index inventory, constraints, selected
Phase 10 SQL, parameters, settings and machine/protocol information. Credentials
are not written into evidence. Snapshots are under
`reports/generated/phase11/snapshots/` and have per-table logical and compressed
checksums.

`run` starts a separate loopback-only MySQL server with a new lab datadir under
`database/local/`, copies the snapshot and verifies every row checksum before
measuring. It never applies experimental indexes to the source database. All
original index definitions remain protected. The server is stopped on exit;
its local datadir is retained for inspection.

The lab also receives a unique explicit `--socket` for initialization/startup,
not just a unique TCP port. macOS/Linux use a short private `/tmp` directory
to avoid both the system MySQL socket and Unix socket path-length limits. The
socket directory is cleaned up only after the temporary server stops. Windows
uses a unique pipe name without enabling named-pipe listening. Clients continue
to connect explicitly over loopback TCP. `tests/run_mart_checks.py` uses the
same socket-isolation helper.

Each case has two explicit warmups, plus untimed correctness/plan/counter
probes, and seven execute-and-fetch timings. DDL, statistics refresh, result
hashing and EXPLAIN time are excluded. Every result is checked against baseline
contents and ordering. The evidence includes all samples, median/range, actual
plans, access/sort counters, build seconds and B-tree pages in bytes. Cases are
interleaved with a fixed seed and required-only controls run before and after
candidate batches. These are warmed local end-to-end timings, not cold-cache
or production throughput claims. CPU power state/background workstation load
is not controlled; compare within a pass and inspect its ranges/controls.

The experiments cover fact time-series indexes and column order, duplicate
mart-prefix controls, separate and combined anomaly-table designs, indexed
facts versus the validated mart, and country-detail joins at broad/narrow
month/port selectivities. Period and score are on different tables and cannot
form one ordinary composite index. The anomaly expression-index test uses
ABS(score), but the full cross-table leaderboard ordering still has a sort.

Optional designs need at least 15% and 1ms median improvement without a
regression of that size on their tested cases. Redundant required-key prefixes
are rejected. Plan inspection additionally requires the trial indexes to
appear in improved access plans; faster timings from an unused index are not
credited to it. This conservative attribution safeguard was introduced after
the first required-only anomaly controls changed join order. It does not alter
the original numeric thresholds.

The initial supported combination regressed one country-detail case and was
not retained. A smaller plan-supported combination was checked in a separate
follow-up pass, preserving the original evidence. To repeat that follow-up on
the retained lab datadir:

```powershell
py -m experiments.physical_design refine --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
py -m experiments.summarize_physical_design
```

`run` on the current code already includes the plan-use safeguard; `refine`
exists to document and reproduce the recorded follow-up, not to tune the
thresholds until a preferred result appears. It reuses only the isolated lab
copy and writes a new evidence directory. Original timing files are retained.

`summarize_physical_design` reads saved measurements after the timing server
has stopped, adds plan interpretations and independent frozen-row selectivity
counts, and creates a comparison figure. It does not rerun or change timings.
`verify_physical_design` verifies frozen hashes, required evidence, result
equivalence, samples and plans; it does not start MySQL.

Read the [final report](../reports/phase11_final_report.md) and its seven step
reports. [Optional-index SQL](../database/phase11_supported_indexes.sql) records
the lab's retained candidates; it has **not** been applied to the source.
Allocated index pages and build time were measured. Insert/update throughput
was not measured: write-maintenance costs are discussed qualitatively. Dropping
an index also need not shrink the whole .ibd file immediately, so per-index
B-tree pages are reported separately from whole-file disk allocation.
