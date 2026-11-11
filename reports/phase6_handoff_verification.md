# Phase 6.5 candidate input and quality-evidence handoff

**COMPLETE** at 2026-11-11T00:36:04.895427+00:00 (UTC). The
[candidate input manifest](phase6_candidate_input_manifest.json) lists
1,260 batches and 3,780 bound raw/metadata/CSV files.
[Structured results](phase6_handoff_results.json) record the checksum chain,
local evidence and quality-rule totals. The candidate manifest is **not yet the
final loading approval**; 6.6 reconciliation and 6.7 review remain pending.

| Current outcome | Rows or records |
| --- | ---: |
| Raw rows | 325,287 |
| Candidate rows | 325,287 |
| Excluded rows | 0 |
| Rejected rows | 0 |
| Rows with warnings | 0 |
| Quality-rule records | 13,860 |

Every batch has a month, port, batch ID, raw path/checksum, all three file
paths/checksums/sizes, and expected row counts. The files remain in their
existing locations. Raw = candidate + excluded + rejected; warnings can overlap
candidate rows and are not an extra disposition. No data CSV was copied.

## Rule and row evidence

Eleven named rules are recorded once per source batch in an ignored UTF-8 JSONL
artifact. Each entry contains its rule name (under the MySQL VARCHAR(100) limit),
pass/warning/fail status, affected-row count, UTC check time, batch ID and source
path/checksum. Counts by status: `{"pass": 13860}`.
Rule counts can overlap, so they are not added to raw-row outcome totals.

Local rule evidence: `reports/generated/phase6/handoff/789142e0bc5443fd850814d55e92ffbd/quality_rules.jsonl` (13,860 records,
4,363,380 bytes), SHA-256 `e7b0a51836c4870f54e261859b8ffdb89d16da9a891962adf1f756d11987123b`.

Earlier result references:

- Phase 6.1: `reports/phase6_input_results.json` SHA-256 `af137bc0673442f15dbc1c37d929df80afd0858ad1b3bb3cb446e96c657ef3c8`
- Phase 6.2: `reports/phase6_scope_results.json` SHA-256 `58df97480cc58237e829ac3ea1cc9de55256323c9ddb70c2ffb701123a4c765c`
- Phase 6.3: `reports/phase6_value_results.json` SHA-256 `2f1740b5b6b3ba555d4abbdee1072f50374c4652a663c3e169b6a730a9481e48`
- Phase 6.4: `reports/phase6_duplicate_results.json` SHA-256 `ae1cb857ae7d1b11e53227a8d0e361c72329fba1cd6b111474ddd3eed973b86b`

Earlier row evidence, with separate warnings, exclusions and rejections:

- Phase 6.2 row evidence: `reports/generated/phase6/scope/376457d3fa874115a88fd2d62d16371e/exceptions.jsonl` (0 records), SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- Phase 6.3 row evidence: `reports/generated/phase6/values/7dcead627ce548818c0c7939caca0013/evidence.jsonl` (0 records), SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- Phase 6.4 row evidence: `reports/generated/phase6/duplicates/0753b53be5a34522b7c2fafb45b9c335/duplicates.jsonl` (0 records), SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`

Each referenced row was checked against the original raw response by batch,
source hash and one-based row position. Empty JSONL files explicitly document
zero exceptions. Keep these ignored files with the local snapshot when handing
it to a teammate. The UTC audit time above applies to the new rule artifact;
the earlier reports retain their original check times.

## Reproduction and database handoff

```bash
python -m pipeline.prepare_quality_handoff
```

The command rechecks 6.1-6.4 evidence and all source file hashes without
changing saved raw or processed data. If evidence or counts differ, publication
stops. The saved candidate manifest points to validated processed CSVs and the
matching raw/metadata sources; Phase 6.6-6.7 will finalize reconciliation and
approval. Phase 7 registers a pipeline run and its source files, maps local
batch/path/checksum references to IDs, then stores rejected rows and quality
results using those IDs. No run or source_file_id is invented in Phase 6.
No credentials, Census calls or MySQL connections were used.
