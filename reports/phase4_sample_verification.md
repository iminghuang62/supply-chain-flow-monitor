# Phase 4.1 original sample verification

Result: **PASS**. Verified 2026-11-07 (America/Los_Angeles).

## Source and archive

The three original January 2025 sample files were copied byte-for-byte from
Git commit `fa2f6a045aa6963aab1c426ae95976cbe6b0d9bd`. The archive is under
`reports/generated/phase4/original_sample/` and is ignored by Git; the source
files remain available in the recorded Git commit. Working sample files were
not overwritten. No API call, environment-file read, or database connection
was made by the verifier.

## Record checks

| Check | Verified result |
| --- | --- |
| Reporting partition | January 2025, Los Angeles port 2704, HS2 84 |
| Raw data rows, excluding header | 66 |
| Individual-country detail rows | 65 |
| Excluded all-country total | 1 |
| Duplicate port-country-HS2-year-month keys | 0 |
| CSV versus cleaned JSON | All 65 records match, including field values and order |
| Repeated source columns | Repeated names have agreeing values |

## Checksum reconciliation

[The checksum manifest](phase4_sample_checksums.csv) records the actual archived
byte counts and SHA-256 hashes alongside the existing historical hashes.
The JSON and metrics files match their historical hashes exactly.

The Git CSV has LF line endings. Its historical Windows checksum describes
the CRLF version. Replacing LF with CRLF in memory reproduces that historical
hash exactly. The archived CSV retains its original Git bytes; no data values
were modified to obtain a match. This explained byte difference is not a
trade-data discrepancy. The historical Windows paths are compared by filename;
they are not paths on this computer.

## Historical request measurements

The saved metrics record **14,440 response bytes (14.1 KiB, labeled KB in the
original metrics)** and **1.372 seconds**. These are historical observations,
not measurements repeated during this verification. The saved pretty-printed
JSON is 21,142 bytes; it need not equal the original HTTP
response size. The row counts and record contents were checked independently.

## Scope and completion

Phase **4.1 is complete**. This original all-country sample is archival
evidence, predates the containerized-vessel weight field, and includes countries
outside frozen scope v1. Use the separate frozen-scope 259-record MVP fixture
for the first MySQL pilot load. This verification does not complete broader
pilot coverage, MySQL loading, or rerun checks.

## Reproduce offline

From the project root with the agreed Python environment active:

```bash
python -m pipeline.verify_original_sample
```

The command verifies the fixed committed baseline and historical hashes,
creates the ignored archive when absent, and regenerates this report and its
checksum manifest. It stops on conflicting archive bytes or unexplained
checksum/record differences. It does not change the historical reference
`reports/sample_checksums.csv` or the original recorded metrics.
