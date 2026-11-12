# Pipeline

`date_range.py` loads the MVP bounds from `config/project.json` and generates
the inclusive monthly range. It uses only Python's standard library.

From the project root:

```bash
python -m pipeline.date_range
```

Expected output:

```text
MVP date range: 2019-01 through 2025-12 (inclusive)
Monthly periods: 84
```

The date helper is used while preparing scope and running selection tools.
After freezing scope, full extraction must load both months and membership
from the verified snapshot:

```python
from pipeline.scope import load_frozen_scope

scope = load_frozen_scope()
months = scope.months
ports = scope.ports
hs2_codes = scope.hs2_codes
country_codes = scope.country_codes
```

The monthly extractor uses each returned month as exact `YEAR`/`MONTH` predicates.
The helper validates the date format and rejects reversed ranges. The default
config path is resolved from the module location, independently of the current
working directory.

`rank_ports.py` retrieves and caches all-port monthly import-value totals for
January 2019 through December 2023, validates them, and selects the top 15 ports.
It reads `config/port_selection.json` and uses the locally configured Census
key. From the project root:

```bash
python -m pipeline.rank_ports
```

The output list is saved to `config/selected_ports.json`, with ranking evidence
in `config/ports.csv` and `reports/`. See the
[port selection method](../reports/port_selection_method.md) for validation,
cache behavior, and the distinction between import value and physical volume.

`rank_hs2.py` uses the saved ports and 2019–2023 selection period to choose the
top 20 broad commodity groups. It batches requests by port and year, caches
responses, and reconciles HS2 sums against the saved all-commodity port totals:

```bash
python -m pipeline.rank_hs2
```

Inputs are `config/hs2_selection.json`, `config/selected_ports.json`, and the
validated raw port totals. Outputs include `config/commodities.csv`,
`config/selected_hs2.json`, and reports. See the
[HS2 selection method](../reports/hs2_selection_method.md) for details.

`rank_countries.py` completes scope selection with exactly 15 origin countries
by value within the frozen ports and HS2 groups:

```bash
python -m pipeline.rank_countries
```

It retrieves December YTD country values for each selection year, validates
individual Schedule C codes, and reconciles every port–HS2–year to the saved
monthly-value baseline. It writes `config/countries.csv`,
`config/selected_countries.json`, and ranking/coverage reports. See the
[country selection method](../reports/country_selection_method.md). This step
does not substitute for subsequent monthly country-level extraction.

`freeze_scope.py` creates or verifies `config/frozen_scope_v1.json` and its
checksum from the consistent completed selections. The first creation is
exclusive; subsequent runs preserve the existing files and check for drift:

```bash
python -m pipeline.freeze_scope --check
```

`scope.py` provides the immutable `FrozenScope` loader used by monthly
extraction and available to future forecasting and anomaly code. Its `months` property comes from
the frozen 2019–2025 dates. Each month's membership is the same tuple of ports,
HS2 groups, and countries. Validate a chosen raw trade-flow key with:

```python
scope.validate_membership(
    period="2019-01",
    port_code="2704",
    hs2_code="84",
    country_code="5700",
)
```

Perform scope filtering before aggregation; port-HS2-month modeling data must
contain only the chosen origin countries. Record `scope.scope_version` and
`scope.sha256` with extraction results. These helpers do not run full extraction
or modeling themselves.

`plan_extraction.py` completes Phase 5.1 using the existing batch, parameter and
filename helpers. It verifies the frozen snapshot and current source selections,
then saves all 1,260 month-port batches in
`reports/phase5_request_manifest.json`. Generate or verify it offline:

```bash
python -m pipeline.plan_extraction
python -m pipeline.plan_extraction --check
```

The complete public request is the union of `shared_request_parameters` and each
batch's `request_parameters`. Shared filters contain all 20 HS2 groups, 15 countries
and DET/HS2 detail levels. Each entry records its month, port, unique batch ID and
raw/metadata/CSV paths. No timestamp, host path, credential or cache status affects
the manifest bytes. `--check` rejects a missing or edited manifest without writing.
Neither mode reads `.env`, downloads data or connects to MySQL. This is a checklist,
not evidence that any full-run batch was downloaded.

`extract_mvp.py` implements monthly extraction and cleaning. Preview offline,
execute one pilot batch, or explicitly start/resume the full run:

```bash
python -m pipeline.extract_mvp
python -m pipeline.extract_mvp --execute --limit 1
# Full historical run, when intended:
python -m pipeline.extract_mvp --execute
```

The full plan is 1,260 requests before retries: one port and month per batch,
with explicit predicates for all 20 HS2 groups and 15 countries. Optional exact
`--month`, `--port`, and `--hs2` selectors only narrow the frozen scope. Rows
must match those predicates and the frozen country list before anything is
saved. Raw JSON with scope/request/hash metadata is cached under
`data/raw/mvp_v1/`; cleaned CSVs go under `data/processed/mvp_v1/`. Both paths
are ignored. Cache reuse verifies hashes, request parameters, and all rows.
Missing observations are not fabricated as zero-valued records.

Phase 5.2 verifies the existing request safeguards and adds `Retry-After` handling.
Fresh downloads require a private key; validated caches need none. Each request
uses a 60-second connect/read timeout with redirects disabled and at most three
attempts. Connection failures, timeouts and HTTP 429/500/502/503/504 use one- then
two-second backoff unless a valid `Retry-After` asks for a longer wait. Both
integer seconds and timezone-aware HTTP dates are supported; date delays round
up to avoid an early retry. Automatic waits are limited to 60 seconds. A longer
server wait stops extraction; resume only after its waiting period, rather than
retrying early. Missing or malformed retry headers use the existing backoff.
Authentication/client errors, redirects, invalid JSON and JSON error objects stop
without saving a valid batch. Errors omit private bodies/URLs, and plain or
JSON-escaped key echoes are rejected before saving. See the
[request safety evidence](../reports/phase5_request_safety_verification.md).
This timeout is not a total wall-clock deadline, and bounded retries cannot
guarantee that a future request will succeed.

Phase 5.3 adds schema-2 execution reports named
`run_UTCSTAMP_EXTRACTION_RUN_ID.json` under `reports/generated/mvp_extraction/`.
Each accepted execution creates a UUID run ID and an initial report before key
loading or session setup. Previews do not create execution reports. Reports are
saved atomically after each completed batch and finalized on ordinary failure
or Ctrl+C. Completed batches remain in `batches`; a failed/interrupted batch is
recorded separately in `failed_batch`. Run status may be `running`, `complete`,
`failed` or `interrupted`; CLI interruption exits with code 130.

Each batch records public parameters, output paths, raw/processed counts, flags,
source provenance and `request_attempts`. Attempts record HTTP status, decoded
response-body bytes, monotonic request duration, requested/actual retry waits
and safe failure categories. Requests without a response have unknown status
and body size, rather than zero. Retries count additional attempts actually
started; an interrupted wait alone does not count as a retry. Totals separate
completed downloads and cache hits; no-data batches are a subset of completed
batches. Known byte sums include error responses and report unknown-attempt
counts separately. Saved JSON/CSV sizes are distinct from response-body bytes;
neither represents compressed wire traffic or database storage.

New downloads add their run ID and final successful attempt's byte/time metrics
to source metadata. Cached raw JSON and metadata are never rewritten to add
measurements. Their original retrieval time and source run remain intact;
older unmeasured history remains unknown. A cache hit has zero current HTTP
attempts and a null batch request duration. Run-level request time is the sum
of measured current attempts, separate from retry waits and total execution
time. See the [metrics verification](../reports/phase5_request_metrics_verification.md)
and [simulated example](../reports/phase5_request_metrics_example.json).
A hard process kill or unwritable disk can leave only the last checkpoint;
it does not guarantee a finalized report or an in-flight attempt measurement.
The completed Phase 5.4 extraction and Phase 5.5 offline resume verification
are recorded below.

The extractor reads `.env` itself only when a download needs a key. It stores
no key in plans, caches, or reports. Execution reports under
`reports/generated/mvp_extraction/` distinguish partial runs from full-MVP
completion. The January 2019 Los Angeles batch has 259 rows. Phase 4.3 completed
the nine-batch pilot with 2,234 unique records; see the
[extraction verification](../reports/phase4_extraction_verification.md) for
results and exact scoped rerun commands. Phase 5.4 completed the full frozen
2019-2025 extraction: 1,260 batches and 325,287 records, using 1,251 fresh
downloads and nine unchanged caches. The completed execution report records
687.100285 seconds elapsed, with no retries or quality flags. All 3,780 expected
files exist and their hashes/counts match the manifest and run evidence; see
the [full extraction verification](../reports/phase5_extraction_verification.md)
and [file inventory](../reports/phase5_extraction_results.json). Downloads remain
ignored under data/raw and data/processed; execution reports remain local.
Phase 5.6's completeness audit is described below. Phase 5.7's
[final extraction report and handoff](../reports/phase5_extraction_report.md)
complete Phase 5; full-dataset validation/loading remain pending.

`verify_extraction_resume.py` completes Phase 5.5. Preview verifies all 3,780
file hashes and sizes against the Phase 5.4 inventory, without writes or reruns:

```bash
python -m pipeline.verify_extraction_resume
```

An explicit repeat reprocesses all cached files with HTTP, Python sockets,
environment-file reads and new network sessions blocked:

```bash
python -m pipeline.verify_extraction_resume --execute
```

The completed offline run reused 1,260 caches and produced 325,287 records,
with zero HTTP attempts or downloads and identical before/after fingerprints
for all raw, metadata and CSV files. Raw and metadata files are not rewritten;
processed CSVs are regenerated with identical bytes. A new ignored execution
report records this rerun. Existing retrieval timestamps, source run references
and unknown historical measurements remain intact.

The verifier also creates three temporary mock batches, interrupts after the
first is saved, and resumes only the two unfinished requests. Temporary damaged
raw/metadata cases stop safely; a missing temporary CSV is rebuilt from valid
raw cache without HTTP. No production file is removed for these cases.
Results are [recorded here](../reports/phase5_resume_verification.md).
This command requires the matching local Phase 5.4 snapshot; Git alone does
not provide ignored caches. Missing or changed production files stop preflight
without downloading replacements. No MySQL operation is performed.

`verify_extraction_completeness.py` completes Phase 5.6 without rerunning
extraction or rewriting dataset files:

```bash
python -m pipeline.verify_extraction_completeness
```

It independently reads each manifest-listed raw/metadata/CSV set, compares
every CSV field with the parsed raw rows using the established extraction
validation rules, and reconciles counts, checksums, source references and
the original execution report. It requires a validated response or confirmed
no-data outcome for each batch and every frozen port in each month. Missing
files do not count as no-data; absent country/HS2 observations are not filled
with zeros. A second hash pass detects input changes during the audit.
Only [the completeness report](../reports/phase5_completeness_verification.md)
and its JSON results are written. Failed data checks produce issues and a
nonzero exit; invalid manifest/reference files stop before replacing reports.
The matching local caches and original ignored execution report are required.
No API key, downloads, MySQL connection or automatic repairs are used.

Phase 5.7 consolidates the completed extraction in
[the final report](../reports/phase5_extraction_report.md) and
[handoff results](../reports/phase5_handoff_results.json). A fresh read-only
audit matched the same 1,260 batches and dataset fingerprint without rewriting
earlier evidence. The report separates successful extraction, earlier failed
execution and cached verification measurements, explains ignored-file transfer,
and provides read-only verification commands for the receiving teammate.
The existing Phase 5.4 inventory remains authoritative; original raw data,
metadata, run identities and unknown historical measurements are preserved.
Phase 6.1-6.5 verification and candidate handoff are complete as described below; remaining row-level
quality work and Phase 7 full MySQL loading remain pending.

`verify_quality_inputs.py` implements Phase 6.1:

```bash
python -m pipeline.verify_quality_inputs
```

It verifies frozen selections, the manifest and baseline bindings against the
Phase 5 handoff, then reads every approved raw/metadata/CSV file. Checks include
sizes and SHA-256 hashes, metadata requests/provenance, the 15 distinct raw
fields, consistent repeated columns, row widths, processed headers and
structural counts. Valid 204/null and header-only 200 outcomes are supported.
A second hash pass checks that inputs did not change during verification.
No raw values are converted or filtered, and no extraction rerun, credential
read, API call or MySQL connection occurs. Only the
[Phase 6.1 report](../reports/phase6_input_verification.md) and JSON results are
written. Invalid data produces issues and nonzero exit; invalid references stop
before replacing reports. Matching ignored caches and the original extraction
report are required. The completed scope and value audits follow below;
Phase 6.4-6.7 must still complete duplicate checks and final quality approval.

`verify_quality_scope.py` implements Phase 6.2:

```bash
python -m pipeline.verify_quality_scope
```

It rechecks 6.1 in memory without replacing prior evidence, then classifies raw
rows as scope_pass, excluded or rejected. It requires exact requested month/port,
frozen membership, string code formats and DET/HS2 levels. Partition and level
failures precede aggregate handling; only the confirmed CTY_CODE='-' total is
excludable. Unknown codes and non-DET groupings are rejected for review, never
guessed as harmless aggregates. Numeric values and duplicates are not approved
by this step. Every batch reconciles raw = scope-passing + excluded + rejected;
one row can have several reasons but only one disposition.

Only [scope reports](../reports/phase6_scope_verification.md) and a unique ignored
JSONL exception artifact are written. Empty artifacts record zero exceptions.
Nonempty artifacts retain raw records, row positions, reasons and source bindings;
scope rejections cause nonzero exit after evidence is saved. Changed/unusable
inputs stop before publishing scope approval. The complete input fingerprint
must remain unchanged; no credentials, API, MySQL or CSV rewrites are used.

`verify_quality_values.py` implements Phase 6.3:

```bash
python -m pipeline.verify_quality_values
```

It rechecks the saved 6.1/6.2 evidence in memory, then checks only scope-passing
rows. Measures use exact integers in the range 0 <= value < 10^20, with USD and
three kg fields kept separate. Missing required import values are rejected;
empty/null weights remain missing with warnings. Reported zeros stay zero.
Required labels must be nonblank and fit their SQL character/byte limits;
LAST_UPDATE remains source text. Container weight above vessel weight is a
warning, not a reason to alter either value. No source strings are repaired.

All processed fields, including flags and NULL/zero representation, are compared
against raw-derived values in source order. CSV discrepancies block approval
separately from raw-row rejections. The [value report](../reports/phase6_value_verification.md)
and JSON results retain batch reconciliation, profiles and the input fingerprint.
An ignored JSONL artifact retains exceptions with raw rows and source references.
Changed inputs stop publication; quality failures save evidence then exit nonzero.
No credentials, API, MySQL, historical-report updates or input rewrites are used.
Phase 6.4-6.7 still handle duplicates, final dispositions and the loading handoff.

`verify_quality_duplicates.py` implements Phase 6.4:

```bash
python -m pipeline.verify_quality_duplicates
```

The checker revalidates 6.1-6.3 and compares all value-passing rows by the
month-port-country-HS2 business key. Exact fact measures and dimension labels
must agree for an identical duplicate. The first row in manifest and source
order is canonical; extra identical rows are explicitly excluded. If any copy
conflicts, every row with that key is quarantined and rejected for review.
The [duplicate report](../reports/phase6_duplicate_verification.md) and JSON
results show per-batch outcomes, key counts and observed occupancy of the frozen
scope. Absent combinations are not zero-valued facts. Local ignored JSONL retains
any duplicate raw records and source references. No credentials, API or MySQL
access is used. Phase 6.5-6.7 still produce final approved evidence and handoff.

`prepare_quality_handoff.py` implements Phase 6.5:

```bash
python -m pipeline.prepare_quality_handoff
```

It rechecks 6.1-6.4 and the source-file fingerprints, then writes a candidate
input manifest with batch IDs, raw/metadata/CSV paths and hashes, and expected
row counts. It also saves 11 rule results per batch in an ignored JSONL file,
with rule name, pass/warning/fail status, affected rows, UTC time and source
reference. Existing 6.2-6.4 row artifacts are hash-linked and checked against
original raw rows. The [handoff report](../reports/phase6_handoff_verification.md)
and JSON results point to every artifact. The candidate manifest is not the
final loading approval: 6.6 reconciliation and 6.7 review still follow.
No processed CSV copies, credentials, API calls or MySQL writes are involved.

`reconcile_quality.py` implements Phase 6.6:

```bash
python -m pipeline.reconcile_quality
```

It rechecks the Phase 6.5 manifest, audit chain, rule records and all source
hashes, then independently assigns one final outcome to every raw position.
Excluded/rejected positions must appear exactly once in local row evidence;
the other positions are candidates. It compares per-batch and overall counts
to the handoff and saves a reconciliation report. Warnings remain separate.
No MySQL approval is issued until Phase 6.7 review.

`approve_quality.py` implements Phase 6.7:

```bash
python -m pipeline.approve_quality
```

It recomputes Phase 6.6 against the saved snapshot, checks 6.1-6.5 evidence,
rejects unresolved source rows, CSV mismatches, conflicting keys or failed
rules, and writes the final quality report and SHA-bound approved input
manifest. The manifest references the candidate batch list rather than copying
processed CSVs. Phase 7 must verify its references and build/run the full MySQL
loader; this approval does not load any records.

`preflight_full_load.py` implements Phase 7.1:

```bash
python -m pipeline.preflight_full_load
```

It verifies the approved Phase 6 references and all 3,780 saved file hashes,
checks the existing MySQL schema, then compares every existing fact with the
approved CSV business keys, labels and exact measures. A consistent read-only
snapshot keeps NULL distinct from reported zero. Mismatches stop before any
load; a GO result writes only local reports. Phase 7.2 should call the same
gate immediately before transactional writes rather than trust an older report.

`load_full.py` implements the one-batch Phase 7.2 loader. Preview an approved
batch without database access, then explicitly load that batch:

```bash
python -m pipeline.load_full --batch-id 2019-01_3901_all_hs2
python -m pipeline.load_full --batch-id 2019-01_3901_all_hs2 --execute
```

Execution reruns the full 7.1 gate, then verifies the selected raw/metadata/CSV
files and local quality rules again. It starts a UTC run and commits one InnoDB
batch containing source registration, staging, dimensions, new facts and
same-run quality results. Existing equal facts stay unchanged; conflicts roll
back the batch. The approved snapshot has no rejected rows, so none are written
to `rejected_records`; the rejected-row path is checked with an isolated fixture.
A failed run audit survives rollback. This CLI loads
only one explicitly named batch; use the Phase 7.3 coordinator below for the
full approved dataset.
Running `--execute` again creates a new run and source audit, while matching
facts remain unchanged.

`run_full_load.py` implements Phase 7.3. Its preview does not access MySQL.
`--limit` bounds a trial to the next unfinished batches; omit it for the full
saved dataset:

```bash
python -m pipeline.run_full_load
python -m pipeline.run_full_load --execute --limit 1
python -m pipeline.run_full_load --execute
```

Execution rechecks the complete approved snapshot and database, verifies
previously committed Phase 7 source, staging, quality and fact evidence, then
loads unfinished batches in manifest order. One UTC run covers that execution;
each batch commits independently. Progress after each commit is saved under
ignored `reports/generated/phase7/full_load/`. A later execution verifies and
skips completed batches, including those committed before a failed run. The
approved source files remain local and ignored by Git. The completed run
registered all 1,260 approved sources and 13,860 quality results; no HTTP calls
were made. A repeat execution verified all batches and exited without a new
run or writes.

`reconcile_full_load.py` implements Phase 7.4. It rechecks approved file hashes,
reads the completed execution evidence, and compares every staged row, quality
result, and fact to the approved CSVs in a consistent read-only MySQL snapshot:

```bash
python -m pipeline.reconcile_full_load --verify-rerun
```

`--verify-rerun` also invokes the completed loader once more and compares the
fact fingerprint and audit-table counters before and after. With all batches
already completed, that invocation exits without a new run or database write.
Results are saved in `reports/phase7_4_reconciliation_results.json` and its
verification report.

`report_full_load.py` implements the read-only Phase 7.5 report:

```bash
python -m pipeline.report_full_load
```

It compares live exact row and Phase 7 lineage counts to the Phase 7.4 audit,
then records MySQL's estimated allocated table and secondary-index bytes and
the index definitions. It writes the final Markdown and JSON reports under
`reports/`. No API call or database write is made.

The Phase 4 pilot loader is available; local execution requires schema setup
as described in [database/README.md](../database/README.md#phase-4-pilot-loading).
Preview without database access using `python -m pipeline.load_pilot`, then
explicitly load with `--execute --limit 1` or `--execute` for the nine batches.
The loader uses saved inputs only and never downloads Census data.

`reconcile_pilot.py` implements Phase 4.5 read-only reconciliation:

```bash
python -m pipeline.reconcile_pilot
```

It verifies all 27 input hashes and original load reports, recounts each raw
JSON/processed CSV, compares staging rows and business-key fact values, and
checks provenance, run/quality statuses and rejection counts. The server
enforces a repeatable-read consistent read-only transaction; the command
performs no API requests, database DML, DDL or reloads. It writes the small
`reports/phase4_reconciliation.md` and JSON results. A mismatch produces failed
results and a nonzero exit status. Run 2 is the main nine-batch baseline and
run 1 explains its 259 unchanged facts; source IDs alone are not used to match
unchanged facts. Later audit runs are not merged into this fixed checkpoint.

`verify_pilot_reload.py` implements Phase 4.6. Preview offline with
`python -m pipeline.verify_pilot_reload`; add `--execute` to capture snapshots,
reload all nine batches through the existing loader and compare exact fact
rows, dimension rows, prior audit rows and expected new-run audit growth.
It reuses reconciliation for the original and newly created run. Unknown
response sizes remain NULL. Saved snapshots retain exact decimals and timestamp
microseconds under ignored `reports/generated/phase4/rerun/`. Public evidence
is in `reports/phase4_rerun_verification.md` and `phase4_rerun_results.json`.
A repeat with `--execute` is a new database load, not a read-only check.

The root sample now wraps the same bounded extractor for January 2025,
port `2704`, HS2 `84`, and the 15 frozen countries:

```bash
python census_sample_test.py
```

It loads `.env` and writes to the same `mvp_v1` folders, leaving archived samples
unchanged. Those older all-country samples are not valid v1 modeling input.
The ranking scripts intentionally use broader selection populations; they do
not feed directly into monthly fact outputs. Both current extraction entrypoints
request the four monthly measures in [the shared dictionary](../DATA_DICTIONARY.md#mvp-collection-status).
