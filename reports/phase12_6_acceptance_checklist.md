# Phase 12.6 Dashboard Acceptance Checklist

**Status: Done — acceptance checks completed and both named sign-offs recorded.**
The original MySQL 8.4.11 isolated-review
checks are retained below. On 2026-11-18, Tester 2 installed requirements in a
fresh Windows virtual environment, passed the smoke test, launched the live
dashboard, compared Q1/Q2 and the top-ranked Q6/Q7 rows with saved SQL, and
passed all nine dashboard tests. Both teammates signed off on 2026-11-18.

## Verified local prechecks

On 2026-11-16, the dashboard ran against the local `supplychain` database with
port `2704`, HS2 `84`, and display month `2025-01`. Its displayed rows matched
the saved read-only SQL called with the same filters:

| Check | Dashboard and saved-SQL result | Status |
| --- | --- | --- |
| [Q1 monthly trend](../queries/01_monthly_trend.sql) | January 2025 import value **5,494,955,403 USD**; YoY **+40.23%**. The displayed vessel, air, and containerized vessel weights matched Q1 individually. | Local precheck passed |
| [Q2 country dependency](../queries/02_country_dependency.sql) | Leading country **China**; share **48.20%** of **5,494,955,403 USD** for this selected port, HS2, month, and frozen country population. | Local precheck passed |
| Streamlit execution | No app exceptions for this selection. | Local precheck passed |

These are checks of this local database snapshot, not fixed values every
teammate's database must reproduce.

## Local edge-case checks with isolated Streamlit fixtures

On 2026-11-16, the following command passed **nine tests**. The new acceptance
tests use mocked query results and errors; they make no database writes.

```bash
.venv/bin/python -m unittest \
  tests.test_dashboard_acceptance_local \
  tests.test_dashboard_country_view \
  tests.test_dashboard_model_views \
  tests.test_dashboard_trends -v
```

| Case | Observed dashboard behavior | Status |
| --- | --- | --- |
| Sparse month and calendar comparisons | A series with January and March 2025 but no February displayed only the observed rows. Its USD chart retained February as a **NULL gap**, not zero. March MoM was N/A; March YoY used the exact March 2024 base and showed +100.00%. | Local fixture passed |
| Missing versus reported zero | January's missing vessel weight remained blank while reported air weight was 0 kg; March's vessel weight was 0 kg while missing air weight stayed blank. A reported zero import value stayed zero. | Local fixture passed |
| Unit labels | The import chart's y-axis was **USD** and the separate weight chart's y-axis was **kg**. The caption said containerized vessel overlaps vessel. | Local fixture passed |
| Empty results | No monthly summary, no positive-value Q2 group, and no Phase 9 model rows each produced a specific explanation, with no app exception. | Local fixture passed |
| Database errors | Simulated connection and Q2 read failures produced clear generic errors. A private-value marker in the simulated exception was not displayed. The live MySQL server was not stopped. | Local fixture passed |

The existing tests also cover zero comparison bases, model-version filtering,
historical zero actual snapshots, and country filters. These local fixtures do
not replace live model-data or second-computer acceptance.

## Live Phase 9 snapshot checks

On 2026-11-16, the private handoff package at
`database/dumps/phase12_dashboard/` passed gzip and SHA-256 checks. Its dump
hash is `1318c7262a28ea3d529fc9b52fe352bca4a632a2b6ff0784da56913fb42b6772`.
It contains 13 tables and no database-selection statements. The dump restored
successfully into `supplychain_phase9_review` on an **isolated, temporary**
MySQL 8.4.11 server; the normal `supplychain` database was not modified. A
separate read-only `scfm_app` account passed `tests/smoke_test.py` there.

| Restored check | Observed | Expected | Result |
| --- | ---: | ---: | --- |
| `trade_flows` | 325,287 | 325,287 | Pass |
| `port_commodity_monthly` | 25,200 | 25,200 | Pass |
| `flow_forecasts` | 3,600 | 3,600 | Pass |
| `flow_anomalies` scored rows | 3,600 | 3,600 | Pass |
| Other table counts | 9 of 9 match | Manifest | Pass |
| Orphan forecasts / anomalies | 0 / 0 | 0 / 0 | Pass |

The restored database has one model version:
`sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e`. A live Streamlit `AppTest`
run used this version and compared displayed rows against the saved read-only
SQL with identical filters. No app exception occurred.

| Check | Identical live SQL and dashboard result | Result |
| --- | --- | --- |
| Q1/Q2, port 2704, HS2 84, January 2025 | Import value 5,494,955,403 USD; MoM +37.34%, YoY +40.23%; separate vessel, air, and container weights matched. Leading country China; share 48.20%. | Pass |
| Q6, all ports/HS2, December 2025, top of 18 flagged rows | Port 3801, HS2 61, `high`, signed score 7.912711521628; predicted 1,246,097 USD, scored and current actual 10,374,057 USD, residual +9,127,960 USD, revision flag false. All displayed fields matched saved Q6. | Pass |
| Q7, all ports/HS2, January 2019–December 2025, top of 20 displayed rows | January 2025, port 1012, HS2 71; `scored_snapshot`, actual 24,327,343,584 USD, predicted 1,719,782,007 USD, difference +22,607,561,577 USD, bounds 0–5,447,028,227 USD, revision flag false. All displayed fields matched saved Q7. | Pass |

The isolated server tested restore compatibility and application behavior. It
is not the normal MySQL service or a permanent teammate installation.

## Safe Phase 9 dump restore commands for a permanent local review database

The complete, matching schema-and-data dump is in the ignored
`database/dumps/phase12_dashboard/` directory. It includes dimensions, trade
facts, `port_commodity_monthly`, `flow_forecasts`, and `flow_anomalies`. It omits
`CREATE DATABASE` and `USE` statements. Do not transfer `.env`, API keys, or
MySQL passwords.

The following commands are for a **separate database on the normal MySQL
service**. They have not been run there because `scfm_app` lacks `CREATE`
privilege and administrator login requires the owner's private password. They
stop before database creation if the checksum, gzip archive, or
database-selection guard fails. The destination name is distinct from
`supplychain`.

```bash
(
  set -euo pipefail
  SCFM_DUMP='database/dumps/phase12_dashboard/supplychain_phase9.sql.gz'
  SCFM_EXPECTED_SHA256='1318c7262a28ea3d529fc9b52fe352bca4a632a2b6ff0784da56913fb42b6772'
  SCFM_MYSQL='/usr/local/mysql/bin/mysql'
  SCFM_REVIEW_DB='supplychain_phase9_review'

  [[ "$SCFM_EXPECTED_SHA256" =~ ^[[:xdigit:]]{64}$ ]] || {
    echo 'STOP: provide the teammate checksum first.'; exit 1;
  }
  [[ -f "$SCFM_DUMP" && -x "$SCFM_MYSQL" ]] || {
    echo 'STOP: dump or MySQL client is missing.'; exit 1;
  }
  printf '%s  %s\n' "$SCFM_EXPECTED_SHA256" "$SCFM_DUMP" | shasum -a 256 -c -
  gzip -t "$SCFM_DUMP"
  if gzip -dc "$SCFM_DUMP" | rg -i '(CREATE|DROP|ALTER)[[:space:]]+DATABASE|(^|[[:space:]])USE[[:space:]]+|`?supplychain`?[.]' >/dev/null; then
    echo 'STOP: dump contains database selection or references to supplychain.'
    exit 1
  fi

  "$SCFM_MYSQL" --protocol=TCP -h 127.0.0.1 -u root -p \
    -e "CREATE DATABASE $SCFM_REVIEW_DB CHARACTER SET utf8mb4;"
  gzip -dc "$SCFM_DUMP" | "$SCFM_MYSQL" --protocol=TCP -h 127.0.0.1 \
    -u root -p "$SCFM_REVIEW_DB"
  "$SCFM_MYSQL" --protocol=TCP -h 127.0.0.1 -u root -p \
    -e "GRANT SELECT ON $SCFM_REVIEW_DB.* TO 'scfm_app'@'127.0.0.1';"
)
```

`CREATE DATABASE` fails if the review schema already exists. Do not rerun the
import into a partly loaded schema; investigate any import error first. The
commands never select or drop the existing `supplychain` schema. MySQL prompts
for the administrator password; do not place it in the command or in Git.

After a successful import, check the complete snapshot and model versions:

```bash
/usr/local/mysql/bin/mysql --protocol=TCP -h 127.0.0.1 -u root -p \
  supplychain_phase9_review -e "
SELECT 'trade_flows' AS table_name, COUNT(*) AS rows_found FROM trade_flows
UNION ALL SELECT 'port_commodity_monthly', COUNT(*) FROM port_commodity_monthly
UNION ALL SELECT 'flow_forecasts', COUNT(*) FROM flow_forecasts
UNION ALL SELECT 'flow_anomalies', COUNT(*) FROM flow_anomalies;
SELECT DISTINCT model_version FROM flow_forecasts ORDER BY model_version;"
```

The Phase 9 report describes **325,287 facts**, **25,200 monthly summaries**,
**3,600 forecasts**, and **3,600 scored rows**. If the transferred snapshot
differs, reconcile it with your teammate before accepting the dashboard. A
forecast's `summary_id` must refer to a summary in this same restored database.

The existing `.env` can remain pointed at `supplychain`. Its loader does not
override an already set process variable, so use a one-command database
override for the review, then stop the app with Ctrl+C:

```bash
MYSQL_DATABASE=supplychain_phase9_review .venv/bin/python tests/smoke_test.py
MYSQL_DATABASE=supplychain_phase9_review .venv/bin/python -m streamlit run dashboard/app.py
```

A later normal `python -m streamlit run dashboard/app.py` reads the original
`MYSQL_DATABASE=supplychain` from `.env` again.

## Tester 2 Windows acceptance — 2026-11-18

Results below were performed by Tester 2 and confirmed from the screenshots
and command outputs supplied during acceptance. They are not a second set of
commands rerun by the assistant.

- Code: `master`, commit `507d6af` (Phase 12 PR #9 merge).
- Setup: existing updated checkout with a fresh `.venv-phase12`; installed
  `requirements.txt`. This was a fresh Python environment, not a separate clone.
- Database: existing local `supplychain`, MySQL **26.7.0**.
- Verified rows: **25,200** monthly summaries, **3,600** forecasts, and
  **3,600** anomalies with non-NULL scores. No data-count discrepancy found.
- Model: `sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e` (3,600 forecasts).
- Smoke test and browser launch: passed, using the tester's private local
  `.env`. No credentials are included in this record.

### Live dashboard versus saved SQL

Q1/Q2 used port **2704**, HS2 **84**, and display month **2025-01**. Q1's SQL
comparison also fetched 2024-01 through 2025-01 to calculate the exact prior
calendar month/year rates used by the dashboard.

| Check | SQL and dashboard comparison | Result |
| --- | --- | --- |
| Q1 import value | 5,494,955,403 USD | Pass |
| Q1 weights | Vessel 386,140,390 kg; air 5,304 kg; containerized vessel 377,940,718 kg, displayed separately | Pass |
| Q1 growth | MoM +37.34%; YoY +40.23% | Pass |
| Q2 dependency | CHINA, country code 5700; 2,648,479,518 USD out of 5,494,955,403 USD; SQL share 48.198380582926%, displayed as 48.20% | Pass |
| Q6 | All ports/HS2, explicit model above, 2025-12; SQL returned 18 flagged rows. Top row: port 3801, HS2 61, high, score 7.912711521628 (display 7.9127), prediction 1,246,097 USD, snapshot/current actual both 10,374,057 USD, residual +9,127,960 USD, revision flag 0/unchecked | Top-ranked row matched |
| Q7 | All ports/HS2, explicit model above, 2019-01 through 2025-12; SQL returned 20 rows. Top row: 2025-01, port 1012, HS2 71, `scored_snapshot`, snapshot/current actual both 24,327,343,584 USD, prediction 1,719,782,007 USD, difference +22,607,561,577 USD, bounds 0–5,447,028,227 USD, revision flag 0/unchecked | Top-ranked row matched |

The live Q6/Q7 comparisons checked all displayed fields of the first-ranked
row; they did not perform an automated comparison of every returned row.
No inconsistency was found in the checks performed. Percentage and score
display rounding matched the SQL values.

### Edge-case tests

The tester ran this command from the project root in a second PowerShell
terminal while the dashboard remained open:

```powershell
.\.venv-phase12\Scripts\python.exe -m unittest tests.test_dashboard_acceptance_local tests.test_dashboard_country_view tests.test_dashboard_model_views tests.test_dashboard_trends -v
```

Result: **9 tests passed in 3.181 seconds; OK**. Fixtures cover sparse months,
missing versus zero values, empty results, unit labels, model filtering and
safe database-error display. These simulated cases do not modify the live
database or require stopping its MySQL service.

## Final two-teammate acceptance — signed off 2026-11-18

Use the **same database snapshot, filters, and model version** for direct SQL
and dashboard comparisons. Record the actual result for each teammate; do not
assume the local precheck values above will match a revised snapshot.

| Check | Tester 1 result/evidence | Tester 2 result/evidence |
| --- | --- | --- |
| Clean setup: requirements install, smoke test, and Streamlit launch | Isolated restore and smoke passed; signed off 2026-11-18 | Passed on Windows with fresh `.venv-phase12` in updated checkout; private local `.env`; MySQL 26.7.0 |
| Q1 displayed USD, separate kg weights, MoM/YoY versus saved Q1 | Live local comparison passed | Passed for port 2704 / HS2 84 / 2025-01; values recorded above |
| Q2 leading country, USD denominator, and share versus saved Q2 | Live local comparison passed | Passed with identical filters; CHINA, 48.20% |
| Q6 flagged row, explicit model version, signed score, scored actual snapshot, current actual, revision flag versus saved Q6 | Live local comparison passed | Top-ranked row matched all displayed fields; 18 SQL rows; 2025-12 |
| Q7 forecast, actual source, USD difference, bounds, and revisions versus saved Q7 | Live local comparison passed | Top-ranked row matched all displayed fields; 20 SQL rows; 2019-01–2025-12 |
| Sparse month, missing versus zero, empty-result, and USD/kg label checks | Local fixture checks passed | Passed dashboard fixture tests; 9 tests overall, OK |
| Wrong model version and database-connection error show safe, clear states | Local fixture checks passed | Passed dashboard fixture tests; 9 tests overall, OK |

Sign-off: Tester 1 _Jui-Ching Yu_  Date 2026-11-18; Tester 2 _I-Ming Huang_  Date 2026-11-18.
Both named sign-offs and the recorded checks are complete; Phase 12.6 is Done.
