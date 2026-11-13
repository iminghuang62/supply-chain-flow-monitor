# Reproduce Phase 9

Run commands in PowerShell from `C:\0000\DSCI551-WS\Project`, with the validated
Phase 8 mart installed and your local `.env` connection configured. The package
contains no credentials. Use the recorded input hashes to check that you are
analyzing the same dataset. No Census API requests are made.

Install the pinned dependencies if needed:

```powershell
py -m pip install -r requirements-analytics.txt
```

Run the calculation tests and the isolated MySQL persistence tests:

```powershell
py tests/run_phase9_checks.py
py tests/run_mart_checks.py --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe" --pattern test_phase9_storage.py
```

The second command starts a separate temporary MySQL server. It does not read
the project's `.env` or touch its database. It tests atomic rollback,
same-version conflict refusal, repeat stability, coexistence of model versions,
and preservation of historical snapshots after a simulated source revision.

Run all 13 steps in order:

```powershell
py -m analytics.run_phase9
```

Or run just the remaining steps after the model specification:

```powershell
py -m analytics.run_phase9 --from-step 6 --to-step 13
```

| Step | Individual command | Output |
| --- | --- | --- |
| 9.1 | `py -m analytics.explore_monthly_mart` | EDA report, figures and per-series notes |
| 9.2 | `py -m analytics.monthly_growth` | Exact-calendar MoM and YoY output |
| 9.3 | `py -m analytics.country_concentration` | Country shares, HHI and concentration tables |
| 9.4 | `py -m analytics.series_eligibility` | History rules, fallback and eligibility table |
| 9.5 | `py -m analytics.forecast_baseline` | Versioned model specification |
| 9.6 | `py -m analytics.chronological_forecasts` | Immutable training/actual/prediction/calibration run |
| 9.7 | `py -m analytics.evaluate_forecasts` | Paired accuracy and band-coverage tables |
| 9.8 | `py -m analytics.store_forecasts` | Main forecast rows and repeat verification |
| 9.9 | `py -m analytics.anomaly_scoring` | Residuals, training scales and signed scores |
| 9.10 | `py -m analytics.store_anomalies` | High/low/normal scores with actual snapshots |
| 9.11 | `py -m analytics.audit_analysis` | Historical-score reproduction and revision note |
| 9.12 | `py -m analytics.review_anomalies` | Ranked flags, reviewed sample, context and limitations |
| 9.13 | `py -m analytics.package_phase9` | Checked evidence archive and final report |

Steps 9.8 and 9.10 insert versioned rows into the project database. Repeated
identical runs preserve existing IDs, values and timestamps. A stale mart
snapshot or conflicting historical row stops persistence rather than
overwriting results. The scoring table includes normal observations as well
as high/low flags; filter `is_anomaly=1` to get the flagged cases.

No trade fact or mart value is changed by these commands. New source revisions
require refreshed/revalidated inputs and a retained new analysis run. If only
held-out actuals change, training-based forecasts retain their version and
conflicting old scores remain protected. Use an explicitly new model
specification version for a new scoring pass; do not overwrite the old score.

For computation without database writes, run 9.1-9.7, then 9.9 individually.
Steps 9.7 and 9.9 can reproduce calculations directly from the archived 9.6
run. Steps 9.8, 9.10 and 9.11 additionally require the matching restored MySQL
database. Country context in 9.12 also reads the restored facts.

Keep the `reports/generated/phase9/runs/<run_id>/` directory with its manifest.
It retains the actual snapshot, full training and calibration lineage, point
forecasts, scores, classifications and storage receipts. Hashes detect altered
inputs. The 9.13 ZIP additionally contains explicit public-code/configuration
allowlists, reports, detailed earlier outputs and a checksum inventory. It
excludes `.env`, credentials, database data directories and SQL dumps.

Training is 2019-2024 and the fixed-origin backtest is 2025. Because the full
window was explored before evaluation, this is not an untouched prospective
test. Thresholds and model settings are fixed before held-out accuracy/score
calculations. Do not change them to improve the reported backtest after review.
