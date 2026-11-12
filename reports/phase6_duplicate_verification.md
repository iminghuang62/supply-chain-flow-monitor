# Phase 6.4 duplicate and observed coverage verification

Audit **COMPLETE**; duplicate quality **PASS**.
Checked at 2026-11-10T22:17:55.387098+00:00 (UTC). [Structured results](phase6_duplicate_results.json)
hold batch outcomes, scope coverage and the bound Phase 6.3 snapshot.

| Outcome | Count |
| --- | ---: |
| Planned / audited batches | 1,260 / 1,260 |
| Raw rows / value-passing rows | 325,287 / 325,287 |
| Distinct observed business keys | 325,287 |
| Duplicate keys / conflicting keys | 0 / 0 |
| Provisional accepted rows | 325,287 |
| Identical extra rows excluded | 0 |
| Conflicting rows rejected | 0 |
| Previously excluded / rejected | 0 / 0 |

Every batch reconciles: raw = provisional accepted + previously excluded/rejected
+ identical extra rows excluded + conflicting rows rejected. Each source row has
one provisional outcome. Final approved input selection and quality-rule evidence
follow in Phase 6.5-6.7; this step has not loaded MySQL.

## Duplicate policy

The natural key is `(period, port_code, country_code, hs2_code)`, matching the
MySQL fact table's unique port-country-commodity-period grain. Only rows passing
6.2 and 6.3 enter this check. The four exact fact measures and port, country and
commodity labels must agree for a duplicate to be identical. LAST_UPDATE is
source-file metadata, not a fact value. When all load-relevant fields agree, the
earliest row in frozen manifest order and then source row order is canonical;
extra rows are excluded with an explicit reason. If any copy conflicts, **every
row with that key is rejected**, including any earlier identical copies. No
arbitrary first value is approved. Original records and source positions are
retained for review. The rule applies across all response files, even though
the current manifest assigns each month-port partition to one batch.

## Observed coverage

The frozen scope has 378,000 possible month-port-country-HS2 keys.
It contains 325,287 distinct observed keys; 52,713
possible keys had no passing source row. Provisional accepted key occupancy is
**86.05%**. This is key occupancy, **not** import-value
coverage or proof of API completeness. An unobserved combination is missing,
not a reported zero. Coverage includes 84 months,
15 ports, 20 HS2 groups
and 15 countries with at least one accepted row.
There are 0 month-port batches with no accepted
row. Per-month, port, commodity, country and batch counts are in the JSON results.

## Evidence and reproduction

```bash
python -m pipeline.verify_quality_duplicates
```

The checker revalidates the earlier audit chain in memory, verifies source hashes
while reading, then rechecks all 3,780 files afterward. The fingerprint remains
`3e18b47079b21ca653f1d1e4fdcf7269ea8eaa761636d4c387dad4b395881a37`. An ignored local JSONL artifact at
`reports/generated/phase6/duplicates/0753b53be5a34522b7c2fafb45b9c335/duplicates.jsonl` retains 0 duplicate records (0 bytes),
SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`. Each record has the key, source path/hash, one-based raw
row number, outcome, reason and original raw record. An empty file explicitly
records zero duplicates. The UTC audit time above applies to the artifact.

No input files were rewritten and no extra processed CSV was created. A changed
or incomplete snapshot stops before report publication; conflicting duplicates
save evidence and cause a nonzero exit. No credentials, Census requests or MySQL
connections are used. Phase 6.5-6.7 still need final evidence, reconciliation and
load approval.
