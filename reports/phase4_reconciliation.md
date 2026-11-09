# Phase 4.5 pilot reconciliation

Status: **COMPLETE**. Verified 2026-11-08 (America/Los_Angeles).
The main baseline is load run **2**, the nine-batch pilot.
The preceding first-batch run is reconciled separately to explain retained
source references and audit growth. [Machine-readable results](phase4_reconciliation_results.json)
record all checks. Source files, database rows and historical reports were not changed.

## Per-batch reconciliation

| Month | Port | Raw | Accepted | Excluded | Rejected | Staged | Inserted | Unchanged | Differences |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2019-01 | 2704 | 259 | 259 | 0 | 0 | 259 | 0 | 259 | 0 |
| 2019-01 | 1012 | 254 | 254 | 0 | 0 | 254 | 254 | 0 | 0 |
| 2019-01 | 2304 | 170 | 170 | 0 | 0 | 170 | 170 | 0 | 0 |
| 2020-04 | 2704 | 275 | 275 | 0 | 0 | 275 | 275 | 0 | 0 |
| 2020-04 | 1012 | 273 | 273 | 0 | 0 | 273 | 273 | 0 | 0 |
| 2020-04 | 2304 | 198 | 198 | 0 | 0 | 198 | 198 | 0 | 0 |
| 2025-12 | 2704 | 289 | 289 | 0 | 0 | 289 | 289 | 0 | 0 |
| 2025-12 | 1012 | 286 | 286 | 0 | 0 | 286 | 286 | 0 | 0 |
| 2025-12 | 2304 | 230 | 230 | 0 | 0 | 230 | 230 | 0 | 0 |
| **Total** | | **2234** | **2234** | **0** | **0** | **2234** | **1975** | **259** | **0** |

Raw rows exclude the JSON header. All 27 file hashes were verified against the
reviewed extraction manifest. JSON rows and CSV rows were recounted, and every
accepted key/value was compared to SQL staging. Source paths, payload hashes,
requests, original retrieval timestamps, HTTP status and source-update tokens
were compared with the files. Rejection-table counts and quality details were checked
independently of the loader's recorded counters.

```text
Raw = accepted + excluded + rejected
2234 = 2234 + 0 + 0
Accepted = CSV rows = staged rows = matched facts
2234 = 2234 = 2234 = 2234
Accepted = inserted + unchanged
2234 = 1975 + 259
```

## Fact and audit checks

- Expected unique pilot facts: **2234**; observed: **2234**.
- Missing keys: **0**; unexpected keys in pilot batches: **0**;
  duplicate keys: **0**; mismatched four-measure tuples: **0**.
- Facts were matched by month-port-country-HS2 business keys, including correct
  SQL NULL versus reported zero. Unchanged facts retain an earlier reviewed
  source reference; they were not incorrectly required to reference the new source.
- Selected audit counts: **2 runs, 10 sources,
  2493 staging rows, 20 quality results,
  0 rejection rows**. Cross-run source references: **0**.
- Run statuses, per-source quality statuses and recorded insert/unchanged
  counters were checked against independently observed database/file results.
- The source measurement remains NULL when HTTP response bytes were unmeasured;
  raw saved-file byte counts are recorded separately and are not substituted.

The first 259 records were staged in the initial run and again in the main run:
**259 + 2234 = 2493 staging rows**.
The main run kept 259 facts unchanged and inserted 1975 new facts.
The recorded insert arithmetic is **259 + 1975 = 2234 facts**;
the independent observed pilot count is 2234. Source records
describe batch executions, including the repeated first batch; they do not
imply that every execution has distinct month-port inputs.

## Rejections and failures

The reviewed input files contain no excluded or rejected rows. Observed database
rejection rows: **0**. A complete result requires successful
run audits and no unexplained rejections; any failed checks are listed below.
For a complete result there are no rejection reasons or failed project batches
to explain. Raw rejected payloads and free-text errors are not copied into this
public report. The historical all-country January 2025 sample is outside this audit.
Invalid inputs are refused as whole batches by the loader; an unexpected SQL
failure rolls back the batch, rather than generating committed rejection rows.
Those failure paths were tested in isolated MySQL during Phase 4.4.

## Differences and reproduction

Unexplained differences: **0**.

None.

With the agreed environment active, run:

```bash
python -m pipeline.reconcile_pilot
```

The command verifies saved evidence, opens a repeatable-read consistent snapshot
with MySQL read-only enforcement, performs SELECT queries, rolls back the read
transaction and writes only these local reports. It makes no API calls, reloads,
database inserts or schema changes. The fixed checkpoint is the first-batch
and nine-batch load evidence from Phase 4.4; unrelated later audit runs are not
silently folded into these counts. Global table counts are recorded separately.

Phase 4.6's full-pilot before/after database reload comparison remains pending.
