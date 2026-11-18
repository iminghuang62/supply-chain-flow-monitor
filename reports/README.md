# Reports

## Generated output folders

Generated outputs are grouped by phase, then by step:

```text
reports/generated/
  phase9/
    step_1/ ... step_4/   # EDA, growth, concentration, eligibility
    runs/                # Versioned forecasting and scoring evidence
  phase10/
    step_1/ ... step_7/   # Saved query CSV outputs
  phase11/
    snapshots/           # Frozen experiment inputs
    runs/                # Experiment plans and timings
```

The former `phase9_1`–`phase9_4` and `phase10_1`–`phase10_7` output
folders have moved into their phase directories as `step_N`. Current reports,
result-file paths and output commands use this layout. Report filenames stay
unchanged. Archived source copies and historical receipts inside `runs/` retain
their original bytes and may mention the former layout. This folder migration
does not rerun experiments or update historical source checksums.

Start with the completed phase reports:

- [Phase 4 pilot report](phase4_pilot_report.md): pilot results, load checks and the decision to proceed.
- [Phase 5 extraction report and Phase 6 handoff](phase5_extraction_report.md): final dataset, measurements and teammate instructions.
- [Phase 5 handoff results](phase5_handoff_results.json): evidence hashes and the verified dataset snapshot.
- [Phase 12.6 acceptance checklist](phase12_6_acceptance_checklist.md): verified Phase 9 restore, live Q1/Q2/Q6/Q7 dashboard comparisons, Windows acceptance, and both teammates' sign-offs.
- [Phase 13 integration report](phase13_integration_report.md) and [clean setup runbook](phase13_integration_runbook.md): isolated restore, full reconciliation, saved SQL and dashboard checks, plan comparison, and pending joint demo review.

Phases 5, 6, and 7 are complete. The final Phase 7 load and size report is
[here](phase7_5_full_load_report.md).
Earlier step reports are historical checkpoints; their
pending flags describe the state when each report was written.

## Scope selection and schema

| Topic | Method and results | Supporting data |
| --- | --- | --- |
| Ports | [Method](port_selection_method.md), [summary](port_selection_summary.md) | [Ranking](port_ranking_2019_2023.csv), [evidence](port_selection_evidence.json) |
| HS2 commodities | [Method](hs2_selection_method.md), [summary](hs2_selection_summary.md) | [Ranking](hs2_ranking_2019_2023.csv), [evidence](hs2_selection_evidence.json) |
| Origin countries | [Method](country_selection_method.md), [summary](country_selection_summary.md) | [Ranking](country_ranking_2019_2023.csv), [coverage](country_coverage_by_port_hs2.csv), [evidence](country_selection_evidence.json) |
| Frozen extraction scope | [Historical scope audit](mvp_scope_audit.md) | [Latest extraction plan](mvp_extraction_plan.json) |
| Phase 3 schema | [Historical review and fixes](phase3_review.md) | [Current database instructions](../database/README.md), [data dictionary](../DATA_DICTIONARY.md) |

Ranking extracts select the frozen population; they are separate from the
monthly production dataset. The latest extraction plan is generated planning
output, not proof of download completion.

## Phase 4 evidence

| Step | Report or scope | Structured evidence |
| --- | --- | --- |
| 4.1 Original sample | [Verification](phase4_sample_verification.md) | [Reconciled checksums](phase4_sample_checksums.csv), [historical checksums](sample_checksums.csv) |
| 4.2 Pilot selection | [Nine-batch scope](phase4_pilot_scope.txt) | — |
| 4.3 Pilot extraction | [Verification](phase4_extraction_verification.md) | [Results](phase4_extraction_results.json) |
| 4.4 MySQL pilot load | [Verification](phase4_load_verification.md) | [Results](phase4_load_results.json) |
| 4.5 Count reconciliation | [Report](phase4_reconciliation.md) | [Results](phase4_reconciliation_results.json) |
| 4.6 Duplicate-free rerun | [Verification](phase4_rerun_verification.md) | [Results](phase4_rerun_results.json) |
| 4.7 Consolidated pilot | [Final report](phase4_pilot_report.md) | [Full-run estimates](phase4_full_run_estimates.json) |

## Phase 5 evidence

| Step | Report | Structured evidence |
| --- | --- | --- |
| 5.1 Request planning | [Verification](phase5_manifest_verification.md) | [Request manifest](phase5_request_manifest.json) |
| 5.2 Request safeguards | [Verification](phase5_request_safety_verification.md) | — |
| 5.3 Measurements | [Verification](phase5_request_metrics_verification.md) | [Simulated example](phase5_request_metrics_example.json) |
| 5.4 Full extraction | [Verification](phase5_extraction_verification.md) | [File inventory and results](phase5_extraction_results.json) |
| 5.5 Resume and cache checks | [Verification](phase5_resume_verification.md) | [Results](phase5_resume_results.json) |
| 5.6 Completeness reconciliation | [Verification](phase5_completeness_verification.md) | [Results](phase5_completeness_results.json) |
| 5.7 Consolidated extraction | [Final report and handoff](phase5_extraction_report.md) | [Handoff results](phase5_handoff_results.json) |

The complete selected dataset has 1,260 batches, 325,287 records and 3,780
raw/metadata/CSV files. Use only the manifest-listed files for Phase 6.
JSON results and CSV evidence support verification; they are not duplicates
of the readable reports. Preserve files referenced by hashes or pipeline code.

## Phase 6 evidence

| Step | Report | Structured evidence |
| --- | --- | --- |
| 6.1 Input integrity and schema | [Verification](phase6_input_verification.md) | [Results](phase6_input_results.json) |
| 6.2 Scope and reporting levels | [Verification](phase6_scope_verification.md) | [Results](phase6_scope_results.json) |
| 6.3 Numeric values and SQL limits | [Verification](phase6_value_verification.md) | [Results](phase6_value_results.json) |
| 6.4 Duplicates and observed coverage | [Verification](phase6_duplicate_verification.md) | [Results](phase6_duplicate_results.json) |
| 6.5 Candidate input and quality evidence | [Handoff](phase6_handoff_verification.md) | [Manifest](phase6_candidate_input_manifest.json), [results](phase6_handoff_results.json) |
| 6.6 Source-row reconciliation | [Verification](phase6_reconciliation_verification.md) | [Per-batch results](phase6_reconciliation_results.json) |
| 6.7 Final quality review and input approval | [Final report](phase6_quality_report.md) | [Approved input manifest](phase6_approved_input_manifest.json) |

All 325,287 rows are candidate inputs across 1,260 verified batches, with
3,780 source files unchanged. The 13,860 quality-rule records all passed;
excluded and rejected counts are zero. The handoff references ignored local
rule and row-evidence files that must travel with the matching snapshot.
Every batch also passed the independent 6.6 row-outcome reconciliation:
325,287 raw = 325,287 accepted + 0 excluded + 0 rejected. The 6.7 approved
manifest binds these inputs for Phase 7; the full database load remains pending.

## Phase 7 evidence

| Step | Report | Structured evidence |
| --- | --- | --- |
| 7.1 Full-load preflight | [Verification](phase7_preflight_verification.md) | [Results](phase7_preflight_results.json) |
| 7.2 One-batch MySQL loader | [Verification](phase7_2_loader_verification.md) | [Results](phase7_2_loader_results.json) |
| 7.3 Full approved-data load | [Verification](phase7_3_full_load_verification.md) | [Results](phase7_3_full_load_results.json) |
| 7.4 Full-load reconciliation and rerun | [Verification](phase7_4_reconciliation_verification.md) | [Results](phase7_4_reconciliation_results.json) |
| 7.5 Final load and MySQL size report | [Report](phase7_5_full_load_report.md) | [Results](phase7_5_full_load_results.json) |

All 3,780 approved files and the MySQL schema passed; all 2,234 existing pilot
facts match the approved snapshot. The remaining 323,053 facts are candidates
for insertion at that checkpoint. The preflight makes no database writes.
The 7.2 trial then inserted 260 approved facts and verified a separate rollback.
Phase 7.3 loaded the remaining approved batches. MySQL now has 325,287 unique
facts, 1,260 Phase 7 source records, 325,287 Phase 7 staging rows and 13,860
Phase 6 quality results linked to their Phase 7 runs and sources. Phase 7.4
independently matched all of those rows to the approved files and confirmed a
repeat leaves the fact fingerprint and audit counts unchanged. Phase 7.5
measured exact table counts and estimated MySQL data and index space.

## Other references and generated files

- [Public and free resources](public_free_resources.md) records data access and software licensing.
- [Original sample metrics](../sample_metrics.json) retain historical response size and timing; these are not current extraction measurements.
- `generated/` is ignored for new files, although two older execution reports are already tracked.
- Keep execution reports, database snapshots, archived sample evidence and handoff lists referenced by the reports.
- Document preview PNG/PDF files are temporary and can be regenerated when reviewing the project document.
- Downloaded extracts and generated evidence needed by verifiers are not supplied by a Git clone; see the Phase 5 handoff for transfer instructions.
