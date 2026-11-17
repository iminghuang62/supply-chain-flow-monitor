# Application SQL workload

Phase 10 selects seven application questions. Each saved SQL file includes
query notes, bound parameters and deterministic ordering.

| ID | Question | SQL | Source |
| --- | --- | --- | --- |
| Q1 | Port-HS2 monthly trend | [01_monthly_trend.sql](01_monthly_trend.sql) | Validated mart |
| Q2 | Commodity dependence on one origin | [02_country_dependency.sql](02_country_dependency.sql) | Country facts |
| Q3 | Largest YoY value declines | [03_yoy_declines.sql](03_yoy_declines.sql) | Mart, compared with facts |
| Q4 | At least three consecutive decline months | [04_persistent_declines.sql](04_persistent_declines.sql) | Mart, shared Q3 logic |
| Q5 | Port country/commodity diversification | [05_port_diversification.sql](05_port_diversification.sql) | Country facts |
| Q6 | Ranked anomalies for a month/version | [06_ranked_anomalies.sql](06_ranked_anomalies.sql) | Scores and forecasts |
| Q7 | Largest forecast-actual USD differences | [07_forecast_differences.sql](07_forecast_differences.sql) | Forecasts, snapshots and mart |

Q5 has two modes in one parameterized query. Fact drafts under `validation/`
are reconciliation companions, not extra questions. Country shares cover only
the frozen country population. Q4 means consecutive negative **YoY** changes,
not consecutive MoM decreases.

## Run in PowerShell

From the project directory:

```powershell
py -m queries.workload
```

This executes 10.1-10.7 in order, checks notes/tests for 10.8, and records the
final seven-query set for 10.9. Individual examples:

```powershell
py -m queries.monthly_trend --port-code 2704 --hs2-code 84 --start-month 2019-01 --end-month 2025-12
py -m queries.workload --step 2 --port-code 2704 --start-month 2024-01 --end-month 2025-12
py -m queries.workload --step 4 --minimum-streak 3 --row-limit 20
py -m queries.workload --step 6 --month 2025-03
py -m queries.workload --step 7 --model-version YOUR_EXACT_MODEL_VERSION
```

Defaults: full 2019-2025 scope, all ports and HS2 codes, 20 ranked rows, March
2025 for Q6, and one explicit main-model version from the verified Phase 9 run.
The resolved model version is recorded; versions are never mixed. Q1's selected
example is port 2704 / HS2 84. Q5 validation exercises both modes.

Historical steps 10.1-10.5 can run with the validated Phase 8 data alone: they
do not load Phase 9 run metadata or model-result tables. Only Q6/Q7 and the
complete workflow need stored Phase 9 results. An explicit `--model-version`
can select stored model results without consulting a Phase 9 file manifest.

SQL uses `mysql.connector` placeholders such as `%(port_code)s`. Bind them
through the Python commands; do not paste placeholder SQL into PowerShell or
`mysql>`. NULL port/HS2 bindings mean all selected series. Date bounds are
inclusive YYYYMM values. Queries only read the project database.

## Validation and meaning

For Q6/Q7 regeneration after a Git clone, use the explicit `--model-version`
shown in the report's recorded regeneration command. That bypasses the default
lookup in the ignored Phase 9 run directory. The matching Phase 9 forecasts
and scores must already be present in the restored database. Regeneration
still needs the project database and its local connection settings; the
committed checked examples can be reviewed without either.

Query rows and ordering are checked against independent Python grouping,
calendar matching and ranking over raw database tables in a consistent
read-only snapshot. Q1/Q3 additionally compare full fact and mart results.
Each SQL header and report documents question, parameters, sources, joins,
filters, grouping, sorting, units and missing/zero behavior as it is written.
Committed JSON results (`reports/phase10_1_trend_results.json` and
`reports/phase10_N_query_results.json` for N=2-7) contain checked examples,
parameters and query/result checksums and are available directly from the PR.
Complete CSVs under `reports/generated/phase10/step_N/` are local, Git-ignored
outputs, not downloadable repository evidence. Regenerate them with the
commands above against the restored validated database. Match the recorded
parameters/model version to compare the historical examples; a changed database
can produce different regenerated results. Reports link to committed examples
and show CSV paths as text rather than broken GitHub hyperlinks.

Missing months/countries are not zero-filled. A zero base has undefined growth;
a positive base declining to observed zero is -100%. A missing or non-declining
month breaks Q4's run. Country/category zero totals have undefined shares and
are excluded from share rankings. Weight measures stay separate and use kg;
containerized vessel weight overlaps vessel weight.

Q6 ranks absolute signed scores and preserves the scored actual snapshot. Q7
ranks absolute USD differences; it shows the current actual and revision flag
separately. An unscored forecast stays in Q7 with its observed live actual,
labelled `live_mart_unscored`; it is not assigned a zero anomaly score. Zero
snapshots remain zero. Timestamps are UTC. Flags are review candidates, not
confirmed errors.

Run the isolated edge-case tests:

```powershell
py tests/run_mart_checks.py --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe" --pattern test_phase10_queries.py
```

The disposable test server uses no project `.env`. Ten tests cover gaps,
zero/NULL values, calendar alignment, decline runs, diversification, multiple
model versions, signed-score ordering, source revisions and unscored forecasts.

Both temporary-server runners use an automatically selected TCP port **and**
a unique explicit MySQL socket. On macOS/Linux the socket is kept in a short
private `/tmp/scfm-mysql-*/mysql.sock` directory and removed after server
shutdown. On Windows the socket option gets a unique pipe name; named-pipe
listening is not enabled. This avoids the system server's default socket.

See the [final report](../reports/phase10_final_report.md) and
[selected query set](../reports/phase10_final_query_set.json). These are
correctness/workload results; dashboard implementation, index design and
performance measurements are later deliverables.
