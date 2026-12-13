# Supply Chain Flow Monitor

This project extracts the frozen Census trade scope, validates and loads it
into MySQL, builds monthly summaries, and supports analysis through saved SQL
and a Streamlit dashboard. Dashboard steps 12.1–12.6 are complete; both
teammates signed off on the live and local acceptance checks on 2026-11-18.

## Final project

- **Scale:** 1,260 month–port Census batches yielded 325,287 validated trade facts. The derived mart has 25,200 monthly rows; the reviewed model snapshot has 3,600 forecasts and 3,600 anomaly scores.
- **Database work:** 13 physical MySQL tables, source lineage and quality checks, seven saved analytical queries, and measured before/after query plans for index design.
- **Application:** A Streamlit dashboard presents import trends, country concentration, forecasts, and flagged observations from MySQL.

- [Final report (PDF)](reports/final_report/Supply_Chain_Flow_Monitor_Database_Design_and_Query_Performance.pdf) and [LaTeX source](reports/final_report/main.tex)
- [Database ER diagram](database/ERD.md), [saved SQL workload](queries/README.md), and [measured query-plan evidence](reports/phase11_evidence/README.md)
- [Dashboard](dashboard/README.md) and [project reports index](reports/README.md)

The final report links to the course submission folder containing the approved
raw/processed-data archive and matching MySQL handoff. Large data, database
dumps, and private credentials are not stored in GitHub.

For a teammate setting up their own computer, follow
[the detailed teammate setup guide](TEAMMATE_SETUP.md). GitHub shares the code;
each teammate configures their own private `.env` and receives any ignored
database or data artifacts separately.

For a final clean-clone check, follow the [Phase 13 runbook](reports/phase13_integration_runbook.md)
and its [integration results](reports/phase13_integration_report.md). The isolated
technical check passed on MySQL 8.4.11.

See [Census measures and units](DATA_DICTIONARY.md) for the data dictionary,
separate shipping-weight definitions, and storage/aggregation rules.

## Setup status

The following checklist and step notes are the implementation history. For the
final results and evidence, start with the report and links above.

- [x] Create an independent local Git repository on branch `main`.
- [x] Create all requested project folders and README files.
- [x] Add ignore rules and a blank environment template.
- [x] Pin the sample script's direct dependency and record version information.
- [x] Include a small, reviewed baseline data sample.
- [x] Create the shared GitHub repository and push the reviewed code.
- [x] Confirm both teammates have access and have pushed project work.
- [x] Confirm MySQL Server 8.4.11 through the local smoke test.
- [x] Run the smoke test: required imports and connection to `supplychain` passed.
- [x] Set the MVP date range to January 2019 through December 2025, inclusive.
- [x] Rank all ports using 2019–2023 import value and save the validated top 15.
- [x] Rank HS2 groups within the selected ports using 2019–2023 value and save the validated top 20.
- [x] Select exactly 15 origin countries maximizing coverage within the frozen port/HS2 scope and document coverage.
- [x] Freeze the port, HS2, and country lists across every MVP month before modeling.
- [x] Document all Census value/weight measures, units, periods, and separate mode-specific weights.
- [x] Enforce frozen scope in monthly API requests and validate all returned records before saving.
- [x] Verify that current required data are public/free and required third-party software is free/open source.
- [x] Extract and validate the nine Phase 4 pilot batches (2,234 unique records).
- [x] Load the Phase 4 pilot through staging into local MySQL (2,234 unique facts).
- [x] Reconcile all nine pilot batches against files, staging, facts and audits (zero unexplained differences).
- [x] Reload all nine batches and verify unchanged facts, dimensions and explained audit growth (0 inserted, 2,234 unchanged).
- [x] Complete Phase 4's consolidated pilot report, rough full-run estimates and GO decision for Phase 5.
- [x] Complete Phase 5.1: verify frozen scope and save the deterministic 1,260-batch request manifest.
- [x] Complete Phase 5.2: verify scoped requests, private key handling and bounded failure/retry behavior offline.
- [x] Complete Phase 5.3: add extraction run IDs, attempt measurements, batch outcomes and saved progress; verify offline.
- [x] Complete Phase 5.4: extract all 1,260 frozen batches and verify the saved files and counts (325,287 records).
- [x] Complete Phase 5.5: verify a full cached rerun, interrupted recovery and damaged-cache handling without HTTP requests.
- [x] Complete Phase 5.6: independently reconcile all 1,260 saved batch outcomes, file contents and counts against the manifest and original execution.
- [x] Complete Phase 5.7: consolidate the extraction report, verified inventory and Phase 6 handoff instructions.
- [x] Complete Phase 6.1: verify all saved input files, metadata bindings and raw/CSV response structures without changing data.
- [x] Complete Phase 6.2: classify every raw row against frozen scope, requested partitions and detailed HS2 reporting levels.
- [x] Complete Phase 6.3: verify exact numeric values, SQL field limits, missingness and saved CSV agreement.
- [x] Complete Phase 6.4: audit business-key duplicates and observed coverage across the frozen scope.
- [x] Complete Phase 6.5: bind verified candidate files and local quality-rule evidence for the loading handoff.
- [x] Complete Phase 6.6: reconcile every raw row to one accepted, excluded or rejected outcome per batch and overall.
- [x] Complete Phase 6.7: review quality, approve the SHA-bound Phase 7 input manifest and document the loading handoff.
- [x] Complete Phase 7.1: verify approved files, MySQL schema and existing pilot fact overlap before any full-load writes.
- [x] Complete Phase 7.2: test one approved MySQL batch through staging, facts and linked quality results, including rollback.
- [x] Complete Phase 7.3: resume from verified MySQL batch evidence and load the full approved dataset without API calls.
- [x] Complete Phase 7.4: independently reconcile the full approved load and verify a repeat leaves facts and audits unchanged.
- [x] Complete Phase 7.5: report final MySQL row counts, lineage, run outcomes, and estimated table/index sizes.

**Phase 5 is complete.** Start with the
[final extraction report and Phase 6 handoff](reports/phase5_extraction_report.md)
and [verified handoff results](reports/phase5_handoff_results.json). The selected
dataset is saved locally: 1,260 batches, 325,287 records and 3,780 files. Detailed
quality auditing follows in Phase 6 and full MySQL loading in Phase 7. Git does
not include the ignored extracts; the handoff explains separate dataset transfer.

**Phase 4 is complete.** See the [consolidated pilot report](reports/phase4_pilot_report.md)
for evidence, estimates, limitations and the Phase 5 handoff.

**Phase 5.1 is complete.** The [full request manifest](reports/phase5_request_manifest.json)
lists every month-port batch and output path, with shared frozen filters. Generate it
offline using `python -m pipeline.plan_extraction`, or verify existing bytes using
`python -m pipeline.plan_extraction --check`. See the
[manifest verification](reports/phase5_manifest_verification.md). Planning does not
download data or connect to MySQL.

**Phase 5.2 is complete.** The
[request safety verification](reports/phase5_request_safety_verification.md) records
offline authentication, request-filter and failure checks. Requests retain three
attempts and a 60-second connect/read timeout. Retry-After seconds or HTTP dates
are honored within a 60-second automatic wait; longer waits stop without an early
retry. Those checks used mock responses; the live extraction is recorded below.

**Phase 5.3 is complete.** The
[metrics verification](reports/phase5_request_metrics_verification.md) and
[simulated report example](reports/phase5_request_metrics_example.json) document
run IDs, request attempts, decoded response-body bytes, timings, cache use and
failed/interrupted outcomes. Progress is saved after each completed batch.
The example uses mock responses and timings; it is not Census download evidence.
**Phase 5.4 is complete.** The
[full extraction verification](reports/phase5_extraction_verification.md) and
[file inventory](reports/phase5_extraction_results.json) record 1,260 completed
batches and 325,287 records: 1,251 fresh downloads plus nine verified caches.
The 3,780 expected raw/metadata/CSV files occupy 165.1 MB and remain local and
ignored. The completed run had no retries, failures or quality flags and took
11.45 minutes. These files have not been loaded into MySQL by this step.
**Phase 5.5 is complete.** The
[resume verification](reports/phase5_resume_verification.md) and
[results](reports/phase5_resume_results.json) record a full offline rerun:
1,260 cached batches, 325,287 records, zero HTTP calls and no changed dataset
bytes. Temporary fixtures verified interrupted recovery, five damaged-cache
failures and rebuilding a missing CSV from valid raw data.

**Phase 5.6 is complete.** The
[completeness verification](reports/phase5_completeness_verification.md) and
[results](reports/phase5_completeness_results.json) independently reconcile all
1,260 saved batches, 3,780 files and 325,287 raw/processed records against the
manifest, metadata, inventory and original execution report. All 84 months have
15 validated port outcomes, with no missing or unexplained batches. The audit
made no HTTP requests or data changes. Phase 5.7's consolidated handoff is linked
above; the remaining Phase 6 row-level quality audit and database loading remain pending.

**Phase 6.1 is complete.** The
[input verification](reports/phase6_input_verification.md) and
[results](reports/phase6_input_results.json) confirm all 1,260 batches and 3,780
files match the Phase 5 snapshot. Required raw fields, agreeing repeated Census
columns, metadata bindings and CSV structure passed, with 325,287 raw/processed
rows. Inputs remained unchanged; no credentials were read and no API or MySQL
calls were made.
Remaining Phase 6 checks determine final row acceptance and approved loading
inputs; Phase 7's full MySQL load remains pending.

**Phase 6.2 is complete.** The
[scope verification](reports/phase6_scope_verification.md) and
[results](reports/phase6_scope_results.json) record 325,287 scope-passing rows
across all 1,260 batches, with zero excluded or rejected rows. Frozen membership,
exact batch month/port, code formats and DET/HS2 levels passed. Per-file counts
reconcile and the dataset fingerprint is unchanged. Numeric and SQL checks
follow in the completed 6.3 audit below; duplicate and final approval remain pending.

**Phase 6.3 is complete.** The
[value verification](reports/phase6_value_verification.md) and
[results](reports/phase6_value_results.json) record 325,287 value-passing rows
across all 1,260 batches, with zero new rejections, warnings or CSV discrepancies.
Exact integer limits, required labels and missing/zero policies passed; all
3,780 input files are unchanged. Phase 6.4-6.7 still determine final acceptance.

**Phase 6.4 is complete.** The
[duplicate and coverage verification](reports/phase6_duplicate_verification.md)
and [results](reports/phase6_duplicate_results.json) find 325,287 distinct
month-port-country-HS2 keys, no identical or conflicting duplicates, and
86.05% occupancy of the 378,000 possible frozen combinations. The other
52,713 combinations have no observed row; they are not reported zeros. All
batch counts reconcile and the input fingerprint is unchanged. Phase 6.5-6.7
still prepare final evidence and loading approval.

**Phase 6.5 is complete.** The
[candidate input manifest](reports/phase6_candidate_input_manifest.json),
[handoff report](reports/phase6_handoff_verification.md) and
[results](reports/phase6_handoff_results.json) bind 1,260 batches and 3,780
unchanged files to 325,287 candidate rows. All 13,860 per-batch quality-rule
results passed; excluded and rejected counts are zero. Row evidence remains
linked by source path and checksum. The later 6.6 and 6.7 checks complete the
loading-input approval; the full MySQL load remains Phase 7 work.

**Phase 6.6 is complete.** The [reconciliation report](reports/phase6_reconciliation_verification.md)
and [per-batch results](reports/phase6_reconciliation_results.json) independently
account for every raw row: 325,287 raw = 325,287 accepted + 0 excluded + 0
rejected. All 1,260 batches balance, source files and local evidence remain
unchanged, and warnings are kept separate from final row outcomes. The 6.7
approval decision is recorded below.

**Phase 6.7 is complete.** The [final quality report](reports/phase6_quality_report.md)
and [approved input manifest](reports/phase6_approved_input_manifest.json)
approve 325,287 accepted rows in 1,260 batches for Phase 7. All prior quality
and reconciliation evidence passed, with zero unresolved rejections or failed
rules. The manifest binds the candidate list and source snapshot by checksum;
Phase 7 must recheck those files and implement the full MySQL load.

**Phase 7.1 is complete.** The [read-only preflight](reports/phase7_preflight_verification.md)
and [results](reports/phase7_preflight_results.json) verify all 1,260 batches
and 3,780 approved files. The corrected MySQL schema passed, and all 2,234
existing pilot facts match the approved keys, labels and exact measures. There
were 323,053 candidate new facts at that checkpoint. The loader reruns this
gate before database writes.

**Phase 7.2 is complete.** The [one-batch load report](reports/phase7_2_loader_verification.md)
records 260 approved rows inserted with run/source lineage and 11 linked quality
results. A separate injected failure rolled back its batch writes. The local
database had 2,494 facts at that checkpoint.

**Phase 7.3 is complete.** The [full-load report](reports/phase7_3_full_load_verification.md)
records all 1,260 approved source batches, 325,287 staged rows, 13,860 linked
quality results and 325,287 unique facts in MySQL. A second execution verified
the completed work without another database write. The independent reconciliation
follows in Phase 7.4; the final size report remains Phase 7.5.

**Phase 7.4 is complete.** The [full-load reconciliation](reports/phase7_4_reconciliation_verification.md)
matches 1,260 approved sources, 325,287 accepted and staged rows, 13,860
quality results, and 325,287 unique facts. It confirms 323,053 inserts and
2,234 unchanged pilot facts. A repeat run created no new audit rows and left
the exact fact fingerprint unchanged. A conflicting historical value was
rejected in a disposable MySQL test.

**Phase 7.5 is complete.** The [final load and size report](reports/phase7_5_full_load_report.md)
confirms the reconciled row counts and run outcomes in MySQL 8.4.11. The 13
project tables hold 325,287 trade facts; MySQL estimates 135.06 MiB of allocated
data and secondary-index space across those tables, including staging.

## Project layout

```text
config/             Shared MVP date bounds and non-secret configuration
data/raw/           Unchanged source extracts; one small sample is tracked
data/processed/     Cleaned datasets; one small sample is tracked
database/           Schema and migrations; local files and dumps are ignored
pipeline/           Frozen-scope monthly extraction, selection, and date helpers
analytics/          Monthly analysis, forecasting, and anomaly scoring
dashboard/          Streamlit dashboard and read-only SQL access
queries/            Reusable SQL source files
experiments/        Exploratory notebooks and scripts
tests/              Offline pipeline tests and manual MySQL smoke test
reports/            Reviewed reports and baseline sample metrics
census_sample_test.py  Bounded live sample using the production extractor
.env.example        Blank template; real .env files are ignored
.python-version     Python baseline
requirements.txt    Shared package-version snapshot, including smoke-test packages
TEAMMATE_SETUP.md    Detailed local onboarding and private credentials
DATA_DICTIONARY.md   Census measures, units, collection status, and aggregation rules
```

## MVP date range

The MVP covers **January 2019 through December 2025, inclusive: 84 monthly
periods**. The shared bounds are defined in
[`config/project.json`](config/project.json):

```json
{
  "start_month": "2019-01",
  "end_month": "2025-12"
}
```

[`pipeline/date_range.py`](pipeline/date_range.py) reads that file through
`get_mvp_months()` and generates every month, including both endpoints. After
freezing, the monthly extractor loads dates and membership together from the
verified snapshot via `pipeline.scope.load_frozen_scope()`.

From the project root, verify the range without credentials or a database:

```bash
python -m pipeline.date_range
```

Expected output:

```text
MVP date range: 2019-01 through 2025-12 (inclusive)
Monthly periods: 84
```

## Select the MVP ports

Rank ports using the **sum of monthly `GEN_VAL_MO` from January 2019 through
December 2023** (60 months), then choose the top **15**. The settings are in
[`config/port_selection.json`](config/port_selection.json). This is a ranking
by import value in dollars, covering sea, air, and land ports, all countries,
and all commodities.

Choose ports first to limit the full extraction workload, give both teammates
the same scope, and keep 2024–2025 outcomes out of the selection decision.
Choose HS2 groups next, then origin countries within the chosen port/commodity
scope. Keep all three lists fixed across the full 2019–2025 MVP before modeling.

With `.venv` active and your Census key in the root `.env`, run:

```bash
python -m pipeline.rank_ports
```

Successful runs produce `config/ports.csv`, `config/selected_ports.json`, the
full ranking, and validation evidence under `reports/`. Cached raw responses
allow resuming interrupted requests and reproducing the selection offline.
Read the [selection method and validation rules](reports/port_selection_method.md)
for details. The command writes the selected list only after every selection
month is processed and every selected port has complete monthly coverage.

The completed ranking covers **395 ports and 20,841 port-month records**.
The selected 15 account for **$8,248,922,708,778**, or **59.06%** of the
**$13,967,977,488,832** all-port import value in the selection period.
All selected ports have 60 observed months and supplied port names, and all
60 monthly totals reconcile to the national totals. See the
[selected-port table and results](reports/port_selection_summary.md),
[`config/ports.csv`](config/ports.csv), and
[`config/selected_ports.json`](config/selected_ports.json). Use the saved list
for subsequent scope selection and all full-MVP months.

## Select the MVP HS2 commodity groups

**HS2** means the first two digits of the Harmonized System commodity code:
a broad product category, such as machinery (84) or electrical equipment (85).
Select the top **20 groups** by cumulative monthly `GEN_VAL_MO` during
**2019–2023**, within the saved **15-port scope**, across all countries.
The selection rule is in `config/hs2_selection.json`.

This fixes product scope before full extraction and origin-country selection.
Use the same HS2 list for all 84 months of the full 2019–2025 MVP. From the
project root with `.venv` active and the Census key configured locally:

```bash
python -m pipeline.rank_hs2
```

The script caches port-year batches and reconciles all 900 port-month totals
against the saved all-commodity data. Successful runs save
`config/commodities.csv`, `config/selected_hs2.json`, the full ranking, and
evidence under `reports/`. HS2 coverage uses all-commodity value at the selected
ports as its denominator. Read the
[HS2 selection method](reports/hs2_selection_method.md) for details.

The completed ranking covers **97 HS2 groups and 86,691 port–HS2–month
observations**. The selected 20 account for **$6,865,285,646,084**, covering
**83.23%** of the selected ports' **$8,248,922,708,778** all-commodity value.
The top 15 alone cover 77.10%. All **900 port-month totals reconcile**, and
each selected group has observations for all 900 port-month combinations.
The source includes 609 absent combinations among the other candidate groups;
these were not zero-filled.

See the [selected groups and results](reports/hs2_selection_summary.md),
[`config/commodities.csv`](config/commodities.csv), and
[`config/selected_hs2.json`](config/selected_hs2.json). The list includes HS2 98,
the source's special-classification category, under the all-valid-HS2 rule.
Use these frozen ports and commodity groups when selecting origin countries next.

## Select exactly 15 origin countries

Choose one shared country list by 2019–2023 aggregate general import value
within the frozen 15 ports and 20 HS2 groups. The 15 largest individual-country
totals maximize coverage for a fixed 15-country limit. Equal-value ties use
ascending Census country code. Settings live in `config/country_selection.json`.

```bash
python -m pipeline.rank_countries
```

For efficient acquisition, the script sums December `GEN_VAL_YR` across the
five selection years. Each December all-country total and its country-detail
sum must match the corresponding sum of 12 saved monthly `GEN_VAL_MO` values.
This validates 1,500 annual port–HS2 totals against the 18,000-observation
monthly baseline. The monthly extractor below retrieves country-level facts;
the complete selected historical download was completed in Phase 5.4.

The coverage denominator is **$6,865,285,646,084**, the all-country value within
the selected port/HS2 scope, rather than nationwide imports. Successful runs
save `config/countries.csv`, `config/selected_countries.json`, rankings, coverage
by port/HS2 cell, and evidence. See the
[country selection method](reports/country_selection_method.md) for eligibility,
reconciliation, caching, and coverage definitions. Keep the final 15 countries
fixed for every month of the full 2019–2025 MVP.

The completed country ranking covers **234 observed Census countries/areas**
and **98,191 country–port–HS2–year records**. The selected 15 retain
**$5,520,002,240,731 / $6,865,285,646,084 = 80.40%** of 2019–2023 import
value within the frozen port/HS2 scope. All **1,500 annual totals** reconcile
to country detail and the **18,000 monthly baseline observations**.

The selected origins are China, Mexico, Canada, Germany, Japan, Vietnam,
India, Switzerland, Ireland, Taiwan, South Korea, Italy, Thailand,
United Kingdom, and Malaysia, in descending value order. See the
[country results and coverage calculation](reports/country_selection_summary.md),
[`config/countries.csv`](config/countries.csv), and
[`config/selected_countries.json`](config/selected_countries.json).
Overall coverage is value-weighted; individual port–HS2 cells range from
12.36% to approximately 100%, as documented in
[`reports/country_coverage_by_port_hs2.csv`](reports/country_coverage_by_port_hs2.csv).
The port, commodity, and country lists are now fixed for the full-MVP extraction.

## Frozen scope for extraction and modeling

**Scope v1 is frozen:** the same **15 ports, 20 HS2 groups, and 15 origin
countries** apply to all **84 months from January 2019 through December 2025**.
The selection period remains January 2019 through December 2023; it is separate
from the full MVP period.

The canonical files are [`config/frozen_scope_v1.json`](config/frozen_scope_v1.json)
and its [`SHA-256 checksum`](config/frozen_scope_v1.sha256). Both teammates must
copy the same pair without reformatting the JSON. Verify the freeze and compare
the printed checksum:

```bash
python -m pipeline.freeze_scope --check
```

The command validates the saved bytes and compares current source dates and
membership against v1. Repeating `python -m pipeline.freeze_scope` also verifies
the existing version without replacing it. The snapshot records hashes of the
four public source files as they existed at creation; harmless changes to
selection-report metadata do not replace the snapshot or change membership.

New full-extraction, forecasting, and anomaly modules must use the shared loader:

```python
from pipeline.scope import load_frozen_scope

scope = load_frozen_scope()
months = scope.months
ports = scope.ports
hs2_codes = scope.hs2_codes
country_codes = scope.country_codes
run_metadata = {"scope_version": scope.scope_version, "scope_sha256": scope.sha256}
```

The loader verifies the checksum and returns immutable tuples so monthly loops
reuse the same membership. Record the version and hash with datasets and model
results. When loading a model for forecasting or scoring, enforce its recorded
scope with `load_frozen_scope(expected_sha256=run_metadata["scope_sha256"])`.
See [`analytics/README.md`](analytics/README.md) for the modeling contract.

Missing observations require explicit handling; keep the member in scope and
investigate missingness or confirmed zeros. Do not substitute a different
country, commodity, or port for a particular month. The 378,000 possible
month–port–HS2–country combinations are a scope ceiling, not an observed row
count, API-call estimate, or instruction to zero-fill the full grid.

After an agreed scope change and revalidation, preserve v1 and create a new
version with `python -m pipeline.freeze_scope --version v2`. Use a new dataset
and model run for the new scope and explicitly load its snapshot; the default
loader remains pinned to v1. Existing versions are never overwritten by the tool.

## Census measures and units

[`DATA_DICTIONARY.md`](DATA_DICTIONARY.md) documents all 14 endpoint value/weight
fields and the 14 remaining identifier, date, and summary fields. Monthly fact
measures use **USD** for general import value and **kg** in three separate
columns for vessel, air, and containerized-vessel shipping weight.

Containerized-vessel traffic overlaps vessel traffic, so adding those weight
fields double-counts cargo. Keep all three weights separate, and never combine
value and weight into a generic measure. Monthly and year-to-date fields have
different period meanings; only a December YTD value represents a full year.
The dictionary defines proposed exact numeric storage, missing-value handling,
source limitations, and explicitly labeled display conversions.

The monthly extractor and sample wrapper request all four core measures.
The verified January 2019 pilot includes `CNT_WGT_MO`. Original sample files
retain their older response and lack this field; they were not refreshed or
zero-filled. Optional mode-specific value and YTD-weight fields remain uncollected.

## Public data and free software

The current local project requires no paid data subscription or software
license purchase. Census provides its [international trade API as a free service](https://www.census.gov/data/academy/resources/one-pagers/international-trade-data-tools.html)
and [free API keys](https://www.census.gov/library/video/2026/adrm/requesting-a-census-data-api-key.html).
[Python](https://www.python.org/about/) and
[MySQL Community Edition](https://www.mysql.com/products/community/) are free
and open source. Python dependencies are pinned in `requirements.txt`; the
resource inventory records the earlier seven-package license check and needs
updating for packages added during analytics and dashboard work.

See [the baseline resource and license inventory](reports/public_free_resources.md)
for the original package checks. GitHub is optional for local execution and offers a free
plan; it is not an open-source runtime dependency. Check the license and cost
of each additional package or data source before making a blanket claim about
the complete current environment.

## Python environment and versions

| Component | Version | Status |
| --- | --- | --- |
| Python | 3.13.7 | Observed locally; project baseline in `.python-version` |
| MySQL client | 8.4.0 | Observed locally via `mysql --version` |
| MySQL server | 8.4.11 | Confirmed by the user's successful local smoke test |
| requests | 2.34.2 | Installed and import-verified in `.venv`; pinned in `requirements.txt` |
| mysql-connector-python | 26.10.0 | Installed in `.venv`; imported as `mysql.connector` |
| python-dotenv | 1.2.4 | Installed in `.venv`; imported as `dotenv` |
| pandas | 3.1.1 | Installed in `.venv`; pinned for the dashboard |
| Streamlit | 1.67.0 | Installed in `.venv`; pinned for the dashboard |

MySQL Server must be installed and running separately from the Python packages.
The Census script uses `requests`; the smoke test also needs the MySQL driver
and dotenv loader. The current `requirements.txt` pins nine packages, including
the dashboard's pandas and Streamlit dependencies.

On October 25, 2026, the user reported a passing smoke test against MySQL 8.4.11
and the `supplychain` database. Package versions above were read from the local
virtual environment. The MySQL client and server are separate components and
can report different versions.

Run these commands from the project root. Create `.venv` only when setting up a
new checkout; if it already exists, start with the activation command:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -c 'import requests, mysql.connector, dotenv; print("All imports passed")'
```

`.python-version` records the baseline but does not install or switch Python
unless you use a version manager that reads it. On Windows, activate the virtual
environment with `.venv\Scripts\Activate.ps1` instead.

When the team agrees on dependency changes, capture installed package versions
from the project's activated `.venv` and review the updated file in your editor.
Send the same file to both teammates. This replaces `requirements.txt` with a
version snapshot, including transitive packages; do not run it from a general
Conda environment.

```bash
python -m pip freeze > requirements.txt
```

## Local credentials and secret management

The real `.env` file belongs at the project root, next to this README. It is
ignored by Git. Each teammate keeps their own local file and credentials; the
tracked `.env.example` contains variable names and safe example settings only.

On macOS/Linux, create `.env` only if it does not already exist, then restrict
its file permissions:

```bash
test -e .env || cp .env.example .env
chmod 600 .env
```

Open `.env` in your editor and set the following variables. The blank secret
values below are intentional: fill them in only in your local `.env` file.

```dotenv
CENSUS_API_KEY=
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=supplychain
MYSQL_USER=scfm_app
MYSQL_PASSWORD=
```

Use the password assigned to the project MySQL user, not the administrator's
password. Quote values containing spaces or special characters according to
[python-dotenv's file format](https://github.com/theskumar/python-dotenv#file-format).
Request your own Census key through the
[Census developer portal](https://www.census.gov/data/developers.html).

- Keep the Census API key and database password out of README files, source
  code, SQL scripts, notebooks, screenshots, and Git commits. Update the example
  template with names or blank values only.
- Do not print `.env`, the process environment, connection settings, or full
  Census request URLs. Census requests include the key in a query parameter.
  Redact credentials before sharing logs or errors.
- Each teammate should use their own Census key and local MySQL password.
  If a credential must be shared, use an approved password manager rather than
  a repository, issue, or chat message.
- `.gitignore` excludes `.env`, credential files, local database files, caches,
  and most extracts. It does not detect secrets embedded in tracked files.
  Keep only the reviewed small data samples in version control.

Before committing, confirm `.env` is ignored and is not tracked:

```bash
git check-ignore -v .env
git ls-files -- .env
git diff --cached --name-only
```

The first command should show an ignore rule; the second should print nothing.
If `.env` appears as tracked, run `git rm --cached -- .env` to remove it from
Git's index while preserving your local file. Review staged files locally and
never force-add `.env`.

If a secret is exposed, revoke or rotate it first, update local credentials,
and rerun the relevant check. For a Census key, use Census's key-management or
support process; for a MySQL password, have the administrator reset the project
account password. Removing a file from the latest commit does not erase older
copies; coordinate repository-history cleanup if needed. See
[GitHub's exposed-secret guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

## Local MySQL database and project user

The working local configuration uses database `supplychain`, account
`scfm_app`, and TCP host `127.0.0.1:3306`. If your smoke test already passes,
keep that setup and skip account creation.

For a new machine, connect through an administrator account:

```bash
mysql -u root -p
```

Run this SQL once. `IDENTIFIED BY RANDOM PASSWORD` returns a generated password;
save it directly to your local `.env` or password manager without copying the
result into project files or shared logs.

```sql
CREATE DATABASE supplychain CHARACTER SET utf8mb4;

CREATE USER 'scfm_app'@'127.0.0.1'
  IDENTIFIED BY RANDOM PASSWORD;

GRANT SELECT, INSERT, UPDATE
  ON supplychain.*
  TO 'scfm_app'@'127.0.0.1';

SHOW GRANTS FOR 'scfm_app'@'127.0.0.1';
EXIT;
```

Limit the application account to the project database and the operations it
needs. Add `DELETE` only if the pipeline needs it. Use an administrator or a
separate migration account for table creation and schema changes; do not give
the application global privileges, `ALL PRIVILEGES`, or `GRANT OPTION`.
Reference: [MySQL database-level grants](https://dev.mysql.com/doc/refman/8.4/en/grant.html).

Verify the connection and review privileges using the project account:

```bash
mysql --protocol=TCP -h 127.0.0.1 -P 3306 -u scfm_app -p supplychain
```

```sql
SELECT VERSION(), DATABASE(), CURRENT_USER();
SHOW GRANTS;
EXIT;
```

Enter the password at the prompt; do not include it in the shell command.
Expected database: `supplychain`. Expected account: `scfm_app@127.0.0.1`.
The connection smoke test does not independently verify least-privilege grants;
use `SHOW GRANTS` to check them.

## Run the setup smoke test

From the project root with `.venv` active and local MySQL running:

```bash
python tests/smoke_test.py
```

The test imports `requests`, `mysql.connector`, and `dotenv`, loads the root
`.env`, connects with a five-second timeout, and runs the read-only query
`SELECT VERSION(), DATABASE()`. It does not create tables or change data.

Expected output from the confirmed local setup:

```text
PASS: Required Python packages imported.
PASS: MySQL 8.4.11, database supplychain.
Smoke test passed.
```

This verifies imports, authentication, database selection, and a read-only
query. It does not validate the Census key, pipeline transformations, or data
quality. Rerun it after environment, credential, or database changes.

| Symptom | Next step |
| --- | --- |
| `ModuleNotFoundError` | Activate `.venv` and install the packages listed above. |
| Missing settings or password-placeholder message | Edit the local `.env`, fill in the required MySQL settings, and save. |
| MySQL error `1045` | Check the project username, password, and account host. |
| MySQL error `1049` | Confirm the `supplychain` database exists. |
| MySQL error `2002` or `2003` | Check that MySQL Server is running at the configured host and port. |

`load_dotenv` preserves existing process environment variables by default. If
an old exported value overrides your edited `.env`, unset that variable or open
a fresh terminal before retrying. Do not print its value while diagnosing it.
Reference: [dotenv loading behavior](https://github.com/theskumar/python-dotenv#getting-started).

## Extract only the frozen MVP

[`pipeline/extract_mvp.py`](pipeline/extract_mvp.py) verifies the frozen snapshot
and checksum before planning requests. It uses **84 months, 15 ports, 20 HS2
groups, and exactly 15 countries**. Every request specifies one month and one
port, with explicit lists of the selected HS2 and country codes; no wildcard
or all-country requests are used by this extractor.

From the project root with `.venv` active, preview the entire plan offline:

```bash
python -m pipeline.extract_mvp
```

This writes [`reports/mvp_extraction_plan.json`](reports/mvp_extraction_plan.json)
and makes no API or MySQL connection. The full plan has **1,260 month–port
batches**, each returning at most **300 HS2–country records**. The 378,000
possible keys are a ceiling, not a promise that every observation exists.
Retries can increase HTTP attempts.

Test one batch, using your private `CENSUS_API_KEY` from `.env` automatically:

```bash
python -m pipeline.extract_mvp --execute --limit 1
```

The first batch is January 2019, port `2704`, all 20 selected HS2 groups and
15 countries. This batch returned **259 valid rows**. The completed Phase 4.3
pilot covers nine month-port batches and **2,234 unique records**; see the
[verification report](reports/phase4_extraction_verification.md) for the exact
pilot commands, validation results and file hashes. Phase 4.4 also completed
the [local MySQL pilot load](reports/phase4_load_verification.md). Phase 4.5's
[read-only reconciliation](reports/phase4_reconciliation.md) also passed.
The [full pilot reload comparison](reports/phase4_rerun_verification.md) passed
in run 3 with zero inserted facts and 2,234 unchanged facts. The
[completed pilot report](reports/phase4_pilot_report.md) records the Phase 4.7
GO decision and rough full-run estimates. The full selected historical extraction
is now [complete](reports/phase5_extraction_verification.md).

To explicitly run or resume the full historical extraction:

```bash
python -m pipeline.extract_mvp --execute
```

Phase 5.4 completed all 1,260 batches with 325,287 records. Optional `--month`, `--port`,
and `--hs2` selectors can narrow the run only to members already in v1:

```bash
python -m pipeline.extract_mvp --month 2025-01 --port 2704 --hs2 84
```

Add `--execute` to download that preview. Every returned row must match the
requested month, port, and HS2 groups, one of the 15 frozen country codes, and
the detailed HS2 aggregation level. Duplicate keys or malformed required values
stop the batch **before raw or processed data are saved**. Missing observations
are not filled with zeros or replaced with other countries.

Validated raw JSON and request/checksum metadata go under
`data/raw/mvp_v1/YYYY-MM/`; matching cleaned CSV files go under
`data/processed/mvp_v1/YYYY-MM/`. Those extracts are ignored. A rerun verifies
and reuses matching raw caches, then regenerates processed CSVs. An incomplete
or mismatched cache stops the run for review; it is not silently trusted.
For Phase 4 pilot loading, follow
[the database instructions](database/README.md#phase-4-pilot-loading). The loader
uses these saved files and the reviewed nine-batch manifest; it makes no API
calls. Schema setup is a separate administrator step. Preview with:

```bash
python -m pipeline.load_pilot
```

Each execution writes a private-key-free run report under
`reports/generated/mvp_extraction/`. It records observed rows, no-data batches,
quality flags, scope hash, and completion status. A limited or subset run never
claims full-MVP completion. Full completion means every planned month–port
batch was validated, including explicit no-data responses; it does not mean
every possible key was observed. See [the scope audit](reports/mvp_scope_audit.md).

The `rank_ports`, `rank_hs2`, and `rank_countries` modules are separate selection
tools. They deliberately inspect broader, bounded 2019–2023 populations to rank
candidates. Their caches and the original samples are selection/source evidence,
not the monthly MVP fact dataset.

## Run the Census sample

```bash
python census_sample_test.py
```

This now calls the same guarded extractor for January 2025, port `2704`, HS2
`84`, and only the 15 frozen countries. It loads `.env` automatically and saves
to the `mvp_v1` folders above, without replacing the original sample fixtures.
It is a live API check, separate from the local MySQL smoke test.

The original archived sample contains 66 raw rows and 65 country-detail rows,
including 50 countries outside v1. Keep it as historical source evidence;
do not use it as frozen-scope modeling input. It also predates `CNT_WGT_MO`.
Inspect the archived sample metrics without credentials or API access:

```bash
python -m json.tool sample_metrics.json
```

## Create and publish the shared GitHub repository

Deferred by the team. The instructions below are for later; they are not a
prerequisite for the local setup or smoke test. Until then, share selected
project files as described in [the teammate guide](TEAMMATE_SETUP.md#2-receive-a-clean-project-copy).

This folder has its own local repository. Before any `git add`, confirm that
the following prints this project folder:

```bash
git rev-parse --show-toplevel
```

If starting from an uninitialized copy, run `git init -b main .` inside this
folder first. An unrelated repository exists above the original project folder;
do not stage files from that parent repository.

1. Sign in to GitHub and open [New repository](https://github.com/new).
2. Choose the intended personal account or organization as owner, and name the
   repository `supply-chain-flow-monitor`. Choose the visibility required by
   your team or course; use private if the project is for your team only.
3. Leave the README, `.gitignore`, and license initialization options unchecked
   because these local files already exist. Click **Create repository**.
4. From this project folder, stage only the prepared project files, review them,
   and create the initial commit:

```bash
git add README.md TEAMMATE_SETUP.md DATA_DICTIONARY.md .gitignore .env.example .python-version requirements.txt census_sample_test.py config data database pipeline analytics dashboard queries experiments tests reports
git diff --cached --stat
git diff --cached
git commit -m "Initialize shared project structure and environment"
```

5. Replace `OWNER` with the actual GitHub username or organization, then connect
   and push the local repository:

```bash
git remote add origin https://github.com/OWNER/supply-chain-flow-monitor.git
git push -u origin main
git remote -v
```

The explicit staging list leaves the existing proposal documents and original
root-level sample outputs untouched. An identical legacy script with a trailing
space in its filename is ignored as an archive. Review any extra files separately before
adding them. No commit or push has been made by this scaffold setup.

Reference: [GitHub's repository creation instructions](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository).

## Invite both teammates and verify access

For a personal repository, open **Settings → Collaborators → Add people** and
invite each teammate using their exact GitHub username. For an organization
repository, use its repository access settings and grant the team members Write
access according to the organization's rules. Both teammates must accept their
invitations; a pending invitation is not confirmed access.

After acceptance, each teammate should clone the repository and push a uniquely
named verification branch from their own authenticated GitHub account:

```bash
git clone https://github.com/OWNER/supply-chain-flow-monitor.git
cd supply-chain-flow-monitor
git switch -c access-check/YOUR_GITHUB_USERNAME
git push -u origin access-check/YOUR_GITHUB_USERNAME
```

Replace both placeholders. This verifies push permission without changing
project files. Confirm both branches appear on GitHub, record the result below,
then each teammate can delete their own verification branch:

```bash
git push origin --delete access-check/YOUR_GITHUB_USERNAME
git switch main
git branch -d access-check/YOUR_GITHUB_USERNAME
```

| Team member | GitHub username | Invitation accepted | Own-account push verified | Date |
| --- | --- | --- | --- | --- |
| Teammate 1 | To fill in | Pending | Pending | — |
| Teammate 2 | To fill in | Pending | Pending | — |

Reference: [GitHub's collaborator invitation instructions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository).
