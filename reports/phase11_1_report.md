# Phase 11.1: frozen workload, index inventory and experiment protocol

**Complete:** froze all 13 source tables, the seven selected Phase 10 queries and both reconciliation companions.

Data SHA-256: `441742afdabbc484107df004a4d7e19e19606e319a490d070d80261530e1980a`. Snapshot directory: `reports/generated/phase11/snapshots/20261115T075123236491Z`.
Counts include 325,287 facts, 25,200 summaries and 3,600 scores. Each table has a deterministic primary-key-ordered row checksum and a compressed snapshot checksum; complete CREATE TABLE definitions are retained.

The inventory records every original index and all primary, unique, foreign-key and CHECK constraint names. All original indexes are protected conservatively. The mart already has UNIQUE(port_id,commodity_id,period_id); the fact key is UNIQUE(port_id,country_id,commodity_id,period_id). Redundant mart-index experiments remain explicit comparisons, not recommendations.

MySQL 26.7.0, source buffer pool 134217728 bytes. Machine, SQL mode, optimizer settings, page size, memory settings, statistics settings, query hashes and bound parameters are recorded in `manifest.json`.

## Common procedure

Use a separate local MySQL server of the same binary version and a copied dataset. Match the source buffer-pool size and SQL mode. After each design, refresh statistics, warm each case 2 times, capture EXPLAIN ANALYZE, then measure 7 full execute-and-fetch timings. Fixed-seed case ordering reduces systematic order bias; baseline controls run before and after candidates. Report all samples, median, min/max, returned rows, result hashes, plan text, session access/sort counters, index pages and build time. These are warmed local end-to-end timings, not cold-cache or production throughput tests.

Candidates must preserve result equivalence and every original index. Retention is prespecified: require at least 15% and 1ms median improvement on a tested case, no regression of that size on another case, and reject indexes already covered by a required index prefix. Additional read evidence is required before claiming broad benefit. Write maintenance is discussed; index build time and size are measured, not write throughput.

The source connection is read-only. No source schema, index, row or server setting is changed. Reproduce: `py -m experiments.physical_design freeze`.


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
