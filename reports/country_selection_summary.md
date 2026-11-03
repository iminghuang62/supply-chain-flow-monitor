# Origin-country selection results

Selected exactly **15 Census origin countries/areas** using aggregate general import value during 2019-01 through 2023-12, within the frozen 15 ports and 20 HS2 groups.

Selected-country value: **$5,520,002,240,731**. All-country value within the same scope: **$6,865,285,646,084**. Coverage: **80.40%**.

```text
Coverage = 5,520,002,240,731 / 6,865,285,646,084 × 100 = 80.404553%
```

Ranked 234 observed individual countries/areas. The top 15 maximize total retained import value because country contributions do not overlap. Equal-value ties use ascending country codes.

| Rank | Country code | Country/area | 2019–2023 import value (USD) | Cumulative coverage |
| --- | --- | --- | ---: | ---: |
| 1 | 5700 | CHINA | $1,570,369,213,446 | 22.87% |
| 2 | 2010 | MEXICO | $738,606,301,931 | 33.63% |
| 3 | 1220 | CANADA | $579,553,264,231 | 42.07% |
| 4 | 4280 | GERMANY | $364,822,500,010 | 47.39% |
| 5 | 5880 | JAPAN | $363,765,639,988 | 52.69% |
| 6 | 5520 | VIETNAM | $309,194,531,713 | 57.19% |
| 7 | 5330 | INDIA | $224,229,996,258 | 60.46% |
| 8 | 4419 | SWITZERLAND | $208,015,820,039 | 63.49% |
| 9 | 4190 | IRELAND | $203,754,685,782 | 66.45% |
| 10 | 5830 | TAIWAN | $203,280,116,789 | 69.42% |
| 11 | 5800 | KOREA, SOUTH | $202,732,643,782 | 72.37% |
| 12 | 4759 | ITALY | $168,494,509,936 | 74.82% |
| 13 | 5490 | THAILAND | $143,457,195,926 | 76.91% |
| 14 | 4120 | UNITED KINGDOM | $126,193,050,869 | 78.75% |
| 15 | 5570 | MALAYSIA | $113,532,770,031 | 80.40% |

## Method and validation

Used 75 port-year batches of December `GEN_VAL_YR`. Each of the 1,500 port–HS2–year totals matches both the country-detail sum and the sum of its 12 saved monthly `GEN_VAL_MO` values (18,000 monthly baseline observations). This is a full-year selection calculation, not a download or validation of monthly country detail.

All-country total rows are used for reconciliation and excluded from country ranks. Only individual Schedule C codes are eligible; Census countries/areas are the reporting units, so separate trade areas retain their own codes. Missing records were not zero-filled.

Overall coverage is value-weighted and can differ across series. Coverage across the 300 port–HS2 cells ranges from 12.36% to 100.00%; inspect `reports/country_coverage_by_port_hs2.csv` before interpreting individual series.

Keep the same 15 codes for every month of the full January 2019–December 2025 MVP. The 2024–2025 data did not influence selection. This completes scope selection; monthly country-level extraction, series-completeness checks, and modeling are subsequent work.

## Files to share

- `config/countries.csv`: the 15 selected countries and ranking evidence.
- `config/selected_countries.json`: the fixed country list and complete scope.
- `reports/country_ranking_2019_2023.csv`: all eligible countries ranked.
- `reports/country_selection_evidence.json`: reconciliations, source hashes, and cutoff evidence.
- `reports/country_coverage_by_port_hs2.csv`: coverage differences across series.

API keys and authenticated request URLs are not stored in results. Sources: [Census variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html), [trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf), and [Schedule C](https://www.census.gov/foreign-trade/schedules/c/countrycode.html).
