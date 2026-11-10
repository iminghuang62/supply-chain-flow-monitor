# Phase 5.5 extraction resume verification

Result: **COMPLETE**. Verified 2026-11-09 (America/Los_Angeles).
The full dataset was rerun with HTTP, Python sockets, environment-file loading
and new network session creation blocked. No Census requests or MySQL access
occurred. [Machine-readable results](phase5_resume_results.json) record every check.

## Full cached rerun

All **1,260 batches** were reused from verified caches,
with **325,287 records**, **0 downloads**, **0 HTTP attempts**
and **0 retries**. The rerun took **14.804 seconds**.
All **3,780 raw JSON, metadata and CSV files** match
the Phase 5.4 inventory byte for byte. Existing CSVs were regenerated, so file
modification times may change. Raw files and metadata were not rewritten;
retrieval times, original source run IDs and unknown historical metrics survive.

Dataset fingerprint before: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.

Dataset fingerprint after: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.

The new extraction run is `0431f31653c14bf7b0e62ba2a3d513e1`. Its local ignored report is
`reports/generated/mvp_extraction/run_20261110T072119955278Z_0431f31653c14bf7b0e62ba2a3d513e1.json`, SHA-256 `1bddd3207c4089cac735259b8ae901a43e39583b4ce194b9b58ee82ac02f6fb8`.
Earlier execution reports and extraction evidence remain unchanged.

## Temporary interruption and cache checks

Three one-record mock batches were created in a temporary folder. The first
completed, the second was interrupted, and the third had not started. Restarting
reused the first cache and requested only the two unfinished mock batches.
The result was three unique records with no duplication. The first batch's
files and source run reference remained unchanged. These are simulated HTTP
responses, not new Census downloads, and all temporary files were removed.

Five damaged-cache cases stopped with cache_error and no HTTP attempt: missing
raw file, missing metadata, changed raw checksum, wrong request parameters and
wrong scope. Existing test inputs were not overwritten. A missing processed
CSV was separately rebuilt exactly from its valid raw/metadata cache with no
HTTP call. No production file was removed or corrupted for these checks.

## Reproduction and handoff

Preview validates the complete inventory without rerunning extraction:

```bash
python -m pipeline.verify_extraction_resume
```

To repeat the strictly offline cached rerun and temporary scenarios:

```bash
python -m pipeline.verify_extraction_resume --execute
```

Missing or changed production inputs stop during preflight; the verifier never
downloads replacements or reads credentials. Execute regenerates processed CSVs
and creates a new ignored execution report, then updates these two small reports.
This requires the local snapshot matching the reviewed Phase 5.4 inventory;
a Git clone alone does not include the ignored caches. A separate fresh download
has different retrieval metadata and needs its own reviewed baseline.
Comparison failures produce a nonzero exit status; earlier data are not silently
repaired. Ctrl+C is tested; a hard kill or disk failure can still leave only the
last completed checkpoint. Phase 5.6 completeness verification, Phase 5.7's
handoff and later full-dataset quality auditing/loading remain pending.
