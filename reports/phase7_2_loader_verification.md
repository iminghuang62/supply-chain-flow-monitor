# Phase 7.2 one-batch loader

**PASS:** approved batch `2019-01_3901_all_hs2` loaded in MySQL run
`5` after a fresh Phase 7.1 preflight. No Census API call occurred.

| Outcome | Rows |
| --- | ---: |
| Raw source | 260 |
| Accepted / excluded / rejected | 260 / 0 / 0 |
| Staged | 260 |
| New facts / matching existing facts | 260 / 0 |
| Persisted source quality results | 11 |

The source, staging rows, dimensions, new facts and quality results committed in
one transaction. The run and source IDs retain lineage. A failed batch rolls
back those writes while its failed run audit remains. This is the one-batch
Phase 7.2 test; Phase 7.3 will load the remaining approved batches.

## Rollback check

An intentionally failed approved batch left run `4` marked
`failed`. Its source, staging and quality row counts were each zero after
rollback; its selected month-port had zero committed facts. The failure was
injected after the attempted writes and before commit.


## Post-load read-only check

The full approved-snapshot preflight passed again after this batch:
2,494 existing facts matched, with zero conflicting
or unexpected facts. 322,793 approved facts remain to be
loaded in Phase 7.3.
