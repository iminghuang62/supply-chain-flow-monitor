# HS2 selection method

HS means **Harmonized System**, a commodity classification system. **HS2** uses
the first two digits and identifies a broad product category, also called a
chapter. For example, 84 covers machinery and mechanical appliances, and 85
covers electrical machinery and equipment. Longer HS4 and HS6 codes identify
more detailed products within these categories.

The selection rule is to choose **20 HS2 groups** by descending aggregate
`GEN_VAL_MO` from **January 2019 through December 2023**, within the **15
previously selected ports** and across **all origin countries**. Twenty is
the predeclared limit within the requested range of 15–20 groups.

The selection is complete. See the [results and selected-group table](hs2_selection_summary.md):
20 of 97 candidate groups cover 83.23% of import value at the selected ports,
and all 900 port-month totals reconcile to the saved all-commodity data.

## Why do this before full extraction and country selection

The group list defines which products the MVP will track. Selecting it now
limits acquisition, database size, and modeling workload, gives both teammates
the same scope, and defines the port/commodity scope within which the 15 origin
countries will be chosen next. Keep the port, HS2, and country lists constant
across all months before modeling.

Only 2019–2023 contributes to the scores. This keeps 2024–2025 outcomes out of
the scope-selection decision if those later years are used for evaluation. The
full MVP still covers January 2019 through December 2025.

## Source and query grain

Endpoint: `https://api.census.gov/data/timeseries/intltrade/imports/porths`.

Request fields: `I_COMMODITY,I_COMMODITY_LDESC,GEN_VAL_MO`. Filters:

- One selected `PORT` per request.
- `COMM_LVL=HS2`: two-digit groups only.
- `CTY_CODE=-`: the all-country total.
- `SUMMARY_LVL=DET`: exclude country-group records.
- A `YEAR` and repeated `MONTH` filters covering the requested months in one year.

The script batches the 900 selected port-month combinations into 75 port-year
requests. Each response contains separate monthly observations, not an annual
value. Raw responses are cached in
`data/raw/hs2_ranking_2019_2023/PORT/YYYY.json`. Completed valid batches are reused
on reruns so an interruption does not discard progress.

Year/month filtering follows Census's performance guidance for larger calls.
Earlier validated cache batches using the equivalent `time` range are also
supported. Both formats are normalized to the same `YYYY-MM` observation key;
raw responses are retained unchanged, and the manifest records their date format.

Country totals are intentional for this selection. Do not add individual
countries to those totals. Full `trade_flows` extraction later uses individual
origin-country records and excludes country totals. Do not mix HS2 with HS4,
HS6, or an all-commodity total row when calculating HS2 scores.

All valid two-digit groups returned by Census remain eligible, including
special chapters such as 98 and 99. Do not assume every valid group is between
01 and 97. Preserve codes as strings, including leading zeros.

The selected list includes HS2 98, whose source description is "Special
classification provisions, NESOI." It remains eligible under the predeclared
all-valid-HS2 rule. Preserve that special-category label when interpreting it.

Sources: [Census variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html)
and [International Trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).

## Score and coverage

For each HS2 code, sum integer monthly `GEN_VAL_MO` values across all selected
ports and all 60 selection months. Sort descending by that score and break
equal-value ties by ascending HS2 code. Descriptions use the latest supplied
label in the source observations.

`GEN_VAL_MO` measures import value in dollars. Do not sum monthly `GEN_VAL_YR`
values because they are year-to-date values. Weight and container counts are
different measures and do not enter this selection.

```text
HS2 coverage =
    selected groups' import value at the chosen ports during 2019–2023
    / all-commodity import value at those same ports during 2019–2023
    * 100
```

The denominator comes from the previously validated port-ranking data. This
coverage differs from the 59.06% port coverage, whose denominator was nationwide
import value. The report also gives top-15 coverage as context for the fixed
20-group choice; it does not change the predeclared limit after seeing results.

## Run and validate

With the project `.venv` active and your own Census key in the root `.env`:

```bash
python -m pipeline.rank_hs2
```

The input settings are `config/hs2_selection.json` and the saved
`config/selected_ports.json`. The command verifies:

- The port list, selection window, and metric match the saved scope.
- Existing all-commodity raw files match their saved SHA-256 hashes.
- Returned ports, dates, country total, summary level, and HS2 level are correct.
- Business keys `(port, HS2, month)` are unique within and across batches.
- Import values are nonnegative integer dollars; invalid or missing values fail.
- Every requested port-month has observations.
- Each port-month's summed HS2 values exactly equal its saved all-commodity value.
- Selected groups have positive value, a supplied description, and observations
  in all 60 months somewhere within the selected port scope.

An individual group need not appear at every port in every month. Missing
port–HS2–month combinations are counted and left absent, not automatically
zero-filled. Exact port-month reconciliation checks that the returned groups
account for all import value, but individual series still need completeness
review before modeling.

Use `--refresh` only when deliberately collecting revised data. If those data
do not reconcile with the saved port baseline, investigate revisions and
revalidate the port baseline before proceeding. The script refuses to replace
an existing selection with a different group list or port list without review
and archival of the previous selection.

## Output files

| File | Purpose |
| --- | --- |
| `config/commodities.csv` | Selected groups with descriptions, ranks, annual values, cumulative value, observation counts, and coverage |
| `config/selected_hs2.json` | Fixed HS2 list, port scope, selection rule, and denominator |
| `reports/hs2_ranking_2019_2023.csv` | Every eligible HS2 group ranked by value |
| `reports/hs2_selection_evidence.json` | Reconciliation, source hashes, row counts, missing-combination counts, and coverage |
| `reports/hs2_selection_summary.md` | Readable results and selected-group table |
| `data/processed/hs2_port_monthly_totals_2019_2023.csv` | Validated source observations |

Share the selected configuration and evidence with your teammate; keep each
person's API key private. API keys and authenticated request URLs are excluded
from saved data and reports. Large raw and processed files remain ignored by
the project's `.gitignore`, which does not exclude files from manual sharing.

Offline verification uses synthetic fixtures in temporary directories:

```bash
python -m unittest discover -s tests -p 'test_rank_*.py'
```

Fixtures are never used as project ranking evidence. The tests include source
scope errors, duplicate rejection, reconciliation, exact integer sums, tie
handling, missing descriptions, 75-batch output generation, cache-only reruns,
and protection against a changed baseline.
