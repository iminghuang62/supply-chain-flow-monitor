# Phase 13 clean setup runbook

Use this order on a separate review database. The code clone alone cannot contain the large ignored data and MySQL dump; obtain the verified Phase 7 transfer archive and complete Phase 9 dump privately from the team. Do not copy anyone else's `.env`, API key or MySQL password. [Teammate setup](../TEAMMATE_SETUP.md) covers OS-specific Python and MySQL installation.

1. Clone `phase13/integration-reproducibility` from GitHub. Create a Python **3.13** virtual environment and install `requirements.txt`. This integration check used Python **3.13.7**.
2. Put `scfm-phase7-artifacts.tar.gz`, `scfm-phase7.sha256` and `supplychain_phase9.sql.gz` under the ignored `database/dumps/` directory. Verify the archive checksum and the dump's recorded SHA-256 before extracting. Reject archive members with absolute paths, `..`, links or device entries. Extract the archive from the project root. It supplies raw/processed data and Phase 6–7 evidence; it makes no API call.
3. Create an **empty, separate** database such as `supplychain_phase13_review` using your MySQL administrator account. Import the *complete* Phase 9 dump into it. The dump includes the tables and their data, so do not run the empty-schema setup script first. Grant your own project account only the privileges needed for this isolated check. Point a private ignored `.env` at that database. Keep the normal `supplychain` database intact.
4. Run the commands below from the project root. The one-batch rerun writes audit rows to the **review copy**, so run it after the read-only checks. The optional index comparison likewise belongs only on a disposable copy.

```bash
python -m pipeline.plan_extraction --check
python tests/smoke_test.py
python -m pipeline.reconcile_full_load
python -m pipeline.refresh_monthly_mart --verify-rerun
python -m queries.workload --model-version sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e
python -m unittest tests.test_dashboard_acceptance_local tests.test_dashboard_country_view tests.test_dashboard_model_views tests.test_dashboard_trends -v
python -m streamlit run dashboard/app.py --server.address=127.0.0.1
```

Use the same model version and filters when comparing dashboard rows with saved Q1/Q2/Q6/Q7 SQL. The saved queries must be run through `mysql.connector` with bound parameters, as described in [queries/README](../queries/README.md). The documented expected review snapshot has 325,287 facts, 25,200 summaries, 3,600 forecasts and 3,600 scored rows. Investigate a different snapshot before comparing results.

To check one repeat load on the isolated copy, run `python -m pipeline.load_full --batch-id 2019-01_2704_all_hs2 --execute`. Expect 259 accepted rows, 0 inserted facts, 259 unchanged facts, and 0 HTTP calls. The loader will add a new successful run, source, staging and quality audit evidence. Do not run this write check on your normal working database.

For the representative before/after plan check, use [the Phase 13 command](../experiments/phase13_plan_check.py) with the isolated database. First run `python -m experiments.phase13_plan_check baseline reports/phase13_evidence/baseline.json`. Add `p11_fact_pcp` from [the Phase 11 optional-index SQL](../database/phase11_supported_indexes.sql), run `ANALYZE TABLE trade_flows`, then run `python -m experiments.phase13_plan_check candidate reports/phase13_evidence/candidate.json`. Compare `returned_rows` and `result_sha256` before interpreting plan or timing changes. Drop the trial index afterward. On another server, record its own plans and timings rather than expecting the exact medians in the [integration report](phase13_integration_report.md).

The local tests and saved SQL do not replace the final two-person demo rehearsal. Confirm the final revision, snapshot, model version, screens and speaking order together, and keep any private transfer artifacts out of Git.
