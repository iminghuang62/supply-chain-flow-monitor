# Phase 9.2: month-over-month and year-over-year changes

**Complete: read-only calculations from observed monthly mart values.**

Analyzed 300 frozen port-HS2 series across 84 months; 25,200 observed summaries, 0 missing current groups and 6 reported zeros.

## Formulas and calendar alignment

- MoM: `100 * (value[t] - value[t-1 calendar month]) / value[t-1 calendar month]`.
- YoY: `100 * (value[t] - value[t-12 calendar months]) / value[t-12 calendar months]`.
- Absolute change: `current USD - base USD`, when both observations exist.

Comparisons stay within the same port and HS2 commodity and use exact calendar dates, not the previous available row. March does not compare with January if February is missing. No forward filling, interpolation or replacement of missing values with zero is performed. USD values and deltas are exact integers. Percentages use Decimal arithmetic, rounded to 12 decimal places (half-even); 10 means 10 percent, not a fraction of 0.1.

## Availability and zero handling

| Status | Meaning |
| --- | --- |
| `ok` | Current and exact base observations exist, and base is positive; percentage is defined. |
| `current_missing` | No current observation; amount, delta and percentage are missing. |
| `prior_outside_scope` | Required base month precedes the frozen window; no comparison is available. |
| `prior_missing` | Base month is inside scope but has no observation. |
| `zero_denominator` | Base is observed zero; percentage is undefined, including zero to zero. USD delta is still recorded. |

A positive base followed by observed zero is a valid -100% change. An observed zero followed by a positive value has a known USD increase but no defined percentage. CSV empty fields represent missing or undefined values; the status column explains why. Missing current observations take status precedence over missing/outside base months. Calendar-grid placeholders exist only in the output CSV and are never inserted into MySQL.

## Results

| Comparison status | MoM | YoY |
| --- | ---: | ---: |
| ok | 24,894 | 21,594 |
| prior_outside_scope | 300 | 3,600 |
| current_missing | 0 | 0 |
| prior_missing | 0 | 0 |
| zero_denominator | 6 | 6 |

The first month of each series has no in-scope MoM base; the first 12 months have no in-scope YoY base. These boundary comparisons are unavailable by design, not gaps in the mart. Very large growth percentages can arise from small positive bases and are not, by themselves, anomalies.

## Recorded outputs

- [Detailed growth rows](generated/phase9/step_2/monthly_growth.csv): current/base dates, summary IDs, USD values and deltas, MoM/YoY percentages and statuses.
- [Per-series summaries](generated/phase9/step_2/series_growth_summary.csv): coverage, defined-rate counts, median growth and unavailable-comparison counts. These medians describe each series, not aggregate trade growth.
- [Input snapshot](generated/phase9/step_2/mart_snapshot.csv) and [run metadata](phase9_2_growth_results.json).

Scope hash: `5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`. Input CSV SHA-256: `caa29d6346d1f5946cf1b9ef803528bd43d438c06fce8fd6807965f519621f4c`.

Input snapshot matches the recorded Phase 9.1 input: **True**.

## Reproduce

From the project directory in PowerShell:

```powershell
py -m analytics.monthly_growth
py -m unittest discover -s tests -p test_monthly_growth.py -v
```

No database rows were modified. Country concentration (9.3), model eligibility, forecasting and anomaly scoring remain subsequent steps. Keep `reports/generated/phase9/step_2/` with the report when sharing the detailed results.
