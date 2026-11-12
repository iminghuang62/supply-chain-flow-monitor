# Processed data

Keep cleaned datasets here. Generated datasets are ignored by default. The
allowlisted `sample_clean_records.csv` contains the existing sample's 65 cleaned
detail records. The source columns are preserved, including repeated column
names returned by the Census API; normalize these before loading a SQL table.

The original sample run reported zero duplicate business keys for
`PORT, CTY_CODE, I_COMMODITY, YEAR, MONTH`. See
`reports/sample_metrics.json` for its recorded measurements.

The original fixture lacks `CNT_WGT_MO`. Keep that absence distinct from a
reported zero; do not fabricate or backfill its values. Future numeric names,
units, and separate weight columns follow [the data dictionary](../../DATA_DICTIONARY.md).

Current monthly CSVs are written under `mvp_v1/YYYY-MM/`. The extractor validates
all scope keys before saving, normalizes names, uses exact integer measures,
and records the frozen scope hash and quality flags. Blank weights mean missing;
zero is retained only when reported. No-data batches have header-only CSVs.
The old 65-country sample includes countries outside v1 and must not be used
as the monthly modeling dataset.

Full batches use `PORT_all_hs2.csv`; optional single-HS2 pilots use
`PORT_hs2_CODE.csv`. These files can overlap in keys, so future loaders must
use the files belonging to their chosen run rather than concatenate every CSV.
