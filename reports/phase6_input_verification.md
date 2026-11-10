# Phase 6.1 input and schema verification

Result: **COMPLETE**. Checked 2026-11-10 (America/Los_Angeles).
This check verifies the frozen Phase 5 snapshot and response structures before
Phase 6 row-level quality work. [Results](phase6_input_results.json) include
every batch outcome, required fields, evidence hashes and issues.

| Check | Result |
| --- | ---: |
| Planned / verified batches | 1,260 / 1,260 |
| Failed batches | 0 |
| Files read | 3,780 |
| Saved bytes | 165,099,080 |
| Raw / processed rows | 325,287 / 325,287 |
| Confirmed no-data batches | 0 |
| Batches with agreeing repeated raw columns | 1,260 |

The checker verifies frozen selections and the deterministic request manifest,
then checks the reviewed inventory and original execution reference against
the final Phase 5 handoff. Only manifest-listed raw JSON, metadata and CSVs
are inputs. Checksums and sizes must match; metadata must bind the expected
request, scope, raw checksum, retrieval provenance and structural row count.
Ranking files and original samples are outside this input set.

HTTP 200 payloads require a JSON table with all 15 distinct required raw fields.
Each row must match the header width. Repeated identifiers are accepted only
when their values agree; optional columns are allowed. HTTP 204 requires a
saved null payload, zero rows and agreeing metadata/CSV/outcome. A header-only
200 table can also represent confirmed no-data; missing files cannot.
Processed CSV headers and row widths must match the established output schema.
Field values are not converted, repaired or filtered in this step.

All readable files are hashed again to detect changes during the check.
Dataset fingerprint: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.
The expected fingerprint from Phase 5 is `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.

## Issues

None. All required files and response structures passed.

## Reproduction and next steps

```bash
python -m pipeline.verify_quality_inputs
```

The command requires the matching local caches and original full-extraction
execution report, which are ignored and absent from a Git clone. It writes
only this report and its JSON results. Failed batch checks produce issue
reports and a nonzero exit; invalid reference inputs stop before reports are
replaced. Errors omit raw data values and private details. No environment
file, HTTP request, extraction rerun, CSV rewrite or MySQL operation is used.
Earlier reports, raw files and source metadata remain unchanged.

Phase 6.2-6.7 remain pending. Passing structure does not approve individual
records for loading: reporting levels and membership, numeric/database limits,
missing-value policy, exclusions/rejections, duplicates, profiling and final
approved inputs are checked in those steps. Phase 7 persists audit evidence
with registered source IDs and the same-run constraint.
