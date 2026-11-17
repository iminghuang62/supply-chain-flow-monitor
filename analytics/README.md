# Analytics

Put reusable metric calculations and analytical transformations here. Keep
source data under `data/` and generated reports under `reports/generated/`.

Use [the Census data dictionary](../DATA_DICTIONARY.md) to label every metric.
General import-value models use USD; weight models identify the transport
mode and kg unit. Keep vessel, air, and containerized-vessel measures separate.
Do not add overlapping containerized-vessel and vessel weights, sum monthly
YTD values, or interpret missing weight as zero. Display conversions and any
derived ratios must retain explicit unit and coverage labels.

## Frozen population before forecasting or anomaly scoring

New modeling modules must use the same verified scope as extraction:

```python
from pipeline.scope import load_frozen_scope

scope = load_frozen_scope()
run_metadata = {
    "scope_version": scope.scope_version,
    "scope_sha256": scope.sha256,
}
```

Use `scope.months`, `scope.ports`, `scope.hs2_codes`, and `scope.country_codes`.
They are immutable tuples, with the same membership for all 84 MVP months.
Filter country-level input before building the port-HS2-month modeling panel.
Do not rerank or replace members in monthly loops, holdout periods, or anomaly
leaderboards. Define any missing-data treatment separately from membership.

Persist the scope version and hash in dataset/model run metadata. After loading
an existing model's metadata, verify its expected fingerprint before forecasting
or scoring:

```python
scope = load_frozen_scope(expected_sha256=run_metadata["scope_sha256"])
```

Keep input preprocessing and any train/evaluation split separate from the
2019–2023 scope-selection period. The frozen MVP window is January 2019 through
December 2025; freezing membership alone does not define a train/test split or
complete the monthly data. Forecasting and anomaly implementations are described below.

For an agreed scope change, create a new version, explicitly load its snapshot,
and rebuild/revalidate affected datasets and models. Preserve prior versions.

## Phase 9.1 exploration

From the project directory in PowerShell:

```powershell
py -m analytics.explore_monthly_mart
```

Plotting dependencies are listed in `requirements-analytics.txt`. The command
reads the monthly mart in a consistent read-only snapshot and writes a
[report](../reports/phase9_1_eda_report.md), run metadata, detailed CSV notes,
coverage and seasonal figures, and a PDF of all 300 frozen port-HS2 series.
Detailed artifacts are under `reports/generated/phase9/step_1/`; keep that directory
with the report when sharing results. Missing months remain distinct from
reported zeros. Level-shift flags are exploratory candidates, not confirmed
breaks or scored anomalies. No forecasts or anomaly rows are written.

Run the missing-data and descriptive-method checks with:

```powershell
py -m unittest discover -s tests -p test_monthly_eda.py -v
```

## Phase 9.2 growth rates

```powershell
py -m analytics.monthly_growth
py -m unittest discover -s tests -p test_monthly_growth.py -v
```

The command reads the mart without database writes and records exact-calendar
MoM and YoY USD changes and growth percentages in
`reports/generated/phase9/step_2/monthly_growth.csv`. The
[growth report](../reports/phase9_2_growth_report.md) explains the formula and
availability statuses. Missing observations are never replaced with zero;
percentages with a zero base are undefined, including zero-to-zero comparisons.

## Phase 9.3 origin-country concentration

```powershell
py -m analytics.country_concentration
py -m unittest discover -s tests -p test_country_concentration.py -v
```

This reads country-level `trade_flows` and reconciles country sums and counts
with the mart in one read-only snapshot. The
[concentration report](../reports/phase9_3_concentration_report.md) documents
country shares, top-country and top-three shares, HHI and effective country
count. Detailed tables and input snapshots are under
`reports/generated/phase9/step_3/`. Denominators cover only the frozen country
population. All-zero groups have undefined concentration; absent countries
are not manufactured as zero observations.

## Phase 9.4 series eligibility

```powershell
py -m analytics.series_eligibility
py -m unittest discover -s tests -p test_series_eligibility.py -v
```

The [versioned evaluation policy](../config/phase9_evaluation_policy_v1.json)
uses 2019-2024 training history and 2025 holdout observations. A seasonal
candidate needs 24 consecutive observed months ending at the cutoff. Short or
gapped histories use a latest-observed fallback only if that observation is in
the final three training months; otherwise the method abstains. At least six
observed holdout months are required for per-series evaluation. Zeros remain
observations. Method choice uses training availability only. The
[eligibility report](../reports/phase9_4_eligibility_report.md) and
`reports/generated/phase9/step_4/series_eligibility.csv` record the decisions.

## Phase 9.5 baseline specification

```powershell
py -m analytics.forecast_baseline
py -m unittest discover -s tests -p test_forecast_baseline.py -v
```

The [model specification](../reports/phase9_5_model_specification.md) and
[JSON settings](../config/phase9_baseline_model_v1.json) define seasonal-naive
predictions with a 12-month season, recent last-observed fallback and empirical
training-error bands. The pure prediction function rejects held-out inputs.
At least 12 training calibration pairs are needed for bounds; otherwise the
point remains available with paired NULL bounds. Specification validation and
synthetic tests read no database and write no forecast rows. Chronological
forecast generation, evaluation and persistence belong to subsequent steps.

## Complete Phase 9 workflow

Phase 9.6-9.13 implementations now provide chronological forecast/input audits,
paired evaluation, insert-only forecast persistence, training-scaled signed
scores, versioned anomaly storage, revision auditability, contextual top-flag
review and a verified evidence package. See the
[complete command guide](PHASE9_COMMANDS.md) and
[final Phase 9 report](../reports/phase9_final_report.md).

```powershell
py tests/run_phase9_checks.py
py -m analytics.run_phase9
```

The full workflow executes every step in numerical order; steps 9.8 and 9.10
persist results in MySQL. Identical repeats preserve rows and timestamps;
conflicting historical scores are never overwritten. All source facts and mart
values remain unchanged. Use the separate disposable-server command in the
guide to run database persistence and revision-protection tests.
