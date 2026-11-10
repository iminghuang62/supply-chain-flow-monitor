# Reports

Keep small, reviewed reports here. `sample_metrics.json` is a copy of the
existing Census sample's recorded measurements. Its latency and response size
describe that original run and will vary on later requests.

Phase 4.1 is recorded in [phase4_sample_verification.md](phase4_sample_verification.md)
and [phase4_sample_checksums.csv](phase4_sample_checksums.csv). Reproduce the
offline verification and ignored archive with
`python -m pipeline.verify_original_sample`. The original CSV's historical
Windows hash differs from its committed Git bytes only by CRLF/LF line endings;
the verification report documents both hashes without altering the sample.

Put generated exports and large artifacts in `generated/`, which is ignored.

Phase 4.2's agreed scope and nine-batch request list are in
[phase4_pilot_scope.txt](phase4_pilot_scope.txt). Begin loader development with
the verified cached 259-record batch. Phase 4.3 extracted or reused all nine
batches, totaling 2,234 validated unique records; see
[phase4_extraction_verification.md](phase4_extraction_verification.md) and
[phase4_extraction_results.json](phase4_extraction_results.json) for counts,
profiles, request metadata and file hashes. MySQL loading is complete as recorded
below; reconciliation and the full pilot's database reload comparison are also
complete. The consolidated Phase 4 report and estimates are linked below.
The generated cache is not included in a Git clone.

[phase4_load_verification.md](phase4_load_verification.md) records the Phase 4.4
loader, rollback and real-pilot tests in disposable MySQL, plus the current
successful local load. [phase4_load_results.json](phase4_load_results.json)
records both successful load runs and local counts: 2,234 unique facts, 2,493
retained staging rows and 10 source records. These are historical Phase 4.4
checkpoint files; their pending flags describe that earlier checkpoint.

[phase4_reconciliation.md](phase4_reconciliation.md) and
[phase4_reconciliation_results.json](phase4_reconciliation_results.json) record
the completed Phase 4.5 checks: all nine batches reconcile with zero unexplained
differences. Reproduce using `python -m pipeline.reconcile_pilot`. The command
uses a MySQL read-only consistent snapshot and writes only local reports.
Those files describe the Phase 4.5 checkpoint and remain unchanged.

[phase4_rerun_verification.md](phase4_rerun_verification.md) and
[phase4_rerun_results.json](phase4_rerun_results.json) record completed Phase 4.6:
run 3 reloaded all nine batches with 0 inserted and 2,234 unchanged facts.
Exact before/after fact fingerprints match, including source IDs and load
timestamps; dimensions and prior audit rows are unchanged. New-run lineage
and audit growth reconcile. Full local snapshots and the new execution report
are ignored under `generated/phase4/rerun/`, with hashes in the public results.

[phase4_pilot_report.md](phase4_pilot_report.md) consolidates Phase 4.1-4.7
evidence and records the GO decision for Phase 5. Its companion
[phase4_full_run_estimates.json](phase4_full_run_estimates.json) contains exact
calculations, assumptions and evidence hashes. The nine revalidated caches
leave 1,251 downloads out of 1,260 planned batches before retries. Mean-scaled
estimates are 312,760 rows and 159.7 MB of saved files; runtime is explicitly
an assumption-based scenario because HTTP latency was not measured. Historical
step reports remain unchanged; their pending flags describe earlier checkpoints.
Phase 4 is complete. Full extraction is not executed by this report.

Phase 5.1 is complete in [phase5_request_manifest.json](phase5_request_manifest.json)
and [phase5_manifest_verification.md](phase5_manifest_verification.md). The manifest
records all 1,260 requests with shared filters and 3,780 distinct output paths.
It contains no download outcomes or secrets. Regenerate offline with
`python -m pipeline.plan_extraction`; use `--check` for a read-only byte comparison
against the current verified frozen scope. Completed extraction is recorded below.

Phase 5.2 is recorded in
[phase5_request_safety_verification.md](phase5_request_safety_verification.md).
All 22 focused extraction tests passed using simulated responses; the full suite
reported 83 tests with six database integration classes skipped. The report covers
private key handling, frozen request filters, timeouts, retry bounds, Retry-After,
error pages and refusal to save invalid/secret-bearing payloads. No actual API key
or project database was accessed. That report describes the Phase 5.2 checkpoint.

Phase 5.3 is complete in
[phase5_request_metrics_verification.md](phase5_request_metrics_verification.md).
The [simulated execution report](phase5_request_metrics_example.json) uses mock
responses and a mock clock; it is not a download result or runtime estimate.
All 33 focused extractor tests passed; the full suite reported 94 tests with six
database integration classes skipped. New ignored execution reports record run
IDs, per-attempt byte/time metrics, outcomes and progress checkpoints. Historical
reports and caches remain unchanged. That report describes the Phase 5.3 checkpoint.

Phase 5.4 is complete in
[phase5_extraction_verification.md](phase5_extraction_verification.md) and
[phase5_extraction_results.json](phase5_extraction_results.json). The real run
completed all 1,260 batches: 1,251 downloads and nine caches, totaling 325,287
records with no retries or quality flags. The reviewed inventory includes the
paths, hashes, sizes and counts for all 3,780 expected output files. Extracts
remain local and ignored. The earlier restricted-network failure is explained
separately from the successful run. That report describes the Phase 5.4 checkpoint.

Phase 5.5 is complete in
[phase5_resume_verification.md](phase5_resume_verification.md) and
[phase5_resume_results.json](phase5_resume_results.json). The full rerun reused
all 1,260 cached batches, with 325,287 records, no HTTP attempts and identical
fingerprints for all 3,780 files. Temporary fixtures verified interrupted
recovery, five safe damaged-cache failures and exact CSV rebuilding from valid
raw cache. The four new safeguard tests passed; the suite reported 98 tests
with six database integration classes skipped. No credentials or database
were accessed. That report describes the Phase 5.5 checkpoint.

Phase 5.6 is complete in
[phase5_completeness_verification.md](phase5_completeness_verification.md) and
[phase5_completeness_results.json](phase5_completeness_results.json). Independent
reads reconcile raw JSON, metadata, CSV contents, the reviewed inventory and
original execution report for all 1,260 manifest batches. Every one of the 84
months has 15 validated port outcomes: 325,287 raw/processed records, 3,780 files,
zero failed/unexplained batches and zero no-data batches. Source bytes remain
unchanged. Seven new tests cover missing/corrupt/mismatched files, duplicates,
execution inconsistencies, confirmed empty responses, missing weights versus
zeros, private-path rejection and failed-audit reporting. No API, credentials
or MySQL access is needed. That report describes the Phase 5.6 checkpoint.

**Phase 5 is complete.** Phase 5.7's
[final extraction report and Phase 6 handoff](phase5_extraction_report.md) and
[handoff results](phase5_handoff_results.json) consolidate the completed work.
A fresh read-only audit matched all 1,260 batches, 325,287 records, 3,780 files
and the Phase 5.5/5.6 dataset fingerprint. Evidence hashes connect the original
successful and failed runs, cached verification, inventory and current snapshot.
The report explains separate transfer of ignored data, reproduction commands,
preserved unknown measurements and remaining Phase 6/7 work. It does not claim
that the teammate has already received the data or that the full dataset is
loaded into MySQL. Earlier checkpoint reports and their historical pending
flags remain unchanged.

`public_free_resources.md` records public/free data access, all pinned package
licenses, optional-service distinctions, and the checks needed for new resources.

Use [the shared data dictionary](../DATA_DICTIONARY.md) for measure definitions,
USD/kg units, monthly/YTD periods, and chart/export labels. The recorded sample
metrics describe the original run, whose raw and cleaned files lack the
containerized-vessel weight field now required by monthly extraction.

`mvp_extraction_plan.json` is the latest offline/download plan without secrets.
`mvp_scope_audit.md` records scope enforcement, offline validation, and the
bounded live pilot. Per-execution results go under ignored
`generated/mvp_extraction/`; a limited run does not imply full-MVP completion.

`port_selection_method.md` documents the 2019–2023 all-port import-value ranking
and why port selection precedes full extraction. After a successful ranking,
`port_selection_summary.md`, `port_ranking_2019_2023.csv`, and
`port_selection_evidence.json` record the actual results and validation.

`hs2_selection_method.md` explains two-digit commodity groups and their
selection within the frozen ports. A successful HS2 run writes
`hs2_selection_summary.md`, `hs2_ranking_2019_2023.csv`, and
`hs2_selection_evidence.json` with actual coverage and reconciliation results.

`country_selection_method.md` explains the exact 15-country coverage objective,
Schedule C eligibility, and the reconciled December-YTD acquisition method.
Successful runs produce `country_selection_summary.md`,
`country_ranking_2019_2023.csv`, `country_selection_evidence.json`, and
`country_coverage_by_port_hs2.csv` with the actual result and series-level coverage.
