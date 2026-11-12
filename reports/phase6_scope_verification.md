# Phase 6.2 scope and reporting-level verification

Audit: **COMPLETE**; scope quality: **PASS**.
Checked 2026-11-10 (America/Los_Angeles). [Results](phase6_scope_results.json) record
all batch counts, reasons, source references, policy and checks.

| Outcome | Rows or batches |
| --- | ---: |
| Planned / audited batches | 1,260 / 1,260 |
| Raw data rows, excluding headers | 325,287 |
| Scope-passing rows | 325,287 |
| Excluded confirmed aggregates | 0 |
| Rejected rows | 0 |

Every batch must reconcile: raw rows = scope-passing + excluded + rejected.
Each row has one scope outcome; reason counts can overlap and must not be
summed as row totals. Scope-passing does not mean final acceptance for MySQL.
The recorded observed member counts describe returned rows, not a requirement
that every possible country/HS2 combination be present.

## Classification policy

Policy `scope_v1` checks identifiers without trimming, padding or numeric
coercion. YEAR/MONTH must form a frozen month and match the requested batch;
optional time must agree. PORT must have four ASCII digits, belong to the frozen
15 ports and match the request. I_COMMODITY must have two ASCII digits and be
in the frozen 20 HS2 groups. COMM_LVL must be HS2; SUMMARY_LVL must be DET.
Individual CTY_CODE values must have four ASCII digits and be in the frozen
15-country list. Leading zeros remain part of the strings.

Partition, commodity and reporting-level failures take precedence over aggregate
exclusion. Only CTY_CODE='-' is currently confirmed as an excludable all-country
total, based on the original sample and documented selection method. It is
excluded only when the other partition/level checks pass. Unknown codes, name
patterns and non-DET groupings (including CGP) are not silently declared benign
aggregates: they are rejected for review. No other aggregate code is inferred.

The checker revalidates Phase 6.1 in memory, without replacing its evidence,
then checks raw files again while classifying and compares all 3,780 input
file fingerprints afterward. Current fingerprint:
`3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.

## Reasons and retained evidence

None.

Excluded/rejected raw records are saved locally in ignored
`reports/generated/phase6/scope/376457d3fa874115a88fd2d62d16371e/exceptions.jsonl`: **0 records**, 0 bytes,
SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. An empty JSONL file means no exceptions occurred;
it does not mean evidence is missing. Records retain batch ID, source path and
checksum, one-based data-row position, disposition, reasons and raw_record JSON.
The run's UTC audit time is recorded in these results and applies to the artifact.
No passing-row CSV copy or final approved-input manifest is created in this step.

## Reproduction and next steps

```bash
python -m pipeline.verify_quality_scope
```

Use the matching local snapshot and original execution report plus the committed
6.1 evidence. Each execution creates a new ignored exception artifact and refreshes
only these two scope reports. Missing/changed inputs stop before classification
approval; there is no repair or replacement download. Scope rejections are
retained with reasons and cause nonzero exit after reports are saved. Structural
or reference failures stop before publishing new scope reports. The existing
raw/metadata/CSV files and historical reports remain unchanged. No credentials,
API requests, MySQL access or database IDs are used.

Phase 6.3 numeric/database checks, 6.4 duplicate/coverage profiling and 6.5-6.7
final evidence, reconciliation and quality approval remain pending. Reuse this
scope disposition when deciding final outcomes so an excluded/rejected source
row is not counted again. Phase 7 will map source references to database IDs
and persist audit records using the agreed schema.
