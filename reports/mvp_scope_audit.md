# Monthly MVP extraction scope audit

Verified on 2026-10-26 UTC. The monthly extractor is implemented; only one live
month–port batch has been downloaded. The complete historical run is pending.

## Fixed population and requests

`pipeline/extract_mvp.py` loads the verified `config/frozen_scope_v1.json` and
its checksum. The unchanged scope SHA-256 is:

```text
5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7
```

| Bound | Enforced scope |
| --- | --- |
| Period | January 2019–December 2025, 84 months |
| Ports | The 15 frozen port codes |
| Commodities | The 20 frozen HS2 codes |
| Origins | Exactly the 15 frozen country codes |
| Aggregation | `COMM_LVL=HS2`, `SUMMARY_LVL=DET` |
| Measures | `GEN_VAL_MO`, `VES_WGT_MO`, `AIR_WGT_MO`, `CNT_WGT_MO` |

Each batch explicitly names one port, one year/month, all selected HS2 codes,
and all 15 country codes. The full plan has 1,260 batches before retries and
at most 300 possible records per response. It covers 378,000 possible keys;
missing observations are not assumed to be observed zeros.

The default command is an offline preview. `--execute` opts into downloads;
`--limit`, `--month`, `--port`, and `--hs2` can only reduce the chosen scope.
Country membership cannot be overridden through the CLI.

## Validation and persistence

Before saving any raw or processed batch, all rows must match the request and
frozen membership. World totals, unselected countries, unexpected months,
ports, HS2 groups, or summary levels stop the batch. Duplicate business keys,
conflicting repeated headers, missing required columns, and malformed numeric
measures are rejected. Missing weights remain missing with quality flags;
reported zeros remain zero. Container weight greater than vessel weight is
flagged for review without clipping source data.

Validated responses are stored separately in ignored `data/raw/mvp_v1/`, with
scope/request/payload-hash metadata. Cleaned CSVs go to `data/processed/mvp_v1/`.
Cache reuse verifies those bindings and revalidates the response. Explicit
no-data responses produce no invented rows. Reports distinguish successful
subset runs, failures, and completion of the full set of batches.

Keys are read privately from the local environment/ignored `.env`; they are
excluded from public request metadata, plans, data files, and execution reports.
Authenticated URLs and response error bodies are not printed.

## Evidence

- All **51 offline tests passed**, including 14 extraction tests covering all
  planned filters, invalid selectors, rejection before saving, response shape,
  precision and missingness, cache integrity, no-data handling, safe retries,
  secret exclusion, and truthful partial-run status.
- `python -m pipeline.freeze_scope --check` confirmed unchanged v1 membership,
  dates, and checksum.
- One live production request for **2019-01, port 2704**, all 20 HS2 groups and
  all 15 countries returned **259 records**: 20 distinct HS2 groups, 15 distinct
  countries, **zero out-of-scope records**, and zero quality-flagged rows.
- All four required monthly measures were present. Raw and processed row counts
  matched, and the raw payload hash matched its metadata. The local Census key
  was verified absent from the generated pilot outputs and run reports.
- The same pilot reran successfully from cache without another API request.
- `.env`, pilot raw/metadata/CSV files, and generated run reports are ignored.

Pilot artifacts:

```text
data/raw/mvp_v1/2019-01/2704_all_hs2.json
data/raw/mvp_v1/2019-01/2704_all_hs2.meta.json
data/processed/mvp_v1/2019-01/2704_all_hs2.csv
reports/generated/mvp_extraction/run_20261026T060959213413Z.json
```

## Selection tools and archived samples

The ranking modules deliberately query broader, bounded 2019–2023 populations
to select candidates and calculate coverage. They are separate from the monthly
MVP extractor and do not claim to be restricted to the final country/HS2 lists.

The original archived January 2025 sample contains 65 individual countries,
50 outside v1, and lacks containerized-vessel weight. Those files remain
unchanged as source evidence and are not valid frozen-scope modeling inputs.
The active `census_sample_test.py` now wraps the guarded monthly extractor,
restricted to January 2025, port 2704, HS2 84, and the 15 frozen countries.

No full historical extraction, MySQL fact loading, forecasting, or anomaly
modeling was performed during this fix.
