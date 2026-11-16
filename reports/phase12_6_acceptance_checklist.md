# Phase 12.6 Dashboard Acceptance Checklist

**Status: Pending.** The local Q1/Q2 comparisons and isolated dashboard
edge-case checks below passed. The matching Phase 9 database dump, live Q6/Q7
comparison, and both teammates' clean-setup sign-off are still needed. Do not
mark 12.6 Done yet.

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

## Safe Phase 9 dump restore plan — prepared, not executed

Ask for a **complete, matching schema-and-data dump** made after Phase 9,
including dimensions, trade facts, `port_commodity_monthly`, `flow_forecasts`,
and `flow_anomalies`. The dump must omit `CREATE DATABASE` and `USE` statements
so it can be restored to a different schema. Ask for its SHA-256 digest and the
reported model version. Transfer the dump outside Git; do not transfer `.env`,
API keys, or MySQL passwords. The existing `database/dumps/` path is ignored.

Run the following **only after the dump arrives**. Replace the checksum
placeholder with the 64-character digest supplied separately by your teammate.
The commands stop before database creation if the checksum, gzip archive, or
database-selection guard fails. The destination name is intentionally distinct
from `supplychain`.

```bash
(
  set -euo pipefail
  SCFM_DUMP='database/dumps/supplychain-phase9.sql.gz'
  SCFM_EXPECTED_SHA256='PASTE_64_CHARACTER_SHA256_HERE'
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

## Final two-teammate acceptance — still pending

Use the **same database snapshot, filters, and model version** for direct SQL
and dashboard comparisons. Record the actual result for each teammate; do not
assume the local precheck values above will match a revised snapshot.

| Check | Tester 1 result/evidence | Tester 2 result/evidence |
| --- | --- | --- |
| Clean setup: requirements install, smoke test, and Streamlit launch | Pending | Pending |
| Q1 displayed USD, separate kg weights, MoM/YoY versus saved Q1 | Pending | Pending |
| Q2 leading country, USD denominator, and share versus saved Q2 | Pending | Pending |
| Q6 flagged row, explicit model version, signed score, scored actual snapshot, current actual, revision flag versus saved Q6 | Pending dump | Pending dump |
| Q7 forecast, actual source, USD difference, bounds, and revisions versus saved Q7 | Pending dump | Pending dump |
| Sparse month, missing versus zero, empty-result, and USD/kg label checks | Pending | Pending |
| Wrong model version and database-connection error show safe, clear states | Pending | Pending |

Sign-off: Tester 1 __________  Date __________; Tester 2 __________  Date __________.
Only after every row is checked should Phase 12.6 change to Done.
