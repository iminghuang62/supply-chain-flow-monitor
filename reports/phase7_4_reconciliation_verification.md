# Phase 7.4 full-load reconciliation

**PASS:** all approved sources, staged rows, quality results and facts match in
one consistent read-only MySQL snapshot. The failed test run
`4` retained no batch rows.

| Outcome | Expected | Observed |
| --- | ---: | ---: |
| Approved Phase 7 source batches | 1,260 | 1,260 |
| Raw rows | 325,287 | 325,287 |
| Accepted / staged rows | 325,287 | 325,287 / 325,287 |
| Excluded / rejected rows | 0 / 0 | 0 / 0 |
| Quality results | 13,860 | 13,860 |
| Inserted / existing pilot facts | 323,053 / 2,234 | 323,053 / 2,234 |
| Unique final facts | 325,287 | 325,287 |

Every source has the approved path, checksum, metadata and run; every staging
row matches an approved CSV row; every source has its 11 approved quality
results with the same run ID. Each fact has the approved business key, exact
value, label and source path. Missing values were compared separately from
reported zeros. Raw = accepted + excluded + rejected, and inserted + unchanged
= final facts. The completed-run repeat left the fact fingerprint unchanged and created no new run or audit rows: **PASS**.

The conflict guard was tested on a disposable MySQL database; a conflicting
existing value caused a rollback and was not overwritten. The full load made
no Census API requests. Database size reporting remains Phase 7.5.
