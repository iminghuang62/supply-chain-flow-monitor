# Phase 6.3 numeric and SQL compatibility verification

Audit **COMPLETE**; value/CSV quality **PASS**.
Checked at 2026-11-10T22:06:49.005912+00:00 (UTC). [Structured results](phase6_value_results.json)
contain all batch counts and bind this audit to the historical 6.2 evidence.

| Outcome | Count |
| --- | ---: |
| Planned / audited batches | 1,260 / 1,260 |
| Raw rows / scope-passing rows | 325,287 / 325,287 |
| Previously excluded / rejected | 0 / 0 |
| Value-passing rows | 325,287 |
| Newly rejected rows | 0 |
| Rows with warnings / passing rows with warnings | 0 / 0 |
| CSV field mismatches | 0 |

All input checks passed: **True**. All CSV fields and
row counts match the derived representation: **True**.
Raw rows = value-passing + newly rejected + previously excluded + previously rejected.
Each row has one outcome; reasons and warnings can overlap. Warnings are not
additional rejected rows. Final acceptance awaits 6.4-6.7, including duplicates.

## Value and missingness policy

Policy `values_v1` accepts ASCII digit strings as exact Python integers,
with 0 <= value < 10^20 for the four DECIMAL(20,0) fact measures. No float
conversion is used. Leading numeric zeros do not change the number; identifiers
retain their original string form. Negative, fractional, scientific notation,
comma-formatted, whitespace-only and malformed values are rejected, not repaired.
JSON numbers/booleans and text placeholders such as N/A are rejected too.

GEN_VAL_MO is required and stays in USD. VES_WGT_MO, AIR_WGT_MO and CNT_WGT_MO
remain separate kg measures; container weight overlaps vessel weight and must
not be added to it. Empty strings or JSON null weights become None/SQL NULL
with a warning, while a reported zero stays zero. Missing import value is rejected.
Absent observations are never synthesized as zero-valued records. Container
weight above observed vessel weight is a warning; neither number is clipped.

PORT_NAME and CTY_NAME must be nonblank UTF-8 strings of at most 255 characters.
I_COMMODITY_LDESC must be nonblank UTF-8 text of at most 65,535 bytes. LAST_UPDATE
is preserved as source text (including "0" or an empty string), at most 64
characters, or null. Limits match the agreed CREATE scripts; TEXT byte sizing
follows the [MySQL storage requirements](https://dev.mysql.com/doc/refman/8.4/en/storage-requirements.html).
No database connection or schema migration is performed. This step does not
certify loader-specific run/file metadata or server configuration.

## Observed measure profiles

These counts cover value-passing raw rows. Zero counts are a subset of observed
values, never of missing values. Min/max exclude missing observations.

| Source field | Observed | Missing | Zeros | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| GEN_VAL_MO | 325,287 | 0 | 34,605 | 0 | 19266915057 |
| VES_WGT_MO | 325,287 | 0 | 150,129 | 0 | 1253054232 |
| AIR_WGT_MO | 325,287 | 0 | 211,085 | 0 | 19526694 |
| CNT_WGT_MO | 325,287 | 0 | 154,110 | 0 | 282851779 |

Rejection reasons: `{}`.
Warning reasons: `{}`.

## Evidence and reproduction

```bash
python -m pipeline.verify_quality_values
```

The verifier rechecks 6.1 and 6.2 in memory and reuses their scope outcomes.
Only scope-passing rows receive value checks. It compares every processed field
in source order, including numeric NULL/zero representation, labels and warning
flags. CSV discrepancies block approval and remain separate from raw-row
rejections. Row-count mismatches are recorded per batch. Unusable structures or
changed inputs stop before publishing new reports; quality failures save evidence
then exit nonzero. Duplicate handling and final approved-file selection follow later.

Local evidence: `reports/generated/phase6/values/7dcead627ce548818c0c7939caca0013/evidence.jsonl` (0 records, 0 bytes),
SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. Each warning/rejection/CSV discrepancy record retains
batch ID, source path/hash, one-based data-row position, raw record and separate
reason/warning lists. This report's UTC time applies to the artifact. An empty
artifact documents zero exceptions. Keep this ignored file with the local snapshot
for the Phase 7 audit handoff; the reports do not contain database IDs.

All 3,780 production input files are preserved; no duplicate processed CSVs are
created. Dataset fingerprint: `3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`.
No Census calls, credentials or MySQL access were used. Phase 6.4-6.7 and the
Phase 7 database audit writes remain pending.
