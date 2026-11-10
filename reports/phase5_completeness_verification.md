# Phase 5.6 extraction completeness verification

Result: **COMPLETE**. Verified 2026-11-09 (America/Los_Angeles).
An independent file audit compared the frozen request manifest, raw JSON,
metadata, processed CSVs, reviewed Phase 5.4 inventory and original execution
report. It did not rerun extraction, rewrite data, read credentials, call the
API or access MySQL. [Machine-readable results](phase5_completeness_results.json)
contain all batch outcomes, monthly coverage, reference hashes and issues.

| Check | Result |
| --- | ---: |
| Planned / validated batches | 1,260 / 1,260 |
| Failed or unexplained batches | 0 |
| Confirmed no-data batches | 0 |
| Raw / processed records | 325,287 / 325,287 |
| Quality-flagged records | 0 |
| Files read | 3,780 |
| Saved bytes | 165,099,080 |
| HTTP calls | 0 |

Every month must have a validated outcome for every frozen port. Raw payloads
are parsed using the established extraction scope/value rules; the independent
audit compares CSV headers and every field against those parsed rows, preserving
missing weights as empty fields and reported zeros as 0. It checks business-key
uniqueness, source provenance, detailed HS2 filters, file checksums, row counts,
status and the execution totals. Empty results count as confirmed no-data only
when a valid 204/null or 200/header-only response agrees with the saved metadata,
CSV and original execution outcome. A missing file is never treated as no-data.

No rows are excluded by this extraction parser: any invalid raw row fails its
batch. For a successful audit, raw = parsed = CSV = metadata = inventory =
execution counts, with zero unexplained exclusions. Each parsed row belongs to
its manifest month and port, so validated disjoint batches cannot share a
business key. Absent country/HS2 combinations are not invented as zeros; the
possible-key ceiling is not an expected observed row count.

All readable dataset files are hashed again at the end to detect changes during
the audit. Current dataset fingerprint: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.
This verifies the local snapshot; it does not prove Census has never revised
historical data or guarantee every possible observation was published.

## Issues

None. All planned batch outcomes and month-port coverage are explained.

## Reproduction and handoff

```bash
python -m pipeline.verify_extraction_completeness
```

The command reads only the manifest-listed dataset and reviewed references,
and writes these two reports. It requires the matching local Phase 5.4 caches
and original ignored execution report, which a Git clone does not include.
Failed data checks produce an issue report and nonzero exit status; invalid
planning/reference inputs stop before reports are replaced. No automatic repair
or replacement download occurs. Earlier extraction/resume evidence is preserved.
Files outside the manifest (such as ranking data and samples) are not inputs.
Phase 5.7's final handoff, Phase 6's detailed quality audit and Phase 7's full
MySQL load remain pending.
