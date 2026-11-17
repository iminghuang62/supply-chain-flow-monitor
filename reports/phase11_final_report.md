# Phase 11: Physical Design Experiments

**Complete: steps 11.1-11.7 have reproducible measured evidence.**

| Step | Evidence |
| --- | --- |
| 11.1 | [Report](phase11_1_report.md) |
| 11.2 | [Report](phase11_2_report.md) |
| 11.3 | [Report](phase11_3_report.md) |
| 11.4 | [Report](phase11_4_report.md) |
| 11.5 | [Report](phase11_5_report.md) |
| 11.6 | [Report](phase11_6_report.md) |
| 11.7 | [Report](phase11_7_report.md) |

Experiment evidence: `reports/generated/phase11/runs/20261115T080640043741Z`. Frozen data SHA-256: `441742afdabbc484107df004a4d7e19e19606e319a490d070d80261530e1980a`.
Retained optional lab index keys: `['fact_pcp', 'anomaly_abs']`. [Supported-index SQL](../database/phase11_supported_indexes.sql). The source database is unchanged.

The following commands create a **new experiment**, not verify a Git clone or the original evidence. For the original run, use the delivery verification instructions below:

```powershell
py -m experiments.physical_design freeze
py -m experiments.physical_design run --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
```

The runner creates a separate loopback-only server with its own datadir, copies the frozen snapshot, preserves key/constraint indexes, captures actual plans, and shuts the server down when finished. The lab data directory is retained locally for inspection; it is not the source MySQL datadir. No source credentials are stored in evidence. Timing procedure, machine/settings, query parameters, all raw samples, plans and measured page space are included.

## Measured highlights

The point fact trend measured 41.32 ms with required indexes and 7.08 ms with the port/commodity/period index; the required mart query was 2.10 ms. For broad full-range output, required fact aggregation was 3.252 seconds versus 0.416 seconds from the mart. These are local warmed medians, not universal speed guarantees. The saved reports include access rows/loops, join-order changes, sorts, selectivity counts, index pages and build costs.

[Measured comparison figure](phase11_evidence/comparison.png). Regenerate interpretation without rerunning timings: `py -m experiments.summarize_physical_design`.

## Final verification

26 trial records, 154 EXPLAIN ANALYZE plans and 1,078 measured executions passed sample-summary and result-equivalence checks. All 13 original table checksums and all original index definitions matched the frozen baseline at the recorded final source verification. [Evidence verification](phase11_evidence_verification_results.json), [source verification](phase11_source_verification_results.json), and [complete file checksum inventory](generated/phase11/evidence_sha256.json).

Six decision-rule/snapshot-precision unit checks also passed; reproduce them with `py -m unittest discover -s tests -p test_physical_design.py -v`. Run `py -m experiments.verify_physical_design` to verify archived evidence without starting MySQL.

## Shared evidence and verification

`reports/generated/phase11/` is ignored by Git. A clone includes the
[representative evidence](phase11_evidence/README.md): 12 original plans and
84 recorded timings, with environment details and a frozen snapshot manifest.

Repository-only verification (Python standard library; no MySQL or `.env`):

```powershell
py experiments/verify_phase11_delivery.py --representative
```

For complete evidence, obtain the entire `reports/generated/phase11/` folder
privately and place it at the same path in the checkout. Keep both run
subdirectories and the snapshots; the later run does not replace the first.
Then install the project dependencies and run:

```powershell
py -m experiments.verify_physical_design
```

This checks recorded plans, timing summaries and result equivalence without
starting MySQL. It does not re-execute SQL or reproduce identical timings.
See the representative README for original-snapshot rerun instructions.
Do not run `freeze` to verify the old snapshot: it creates a new snapshot.
