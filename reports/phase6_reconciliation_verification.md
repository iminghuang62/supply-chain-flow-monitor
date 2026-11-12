# Phase 6.6 source-row reconciliation

**COMPLETE** at 2026-11-11T01:18:05.726650+00:00 (UTC). All 1,260 batches
reconcile to their raw sources and prior row evidence. [Per-batch results](phase6_reconciliation_results.json)
include counts and source checksums.

| Outcome | Rows |
| --- | ---: |
| Raw | 325,287 |
| Accepted candidate | 325,287 |
| Excluded | 0 |
| Rejected | 0 |
| Processed CSV rows checked | 325,287 |
| Rows with warnings (not a final outcome) | 0 |

**Equation:** 325,287 raw = 325,287 accepted +
0 excluded + 0 rejected.
Each raw position has one outcome. Excluded and rejected rows have a single
terminal evidence entry; all other positions remain candidate rows. Warnings
and value-pass evidence do not add outcomes. Source files, the candidate manifest,
the earlier audit chain and quality-rule records were rechecked.

Run `python -m pipeline.reconcile_quality` to repeat this offline audit.
No data files were rewritten, and no API, credentials or MySQL were used.
Phase 6.7 review still must approve the inputs before Phase 7 loading.
