# Phase 5 final extraction report and Phase 6 handoff

Phase 5 is **complete**. Prepared November 10, 2026 (America/Los_Angeles).
The complete selected January 2019–December 2025 dataset is saved locally,
resumable and reconciled: **1,260 batches, 325,287 records and 3,780 files**.
It is ready for Phase 6's detailed quality audit. Full-dataset MySQL loading
remains a Phase 7 task; Phase 5 did not change the database.

[Handoff results](phase5_handoff_results.json) record the evidence hashes,
separate execution summaries and a fresh read-only completeness check.
Earlier reports remain unchanged; their pending flags describe those earlier
checkpoints. This report records the completed Phase 5 status.

## Fixed scope and measures

Frozen scope v1 contains 84 months, 15 ports, 20 HS2 groups and 15 origin
countries. Each month-port batch requests all selected commodities and countries
with `SUMMARY_LVL=DET` and `COMM_LVL=HS2`. The business key is
month + port + origin country + HS2. Lists remain fixed across all months.
See [the frozen configuration](../config/frozen_scope_v1.json) and
[request manifest](phase5_request_manifest.json).

Scope SHA-256: `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`.

| Census measure | Meaning | Unit |
| --- | --- | --- |
| GEN_VAL_MO | Monthly general import value | USD |
| VES_WGT_MO | Monthly vessel shipping weight | kg |
| AIR_WGT_MO | Monthly air shipping weight | kg |
| CNT_WGT_MO | Monthly containerized vessel shipping weight | kg |

Keep these measures separate; containerized vessel weight is part of vessel
weight, so adding those two would double-count. Preserve missing weights
separately from reported zeros. The [data dictionary](../DATA_DICTIONARY.md)
defines the fields and units. The 378,000 possible business keys are a ceiling,
not a required row count; absent observations were not fabricated as zeros.

## Actual extraction and verification results

The successful full extraction ran on November 9, 2026, from 22:47:52 to
22:59:19 Los Angeles time. Its run ID is
`9b700f2b9054492387c721b47b996ce2`.

| Measurement | Successful full extraction |
| --- | ---: |
| Planned / completed batches | 1,260 / 1,260 |
| Fresh downloads / reused caches | 1,251 / 9 |
| Confirmed no-data batches | 0 |
| Failed / interrupted / not-started batches | 0 / 0 / 0 |
| HTTP attempts / retries | 1,251 / 0 |
| Raw / processed records | 325,287 / 325,287 |
| Extraction quality-flagged records | 0 |
| Measured HTTP attempt time | 659.553767 seconds |
| Retry wait | 0 seconds |
| Total extraction execution time | 687.100285 seconds, about 11.45 minutes |
| Fresh decoded response-body bytes | 63,513,883 |

Raw row counts exclude the JSON header. This extraction parser rejects invalid
batches rather than silently discarding their rows; all saved raw rows reconcile
to processed rows with zero unexplained exclusions. Zero extraction flags do
not replace the detailed Phase 6 audit.

The earlier restricted-network attempt is a **separate failed execution**:
`ca8d0a62a6274be18e9fa893213e7d28`. It reused one 259-record cache, then failed
after three connection attempts (two retries), receiving no HTTP response and
saving no new downloaded batch. Those rows, attempts and waits are not added
to the successful run's totals. Its original run report is retained.

The separate Phase 5.5 verification run,
`0431f31653c14bf7b0e62ba2a3d513e1`, reused all 1,260 caches in **14.8041 seconds**
with zero HTTP attempts, downloads or retries. It produced the same 325,287
records and unchanged dataset bytes. Temporary fixtures verified interrupted
recovery, damaged-cache refusal and rebuilding a missing CSV. This cached
verification time is not the original download time.

HTTP response bytes measure decoded bodies, not compressed wire traffic or
saved-file size. The nine legacy caches have no original HTTP measurements;
these remain unknown. Run-level zero HTTP activity in a cached rerun does not
mean the original retrieval took zero seconds or transferred zero bytes.

## Saved dataset and evidence

| Dataset output | Files | Saved bytes |
| --- | ---: | ---: |
| Raw JSON | 1,260 | 94,983,116 |
| Metadata JSON | 1,260 | 1,748,095 |
| Processed CSV | 1,260 | 68,367,869 |
| Total | 3,780 | 165,099,080 |

This is 165.1 decimal MB, excluding run reports, ranking data, samples, backups
and database storage. Raw JSON preserves the saved Census table. Metadata
records the public request, scope, status, retrieval time, checksum and available
source measurements. Processed CSVs contain the parsed, scoped records; they
are inputs to the Phase 6 audit, not proof of final database acceptance.

Use these paths, restricted to the exact entries in the manifest:

```text
data/raw/mvp_v1/YYYY-MM/PORT_all_hs2.json
data/raw/mvp_v1/YYYY-MM/PORT_all_hs2.meta.json
data/processed/mvp_v1/YYYY-MM/PORT_all_hs2.csv
```

The [existing file inventory](phase5_extraction_results.json) is the authoritative
list of all 3,780 paths, SHA-256 hashes, sizes and per-batch counts. Do not rebuild
the final dataset from a broad folder scan: ranking extracts, original samples
and any other files outside the manifest are not Phase 6 production inputs.

Dataset fingerprint: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.

For this handoff, a new read-only audit validated all batches, field-by-field
raw/CSV agreement, metadata, checksums, original execution counts and all 84
months × 15 ports. It found no missing, failed or mismatched batches. Its
fingerprint matches the saved Phase 5.5 and 5.6 results. No extraction rerun,
dataset rewrite, credential read, API request or MySQL access occurred.

| Completed step | Evidence |
| --- | --- |
| 5.1 Deterministic full request manifest | [Manifest verification](phase5_manifest_verification.md) |
| 5.2 Request, key and failure safeguards | [Safety verification](phase5_request_safety_verification.md) |
| 5.3 Run identity, measurements and checkpoints | [Measurements verification](phase5_request_metrics_verification.md) |
| 5.4 Complete selected extraction | [Extraction verification](phase5_extraction_verification.md) |
| 5.5 Cache reuse and recovery | [Resume verification](phase5_resume_verification.md) |
| 5.6 Independent completeness reconciliation | [Completeness verification](phase5_completeness_verification.md) |
| 5.7 Consolidated report and handoff | This report and [handoff results](phase5_handoff_results.json) |

## Teammate setup and dataset transfer

Use the project revision containing this report and its committed configuration,
code, data dictionary and evidence. Follow [teammate setup](../TEAMMATE_SETUP.md)
for the Python environment. A Git clone does **not** include the ignored dataset
or detailed execution reports.

To work on this exact snapshot, receive the 3,780 manifest-listed files with
their relative paths preserved. Also receive the original full-extraction,
earlier failed-execution and cached-verification reports. Their exact paths,
hashes and sizes are in `ignored_execution_reports` in the handoff results.
The original full-extraction report is required by the completeness verifier;
the other two preserve the execution history.

On the current machine, the reviewed transfer list is saved locally at
`reports/generated/phase5/step5_7/handoff_files.txt`. It lists exactly those
3,783 files and excludes credentials. Its hash is recorded in the handoff
results. If an archive is useful, the data holder can run this from the project
root; this command has not been run as part of 5.7:

```bash
tar -czf /tmp/scfm-phase5-data.tar.gz -T reports/generated/phase5/step5_7/handoff_files.txt
```

Transfer that archive separately and restore it into the matching project
checkout. Keep downloaded data, detailed run reports and the archive out of
Git. Each teammate keeps their own ignored `.env`, Census key and local MySQL
password; none belongs in the transfer list or report. No transfer or teammate
receipt has been claimed by this step.

A separate fresh extraction may reflect Census revisions and different retrieval
metadata. It needs its own reviewed inventory and fingerprint; do not overwrite
this snapshot's baseline to make a different download appear identical.

## Verify the received snapshot without changing reports

Activate the project environment and run these from the project root:

```bash
python -m pipeline.freeze_scope --check
python -m pipeline.plan_extraction --check
python -m pipeline.verify_extraction_resume
python - <<'PY'
from pipeline.scope import ROOT
from pipeline.verify_extraction_completeness import load_inputs, audit
result = audit(ROOT, *load_inputs(ROOT))
assert result['status'] == 'complete', result['global_issues']
print(result['totals'])
print(result['input_fingerprint_sha256'])
PY
```

Expect 1,260 validated batches, 325,287 raw/processed rows, 3,780 files and the
fingerprint above. These checks do not download data, read credentials, access
MySQL or rewrite the dataset/reports. Stop and investigate if the scope,
file hashes or outcomes differ. Preserve earlier evidence before deliberately
running commands that regenerate verification reports.

## Phase 6 handoff and remaining work

1. Use only the manifest-listed snapshot and preserve raw files and metadata.
2. Reuse existing extraction rules, then produce the full quality profile:
   scope, required fields, identifiers, units, numeric ranges, missing values,
   reported zeros, duplicates and aggregate/grouping exclusions.
3. Record invalid records and explicit rejection reasons; explain source,
   accepted, excluded/rejected counts without silently losing rows. Report
   missing month or country/commodity observations without creating zeros.
4. Preserve batch IDs, file paths, hashes, retrieval times, source update values
   and original source run references for the Phase 7 loader. Legacy source
   run IDs and measurements that were not recorded stay unknown.
5. In Phase 7, register loading executions in `pipeline_runs` and file provenance
   in `source_files`, using the agreed Phase 3 schema and fixes. Distinguish
   database load runs from these local extraction run IDs. The full load must
   reconcile counts and prove rerun safety before database acceptance.

The Phase 4 pilot was loaded earlier; Phase 5's full 325,287-record dataset has
not been loaded by this work. Final accepted/rejected counts and SQL table sizes
will be established in the later phases. Census revisions, sparse observations
and hard process/disk failures remain documented limitations. Phase 5 completion
does not establish forecasting readiness or statistical representativeness.
