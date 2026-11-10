# Phase 5.3 extraction measurements verification

Result: **PASS**. Verified November 9, 2026 (America/Los_Angeles).
Phase 5.3 is complete. All execution checks used mocked HTTP responses, dummy
keys and temporary folders. No real environment file, Census trade request,
project database access or complete historical extraction was performed.
Phase 5.4-5.7 remain pending.

## Reporting contract

The extractor keeps the existing frozen request shape and adds schema-2 run
reports under ignored `reports/generated/mvp_extraction/`. Each execution
with a valid plan receives a unique extraction run ID before authentication
and session setup. Previews remain offline planning operations without run IDs.
The initial report is saved before key loading, updated after each completed
batch and finalized on ordinary failure or Ctrl+C.

| Item | Meaning and verification |
| --- | --- |
| Run identity | UUID extraction_run_id, frozen scope hash, UTC start/finish and separate execution duration |
| Run status | running, complete, failed or interrupted; subset completion never implies full-MVP completion |
| Successful batches | Stored in batches, with stable batch ID, public request parameters, file paths, rows, flags and source references |
| Failed work | Separate failed_batch with safe category; a pre-batch authentication failure has zero attempted batches |
| Attempts/retries | Each started HTTP attempt is counted; retries are additional attempts actually started |
| Request duration | time.perf_counter elapsed around the HTTP call; includes response-body retrieval, excludes retry sleep and later parsing/writes |
| Response bytes | Length of requests.content: decoded response body, including measured error responses; not headers, compressed traffic or saved-file size |
| Unknown bytes/status | No-response failures preserve nulls; totals state known bytes and unknown-attempt count separately |
| Retry waits | Requested delay and measured elapsed sleep are separate, including a partially interrupted wait |
| Row counts | Raw rows exclude the JSON header when countable; unknown shapes stay unknown; processed rows count completed CSV output |
| No-data responses | Successful completed batches with zero raw/processed rows; no invented observations |
| Cache hits | Zero current HTTP attempts, null batch request duration; original retrieval metadata and unmeasured history remain intact |
| Source metadata | Fresh downloads record their extraction run ID plus the final successful attempt's response bytes/time and total retrieval attempts/retries |
| Checkpoints | A completed first batch is present on disk before a later batch fails |
| Interruption | Run and in-flight batch become interrupted, existing measurements are saved, owned session closes and CLI exits 130 |
| Privacy | Only static failure categories are stored, without authenticated URLs, response bodies or exception strings |

Run totals separate completed downloads from cache hits. No-data counts overlap
those completed categories and must not be added as a third category.
Current request time sums all attempts, including failed ones. Source metadata's
retrieval time measurement describes the final successful attempt instead.
Run-level zero HTTP activity does not fill in unknown historical cache metrics.
An exhausted three-attempt batch has two retries; interruption during the first
retry wait has one attempt and zero retries.

## Offline evidence

[The simulated report example](phase5_request_metrics_example.json) is labeled
`simulated: true`. It demonstrates two selected batches: a mock HTTP 503 followed
by valid data, then a mock HTTP 204. It records **three attempts, one retry,
two completed downloads, one no-data batch and one processed row**. The mock
clock produces 3 seconds of request time, 1 second of retry wait and 9 seconds
of execution time. These are demonstration values, not performance estimates.
All sample raw/processed files were temporary and were removed after generation.

Reproduce the checks without executing the downloader:

```bash
python -m unittest discover -s tests -p 'test_extract_mvp.py' -v
python -m pipeline.plan_extraction --check
python -m unittest discover -s tests -p 'test_*.py' -q
```

Results: **33 focused tests passed**; the full suite reported **94 tests with
6 database integration classes skipped**. Eleven new measurement tests cover
success timing/bytes/run lineage, unchanged legacy caches, retry aggregation,
timeout exhaustion, early missing-key reports, no-data byte distinctions,
invalid JSON, completed-batch checkpoints, request/wait interruption and CSV
write failure. Existing request-safety and manifest checks continue to pass.
The simulated example was generated with network access and environment-file
loading blocked by test doubles.

## Preservation and limits

Frozen configuration, the deterministic 1,260-batch manifest, saved project
data and Phase 4/5.1/5.2 evidence remain unchanged. Existing caches are not
upgraded or assigned invented retrieval measurements. The project document
marks 5.1-5.3 Done and 5.4-5.7 Pending.

These checks verify measurement behavior; they do not demonstrate live key
acceptance, full download completion or full-dataset resume behavior. A forced
process kill or storage failure may retain only the last completed checkpoint
and omit in-flight attempt metrics. Later extraction/completeness checks must
still reconcile all required batches. No MySQL schema or loader change is made.
