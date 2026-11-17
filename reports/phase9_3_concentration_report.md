# Phase 9.3: origin-country concentration

**Complete: concentration calculated from country-level trade facts in a read-only snapshot.**

## Population and denominator

Each result describes one port-HS2-month using general import value in USD from `trade_flows`. The denominator includes observed values for the frozen 15-country population only. It does not measure concentration among all origin countries or all US imports. Unobserved country combinations are not inserted as reported-zero observations. Country detail cannot be recovered from the monthly mart alone.

## Formulas and interpretation

For country values `v[c]` and a positive group total `T = sum(v[c])`:

- Country share: `v[c] / T`; the detailed CSV reports this as a percentage.
- Top-country share: largest country value divided by T.
- Top-three share: sum of the largest three positive country values divided by T (or all positive countries if fewer than three).
- HHI: `sum(v[c]^2) / T^2`, equal to the sum of squared fractional country shares. Higher values mean greater concentration; 1 means one country supplies all observed value.
- Effective country count: `T^2 / sum(v[c]^2)` (inverse HHI). Equal shares across five countries give HHI 0.2 and effective count 5.

The CSV includes HHI on both 0-1 and 0-10,000 scales. No regulatory or risk classification thresholds are applied. An observed zero contributes zero share when T is positive and remains part of the observed-country count. An all-zero group has undefined shares and concentration, recorded as empty CSV fields with `zero_total` status, rather than an HHI of zero. Reported-zero and positive-country counts are separate. Ties for largest country are counted; country code ascending selects the displayed leader deterministically. Metrics use exact integer USD inputs and Decimal arithmetic rounded to 12 places.

## Results and reconciliation

| Check or metric | Result |
| --- | ---: |
| Country fact rows | 325287 |
| Observed port-HS2-month groups | 25200 |
| Port-HS2 series | 300 |
| Groups with defined concentration | 25194 |
| All-zero groups with undefined concentration | 6 |
| Groups differing from mart totals or observation counts | 0 |
| Groups with one positive-value country | 121 |
| Median HHI (0-1) | 0.346035501260 |
| Median top-country share (%) | 50.672954103613 |
| Median top-three share (%) | 85.4030325151915 |

Every fact was checked against frozen port, HS2, month and country membership. Each group's summed USD value and observed-country count were reconciled with its mart row in the same consistent snapshot; missing, extra or mismatched groups stop the command. Medians give each defined monthly group equal weight and exclude all-zero groups. They are not concentration estimates for the combined dollar-weighted population.

### Most concentrated groups

Sorted by HHI descending, then USD total descending to show larger groups first among ties. These are descriptive concentration rankings, not anomaly scores.

| Port | HS2 | Month | Top country | Top share (%) | HHI (0-1) | Group total (USD) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 3802 | 27 | 2022-09 | 1220 | 100.00 | 1.0000 | 664,841,203 |
| 3802 | 27 | 2023-11 | 1220 | 100.00 | 1.0000 | 572,687,934 |
| 3802 | 27 | 2024-07 | 1220 | 100.00 | 1.0000 | 505,267,722 |
| 2304 | 71 | 2025-09 | 2010 | 100.00 | 1.0000 | 483,487,972 |
| 3802 | 27 | 2019-05 | 1220 | 100.00 | 1.0000 | 393,806,902 |
| 3802 | 27 | 2019-09 | 1220 | 100.00 | 1.0000 | 301,114,712 |
| 3802 | 27 | 2019-12 | 1220 | 100.00 | 1.0000 | 299,391,404 |
| 2304 | 71 | 2025-06 | 2010 | 100.00 | 1.0000 | 284,594,995 |
| 2304 | 71 | 2025-04 | 2010 | 100.00 | 1.0000 | 279,484,186 |
| 2304 | 71 | 2025-11 | 2010 | 100.00 | 1.0000 | 271,568,553 |

## Outputs and reproducibility

- [Monthly concentration table](generated/phase9/step_3/country_concentration.csv).
- [Individual country values and shares](generated/phase9/step_3/country_shares.csv), linked to `flow_id` and `summary_id`.
- [Per-series summaries](generated/phase9/step_3/series_concentration_summary.csv).
- [Fact input snapshot](generated/phase9/step_3/country_fact_snapshot.csv), [mart reconciliation snapshot](generated/phase9/step_3/mart_snapshot.csv) and [run metadata with input hashes](phase9_3_concentration_results.json).

From the project directory in PowerShell:

```powershell
py -m analytics.country_concentration
py -m unittest discover -s tests -p test_country_concentration.py -v
```

Scope hash: `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`. Keep the detailed `reports/generated/phase9/step_3/` files with this report when sharing results. No MySQL rows were modified. Series eligibility (9.4), baseline specification and held-out evaluation remain subsequent tasks.
