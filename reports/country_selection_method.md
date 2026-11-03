# Origin-country selection method

Choose exactly **15 individual Census origin countries/areas** that maximize
retained general import value during **January 2019–December 2023**, within
the frozen **15 selected ports and 20 selected HS2 groups**. The full MVP
continues to cover January 2019 through December 2025.

The selection is complete. The [results and coverage calculation](country_selection_summary.md)
show that the chosen 15 retain **80.40%** of value in the frozen scope
($5,520,002,240,731 out of $6,865,285,646,084). All 1,500 annual totals
reconcile to the country detail and saved monthly baseline.

## Why this step comes before full extraction

The country list completes the MVP's fixed scope. It keeps acquisition,
storage, and modeling manageable while retaining as much value as possible
for a 15-country limit. Both teammates must use the same list for every month,
port, and commodity, rather than choosing different countries for each series.
The 2024–2025 outcomes do not influence this selection decision.

For each country, sum its import value over the same port, HS2, and date scope.
Countries contribute separate, non-overlapping amounts. With a fixed
denominator and no additional diversity constraints, the 15 largest totals
maximize overall coverage. Replacing any selected country with a smaller
unselected country cannot increase that coverage. Equal-value ties are broken
by ascending Census country code.

## Metric and efficient source acquisition

The requested score is aggregate general import value during the 60 selection
months. The source is the Census `imports/porths` endpoint. The script reads
`config/selected_ports.json` and `config/selected_hs2.json`, then requests:

```text
get=CTY_CODE,CTY_NAME,GEN_VAL_YR
YEAR=<selection year>
MONTH=12
PORT=<selected port>
I_COMMODITY=<each selected HS2 code as a repeated predicate>
COMM_LVL=HS2
SUMMARY_LVL=DET
```

The country dimension is unfiltered so that both individual countries and
the all-country total are returned. API keys are read locally from `.env`
and are excluded from the displayed example, cached data, and reports.

December `GEN_VAL_YR` is a full-year value. Summing one December value for each
of 2019, 2020, 2021, 2022, and 2023 gives the selection-period total. **Never
sum year-to-date values across all 12 months.** Each port–HS2–year value is
validated against the sum of its 12 saved monthly `GEN_VAL_MO` values.

This uses 75 port-year batches instead of fetching every month's country
detail just for selection. The 1,500 annual port–HS2 totals must each agree
three ways: December all-country YTD, summed individual-country YTD, and the
saved monthly-value baseline. That baseline contains 18,000 selected
port–HS2–month observations. This is not a claim that monthly country records
have been downloaded or validated; those are part of full extraction later.

Sources: [Census measure definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html)
and [International Trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).

## Country eligibility

Use individual codes in the official
[Census Schedule C reference](https://www.census.gov/foreign-trade/schedules/c/countrycode.html).
The script retains a local snapshot of the
[machine-readable reference](https://www.census.gov/foreign-trade/schedules/c/country.txt)
and records its SHA-256 hash. The snapshot is a code reference, not a new list
of countries invented for the project. Its original source header is retained.

- Census country/area codes are the reporting units. Separate trade areas
  retain separate codes; do not merge them before ranking.
- All-country rows (`CTY_CODE='-'`) are used for reconciliation and excluded
  from country ranks. Country groupings (`SUMMARY_LVL=CGP`) are rejected.
- Preserve four-digit Census codes as strings. The reference's ISO column is
  retained for convenience; use Census codes as the project identifiers.
- Any observed code missing from the reference stops selection for eligibility
  review. Do not silently discard its value or treat it as a zero.
- All observed individual Schedule C units remain eligible; the rule imposes
  no continent quotas or nationality exclusions.

## Coverage denominator and interpretation

The frozen port/HS2 scope contains **$6,865,285,646,084** of all-country import
value during 2019–2023. The calculation is:

```text
Country coverage (%) =
    selected 15 countries' import value within the frozen port/HS2 scope
    / 6,865,285,646,084
    * 100
```

This is coverage within the selected ports and products. The earlier port
coverage used all ports as its denominator; HS2 coverage used all products at
the selected ports. Keep those three percentages clearly labeled.

The objective is overall value-weighted coverage. It does not guarantee
equally high coverage at every port or for every product. Inspect
`reports/country_coverage_by_port_hs2.csv` for all 300 port–HS2 cells before
interpreting individual series. Monthly completeness and country shares by
month still need checking during full extraction and profiling.

## Run and reproduce

From the project root, with `.venv` active and your Census key configured:

```bash
python -m pipeline.rank_countries
```

The command reads `config/country_selection.json`, verifies the port and HS2
scope and source hashes, and caches raw December responses under
`data/raw/country_ranking_2019_2023/PORT/YYYY.json`. Successful cached batches
are reused, allowing resumption after interruptions. Once all batches and the
Schedule C reference are cached, the selection can be reproduced offline
without a key.

Use `--refresh` only when deliberately collecting source revisions. A changed
HS2 monthly baseline requires revalidation of HS2 scope first. The command
refuses to replace an existing country selection with a different country,
port, or HS2 list until the previous selection is reviewed and archived.

## Validation and deliverables

Validation covers response columns, selected ports and HS2 codes, December of
the expected year, aggregation levels, nonnegative integer values, duplicate
business keys, country-code eligibility, and exact annual reconciliation.
The final list must contain exactly 15 distinct countries with positive value.
Missing observations are not automatically zero-filled.

| File | Purpose |
| --- | --- |
| `config/countries.csv` | Exactly 15 countries with names, codes, ranks, annual values, and coverage shares |
| `config/selected_countries.json` | Fixed countries and the complete port/HS2/date scope |
| `reports/country_ranking_2019_2023.csv` | Every eligible observed country ranked |
| `reports/country_selection_evidence.json` | Reconciliation, source hashes, denominator, and cutoff evidence |
| `reports/country_selection_summary.md` | Results and the documented coverage calculation |
| `reports/country_coverage_by_port_hs2.csv` | Overall-period coverage for each port–HS2 cell |
| `data/processed/country_port_hs2_annual_totals_2019_2023.csv` | Validated annual country detail, with no world-total rows |

Share selected configuration and evidence with your teammate; keep `.env`
private. Retain raw responses locally for reproducibility. Keep all three
selected lists fixed across the full 84-month MVP before modeling.

Run offline checks, which use synthetic fixtures only in temporary directories:

```bash
python -m unittest discover -s tests -p 'test_rank_*.py'
```
