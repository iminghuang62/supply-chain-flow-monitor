# Phase 11 evidence available from a Git clone

This tracked directory is a **representative subset**, not the full experiment.
It includes 12 original EXPLAIN ANALYZE plans and their 84 unmodified measured
samples, before/after controls, first/follow-up environments, the frozen
snapshot manifest, and a comparison figure. `representative_cases.json` retains
original paths and trial checksums so each excerpt can be traced into the full
experiment folder. Checksums preserve the original file bytes across Windows checkouts.

## Repository-only verification

```powershell
py experiments/verify_phase11_delivery.py --representative
```

Only Python's standard library is needed. It verifies `checksums.json`, plans,
all included seven-sample timing summaries and repeated result hashes. This is
a subset review; it does not prove the omitted full run or rerun MySQL.

## Complete original evidence

The complete run is shared privately as the entire
`reports/generated/phase11/` folder. It is not included in GitHub and no
prebuilt ZIP is required. Preserve `latest_snapshot.json`, `latest_run.json`,
`evidence_sha256.json`, all snapshots, and both run directories:

- `20261115T075455822399Z`: initial index, aggregation and join experiments.
- `20261115T080640043741Z`: follow-up controls and supported index combination.

Place the received folder at that path in a clean checkout, install the
project dependencies, and verify the archived evidence:

```powershell
py -m pip install -r requirements-analytics.txt
py -m experiments.verify_physical_design
```

This validates the recorded evidence inventory, 26 trial records, 154 plans,
1,078 timings and result equivalence. It does not start MySQL, read `.env`,
query the live database or reproduce timings. Unlike the subset-only command,
it imports the project modules and therefore requires their dependencies.

## Re-execute, rather than verify, the experiments

Use a clean repository checkout and verify the received evidence folder first,
preserving `reports/generated/phase11/...` paths. Install the
repository dependencies and use the recorded MySQL 26.7.0 binary/settings:

```powershell
py -m pip install -r requirements-analytics.txt
py -m experiments.physical_design run --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
```

**Do not run `freeze` first** to verify/re-execute this original snapshot: it
creates a new snapshot from your own live database. The supplied snapshot lets
`run` build its separate lab without your teammate's database password. Running
`freeze` is only for an intentionally new experiment snapshot. Recorded timing
ranges are historical observations; re-execution on another machine, load or
statistics sample will not yield identical latency numbers.

Frozen data SHA-256: `441742afdabbc484107df004a4d7e19e19606e319a490d070d80261530e1980a`.
Share only the evidence folder, without `.env`, credentials, MySQL datadirs or server logs.
No new database measurements were produced by packaging these files.
