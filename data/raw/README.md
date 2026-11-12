# Raw data

Keep unchanged source responses and larger extracts here. New files are ignored
by default; only this README and `sample_raw_response.json` are allowlisted.

The fixture is a copy of the existing Census sample: January 2025, port `2704`,
HS2 commodity `84`, detail level `DET`. It contains a header plus 66 source rows
and is approximately 21 KB. It was collected by the original all-country
sampler; the active root script now uses frozen-scope predicates. No API key
is included in the fixture. Fifty of its 65 individual countries are outside
v1, so it is historical evidence rather than frozen-scope modeling input.

This original fixture contains `GEN_VAL_MO`, `VES_WGT_MO`, and `AIR_WGT_MO`,
and predates the runner's added `CNT_WGT_MO` request field. The fixture remains
unchanged. See [the data dictionary](../../DATA_DICTIONARY.md) for units and
the distinction between archived fields and current monthly collection.

`pipeline.extract_mvp` saves validated monthly batches under
`mvp_v1/YYYY-MM/PORT_all_hs2.json` (or `PORT_hs2_CODE.json` for a subset), with
matching `.meta.json` files recording the public request, scope hash, payload
hash, timestamp, and no-data status. These extracts remain ignored. The first
verified batch, January 2019 port `2704`, has 259 in-scope rows and all four
required measures. Archived samples and ranking caches are not reused here.

Review size and contents before adding any new sample to the allowlist. Never
force-add an entire extract directory.
