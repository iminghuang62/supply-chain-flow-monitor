# Phase 6.7 final data-quality review

**Decision: GO for Phase 7 input loading.** At 2026-11-11T01:31:20.970235+00:00 (UTC),
the [approved input manifest](phase6_approved_input_manifest.json) bound the
verified Phase 6.5 candidate manifest and Phase 6.6 reconciliation by SHA-256.
The approved input is 1,260 month-port batches
with 325,287 accepted rows. Phase 7 still must implement
and run the full MySQL loader and recheck every referenced file before writing.

## Completeness and final outcomes

| Check | Result |
| --- | ---: |
| Verified batches / source files | 1,260 / 3,780 |
| Raw source rows | 325,287 |
| Accepted / excluded / rejected | 325,287 / 0 / 0 |
| Rows with warnings (not another outcome) | 0 |
| Passed / warning / failed rule results | 13,860 / 0 / 0 |
| Processed CSV field mismatches | 0 |
| Duplicate / conflicting business keys | 0 / 0 |

Every batch reconciles: raw = accepted + excluded + rejected. Confirmed
aggregate and identical duplicate exclusions are tracked separately from
invalid rows. There are no unresolved rejected rows or failed quality rules.
Rejection reasons: `{"scope": {}, "values": {}}`.
Warning reasons: `{}`.

## Completeness of observed codes and business keys

The frozen scope contains 84 months, 15 ports, 20 HS2 groups and 15 countries.
Observed accepted rows cover 84 months,
15 ports, 20 HS2 groups
and 15 countries. There are
325,287 observed keys of 378,000
possible frozen combinations (86.05% occupancy).
The 52,713 unobserved combinations are **missing
observations, not reported zeros**. Occupancy is not import-value coverage or
proof that every possible country/commodity combination traded.

## Value ranges, zeros and missingness

These source fields were validated as separate exact whole-number measures.
Import value is USD; vessel, air and containerized vessel weights are separate
kg fields. Zeros are reported values and are not counted as missing.

| Source field | Observed | Missing | Reported zeros | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| GEN_VAL_MO | 325,287 | 0 | 34,605 | 0 | 19266915057 |
| VES_WGT_MO | 325,287 | 0 | 150,129 | 0 | 1253054232 |
| AIR_WGT_MO | 325,287 | 0 | 211,085 | 0 | 19526694 |
| CNT_WGT_MO | 325,287 | 0 | 154,110 | 0 | 282851779 |

Missing optional weights remain NULL, while missing required import value is
rejected. No missing values were converted to zero. Containerized vessel weight
overlaps vessel weight and must not be added to it.

## Loading handoff

Phase 7 should read `phase6_approved_input_manifest.json`, verify its referenced
candidate manifest and reconciliation hashes, then verify each listed raw,
metadata and processed CSV file before loading. Keep the ignored local row and
rule JSONL evidence with the matching dataset snapshot; a Git clone alone lacks
the downloaded source files. Register the run and source files in MySQL first,
then map batch/path/checksum references to database IDs and persist rejection
and quality evidence with the same-run relationship enforced. The Phase 7 loader
must preserve NULL weights, exact integer values and one fact per business key.

Repeat this offline decision with `python -m pipeline.approve_quality`. It
recomputes reconciliation and checks the prior audit chain without changing
source files or accessing credentials, the Census API or MySQL.
