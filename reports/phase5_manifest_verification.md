# Phase 5.1 request manifest verification

Result: **PASS**. Verified November 9, 2026 (America/Los_Angeles).
Phase 5.1 is complete; Phase 5.2-5.7 remain pending. No full extraction was started.

## Scope and manifest

The [request manifest](phase5_request_manifest.json) uses frozen scope `v1`,
SHA-256 `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`.
The snapshot checksum and current selection files passed the existing freeze check.
The planning command reuses production's batch, public-parameter and filename
helpers without changing extraction behavior or the frozen configuration.

| Check | Verified result |
| --- | --- |
| Date range | January 2019 through December 2025, inclusive; 84 months |
| Ports per month | All 15 frozen ports |
| Unique month-port batches | 1,260 |
| Filters per batch | All 20 frozen HS2 groups and 15 countries; DET/HS2 detail |
| Measures | GEN_VAL_MO, VES_WGT_MO, AIR_WGT_MO, CNT_WGT_MO |
| Possible keys | At most 300 per batch; 378,000 across the scope, not an expected row count |
| Unique output paths | 3,780: one raw JSON, metadata JSON and processed CSV per batch |
| First batch | 2019-01_2704_all_hs2 |
| Last batch | 2025-12_1303_all_hs2 |
| Ordering | Chronological month, then frozen port order |
| Repeat generation | Identical bytes; no timestamps or machine-specific absolute paths |
| Existing-manifest check | Read-only; rejects missing or edited bytes |
| Access | No environment-file read, API request or database connection |

Merge top-level `shared_request_parameters` with a batch's `request_parameters`
to reconstruct its full public request. The API key is intentionally absent.
File paths use `data/raw/mvp_v1/YYYY-MM/PORT_all_hs2.json`, matching `.meta.json`,
and `data/processed/mvp_v1/YYYY-MM/PORT_all_hs2.csv`.

The manifest is **543,269 bytes** with SHA-256
`5d654b531f85f91f8ca23a6cc9f1ddd1417c3eda784c82f263aaae3526c4ca33`.
It is a request checklist, not download evidence, and does not claim observed
rows, successful responses or full extraction completion.

## Reproduction and verification

From the project root in the project environment:

```bash
python -m pipeline.freeze_scope --check
python -m pipeline.extract_mvp
python -m pipeline.plan_extraction
python -m pipeline.plan_extraction --check
python -m unittest discover -s tests -p 'test_*.py' -q
```

The extractor command above is preview-only; no `--execute` is used.
The suite reported **75 tests, with 6 database integration classes skipped**.
Four new offline tests cover full request coverage and filenames, deterministic
generation without credential/network access, missing/edited-manifest rejection,
and source-selection drift stopping before a manifest is written.
Two real manifest generations also produced identical bytes.

Existing data, frozen configuration and Phase 4 evidence remain unchanged.
The refined project document marks 5.1 Done; the six remaining Phase 5 tasks
are Pending. Request measurements, execution, resume evidence and full-dataset
reconciliation will be completed in their later steps.
