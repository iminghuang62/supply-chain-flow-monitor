# Phase 4.3 pilot extraction verification

Phase **4.3 is complete**. Verified 2026-11-07 (America/Los_Angeles).
All nine agreed month-port batches were extracted or reused and validated.
The pilot contains **2,234 unique records**: 1 batch reused from cache and
8 batches downloaded. No MySQL connection or load was performed.

## Scope and provenance

Scope `v1`, SHA-256 `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`.
Every request used all 20 frozen HS2 groups, all 15 frozen countries,
`SUMMARY_LVL=DET`, and `COMM_LVL=HS2` for its exact month and port.
The extractor was unchanged from Git commit `39fe7c7b1591500be33ae866056c5ac6dd011647`.
The original cached January 2019 Los Angeles files, archived January 2025
sample, frozen configuration and unrelated working files were preserved.

[The results manifest](phase4_extraction_results.json) records request parameters,
retrieval timestamps, execution-report paths, row counts, quality flags and
SHA-256 hashes for each batch's raw JSON, metadata JSON and processed CSV.
No credentials or authenticated request URLs are included.

## Batch results

| Month | Port | Input | Raw data rows | Clean rows | Flagged rows |
| --- | --- | --- | ---: | ---: | ---: |
| 2019-01 | 2704 | cache | 259 | 259 | 0 |
| 2019-01 | 1012 | download | 254 | 254 | 0 |
| 2019-01 | 2304 | download | 170 | 170 | 0 |
| 2020-04 | 2704 | download | 275 | 275 | 0 |
| 2020-04 | 1012 | download | 273 | 273 | 0 |
| 2020-04 | 2304 | download | 198 | 198 | 0 |
| 2025-12 | 2704 | download | 289 | 289 | 0 |
| 2025-12 | 1012 | download | 286 | 286 | 0 |
| 2025-12 | 2304 | download | 230 | 230 | 0 |
| **Total** | | | **2,234** | **2,234** | **0** |

All nine responses were successful. Raw counts exclude the JSON header.
Every returned data row passed validation, with **0 excluded rows, 0 rejected
rows, and 0 duplicate business keys** within or across batches. These are
extraction checks, not database load or rejection-audit results. The extractor
stops an invalid batch before saving it instead of silently dropping bad rows.

## Validation and missing values

- Required source columns, row lengths and repeated-column agreement passed.
- Returned months, ports, commodity codes and country codes matched requests
  and the frozen lists. No aggregate/grouping records entered the CSVs.
- All four monthly measures were present. Observed numeric measures were exact
  nonnegative integers fitting the Phase 3 `DECIMAL(20,0)` measure columns.
- Each processed CSV's header and every record matched fresh parsing of its
  saved JSON. Scope, public request, payload hash and recorded counts agreed
  with metadata. Missing weights remain blank in CSV; reported zeros remain 0.
- No absent country-commodity combinations were fabricated. The 2,700-key
  ceiling is not an expected row count or a completeness guarantee.

| Processed measure | Missing | Reported zero | Positive |
| --- | ---: | ---: | ---: |
| `general_import_value_usd` | 0 | 204 | 2030 |
| `vessel_shipping_weight_kg` | 0 | 1470 | 764 |
| `air_shipping_weight_kg` | 0 | 1329 | 905 |
| `containerized_vessel_shipping_weight_kg` | 0 | 1479 | 755 |

Quality flags observed: `{}`. An empty dictionary means no flags
were observed in these nine batches; synthetic/offline tests cover cases that
this pilot does not contain. The 14 existing extractor tests passed before the
run, including missing-weight, zero, malformed-value, duplicate and cache checks.

## Files and reproduction

Raw JSON and public metadata are under `data/raw/mvp_v1/YYYY-MM/`;
processed CSVs are under `data/processed/mvp_v1/YYYY-MM/`. Execution reports are
under `reports/generated/mvp_extraction/`. These generated files are ignored
by Git; the committed report and manifest are evidence, not the dataset itself.
Teammates need the verified cache separately or must retrieve the exact batches
using their own Census key. File hashes identify this reviewed snapshot;
future Census revisions can change a newly retrieved copy.

With the agreed environment active, rerun the scoped commands from the project
root. Matching caches are revalidated and reused; absent caches require the
private `CENSUS_API_KEY` and cause downloads:

```bash
(
  set -e
  for month in 2019-01 2020-04 2025-12; do
    for port in 2704 1012 2304; do
      python -m pipeline.extract_mvp --execute --month "$month" --port "$port"
    done
  done
)
```

The commands do not access MySQL. Each invocation writes its own execution
report and replaces the latest extraction-plan file; use the nine-batch
manifest here to identify the complete pilot. Reusing extraction caches does
not demonstrate database-load idempotency.

## Measurements and next step

The manifest's byte counts describe saved files. Original HTTP response sizes,
per-request latency and retry/attempt counts were not instrumented and remain
unmeasured. Downloaded-batch counts are not a claim about HTTP attempt counts.
Do not substitute pretty-printed JSON size for HTTP response size or invent
measurements for the older cached batch.

The full January 2019-December 2025 extraction is still pending. Phase **4.4**
must implement and test staging, dimensions and trade-fact loading with the
agreed Phase 3 integrity fixes and UTC conventions. Reconciliation, safe
database reloads and the final pilot report remain later Phase 4 work.
