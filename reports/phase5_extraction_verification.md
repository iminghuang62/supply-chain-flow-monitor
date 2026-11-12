# Phase 5.4 complete extraction verification

Result: **PASS**. Completed and verified November 9, 2026 (America/Los_Angeles).
All 1,260 planned month-port batches are saved locally with **325,287 records**.
This step made live Census requests. Phase 5.5-5.7, full-dataset quality auditing
and full MySQL loading remain pending.

## Scope and execution

Frozen scope `v1` is January 2019 through December 2025: 84 months, 15 ports,
20 HS2 groups and 15 countries. Each request includes all selected HS2 groups
and countries, with DET/HS2 detail and the four separate monthly measures.
The scope SHA-256 remains
`5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`.
The [deterministic manifest](phase5_request_manifest.json) passed its check
before and after execution. The extractor code was commit
`659baf21dd72d8ccc32d162f5ae61775fcc31f5a` and was not changed for this step.

The successful extraction run ID is `9b700f2b9054492387c721b47b996ce2`.
It ran from **22:47:52 to 22:59:19 on November 9, 2026**, Los Angeles time
(2026-11-10 06:47:52 to 06:59:19 UTC). It reports `status=complete` and
`full_mvp_complete=true`.

| Outcome | Actual result |
| --- | ---: |
| Planned/completed batches | 1,260 / 1,260 |
| Fresh downloads / verified caches | 1,251 / 9 |
| No-data batches | 0 |
| Failed / interrupted / not-started batches | 0 / 0 / 0 |
| HTTP attempts / retries in successful run | 1,251 / 0 |
| Raw / processed records | 325,287 / 325,287 |
| Quality-flagged records | 0 |
| Measured HTTP request time | 659.553767 seconds |
| Retry wait | 0 seconds |
| Total extraction execution time | 687.100285 seconds, about 11.45 minutes |

The first restricted execution stopped at the first cache miss after three
connection attempts without an HTTP response. It reused one cache and saved
no fresh batch. The successful execution then ran with network access enabled.
This earlier failure is retained in the results as a separate run, not added
to the successful run's row or download counts.

## Saved data and measurements

| Output | Files | Bytes |
| --- | ---: | ---: |
| Raw JSON | 1,260 | 94,983,116 |
| Metadata JSON | 1,260 | 1,748,095 |
| Processed CSV | 1,260 | 68,367,869 |
| Combined | 3,780 | 165,099,080 |

Files use `data/raw/mvp_v1/YYYY-MM/PORT_all_hs2.json`, matching `.meta.json`,
and `data/processed/mvp_v1/YYYY-MM/PORT_all_hs2.csv`. These figures cover only
the manifest-listed dataset, excluding ranking caches, other samples, reports,
database storage and backups. Decimal MB means 1,000,000 bytes.

Fresh HTTP response bodies totaled **63,513,883 decoded bytes**. This differs
from saved, formatted JSON size and is not a compressed network-transfer
measurement. Original HTTP measurements for the nine legacy caches remain
unknown and were not backfilled. The elapsed run time includes cache checks,
validation, file writes and progress checkpoints, but excludes this later
verification and the earlier failed execution.

## Completion checks

The [reviewed file inventory](phase5_extraction_results.json) records each
batch's paths, SHA-256 hashes, sizes, row count and retrieval provenance.
All 1,260 unique batch IDs match the manifest. Every one of the 84 months has
all 15 expected ports; every metadata request matches the frozen parameters.
All 3,780 files exist, raw hashes match metadata, and raw/CSV/metadata/execution
row counts agree. File sizes also agree with the execution report.

The configured key was scanned privately against the saved files and execution
evidence; no matches were found. All 60 pre-existing protected files, including
the nine raw/metadata/CSV pilot sets, remain byte-identical. Frozen selections,
earlier verification reports and unrelated working edits were preserved.

The detailed successful report is local and ignored at
`reports/generated/mvp_extraction/run_20261110T064752380453Z_9b700f2b9054492387c721b47b996ce2.json`,
with SHA-256
`33c4cbcb1a2b4310a6f669ee9a7b0f19ebc0b101bd9e6b02662ed310153c0a86`.
The results inventory also records the earlier failed run and its report hash.

## Handoff

Phase 5.4 is complete. Use the manifest-listed files for later validation and
loading. The actual count is below the 378,000 possible-key ceiling; absent
observations were not invented as zeros. The extraction's basic scope/value
checks and absence of flags do not replace Phase 6 quality auditing.

Phase 5.5 will verify full-run resumption, Phase 5.6 will independently reconcile
completeness, and Phase 5.7 will consolidate the final extraction handoff.
No full dataset was loaded into MySQL, and no database schema was changed.
Only reviewed documentation and evidence are intended for Git; extracts and
detailed run reports remain ignored. No GitHub push is performed by this step.
