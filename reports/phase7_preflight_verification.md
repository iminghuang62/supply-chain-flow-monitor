# Phase 7.1 full-load preflight

**GO** at 2026-11-12T03:45:42.244034+00:00 (UTC). The approved Phase 6 snapshot,
MySQL schema and existing fact overlap passed the read-only checks.
[Structured results](phase7_preflight_results.json) contain the counts and
source fingerprints.

| Check | Result |
| --- | ---: |
| Approved month-port batches | 1,260 |
| Verified raw, metadata and CSV files | 3,780 |
| Approved CSV rows | 325,287 |
| Existing facts | 2,234 |
| Existing facts matching approved keys, labels and measures | 2,234 |
| Conflicting / unexpected existing facts | 0 / 0 |
| Candidate new facts | 323,053 |

The schema check passed on MySQL 8.4.11 in database
`supplychain`. Existing fact comparisons use exact integers and keep
NULL distinct from reported zero. Source files were hashed before and after
the comparison. No API calls or database writes occurred. This is a snapshot,
not the full load: Phase 7.2 must rerun the gate just before writing, then
apply one transactional batch at a time. A changed file, missing constraint,
conflicting fact or unexpected existing key stops preflight.
