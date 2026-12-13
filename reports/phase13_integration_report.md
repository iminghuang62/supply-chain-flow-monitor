# Phase 13 integration and reproducibility

**Technical result: PASS on an isolated MySQL 8.4.11 copy.** A clean GitHub clone of commit `31d52ab` installed the pinned dependencies under Python 3.13.7, restored the verified Phase 9 dump, reconciled the full Phase 6–7 evidence, ran all seven saved SQL queries, exercised the live dashboard, and repeated a representative index experiment and load. The two teammates still need to review the final demo path together before marking the team-review part of 13.4 complete.

| Planner step | Result | Evidence |
| --- | --- | --- |
| 13.1 Clean setup and restore | Pass | Fresh clone and virtual environment; private dump SHA-256 `1318c7262a28ea3d529fc9b52fe352bca4a632a2b6ff0784da56913fb42b6772`; restore to separate `supplychain_phase13_check`; smoke test passed. No Census request. |
| 13.2 Integrity and rerun | Pass | 1,260 sources and 325,287 exact facts reconciled; 25,200 mart rows unchanged on two refreshes; one approved 259-row batch produced 0 inserts and 259 unchanged facts. |
| 13.3 SQL, dashboard, plan | Pass | Q1–Q7 runner passed; nine dashboard fixture tests passed; live Q1/Q2 and Q6/Q7 displayed rows matched saved SQL; representative before/after plans and output hashes are saved below. |
| 13.4 Secrets, runbook, team review, release | Partial | Tracked-file and transfer-artifact pattern scan found no unresolved credential candidates; [runbook](phase13_integration_runbook.md) prepared; this branch records the tested candidate. Joint demo-path review remains for the two teammates. |

## Data and database checks

The verified Phase 7 transfer archive had 7,600 safe members and supplied the ignored raw responses, processed CSVs, Phase 6 evidence and Phase 7 progress logs. The Phase 9 dump was restored into a new database on a temporary server; the normal `supplychain` and `supplychain_phase9_review` databases were untouched. The clean clone's `.env` contained only temporary local test credentials and was ignored by Git.

`python -m pipeline.reconcile_full_load` checked the source inventory, exact staging rows, same-run quality links, every fact key/value/source reference, and the intentionally failed rollback run. It reported **325,287 raw = 325,287 accepted + 0 excluded + 0 rejected**, 325,287 staged rows, 13,860 quality results, and 325,287 facts. Separate read-only SQL found **0 duplicate business keys**, **0 orphan fact dimensions or source links**, **0 orphan forecasts**, **0 orphan anomalies**, and **0 quality results linked to a different source run**. There were **3,600 forecasts** and **3,600 scored anomalies** for model `sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e`.

`python -m pipeline.refresh_monthly_mart --verify-rerun` found **25,200** summaries, **0 inserted**, **0 updated**, and **25,200 unchanged** in each pass. Summary IDs and the full mart fingerprint stayed unchanged. After the query and plan checks, `python -m pipeline.load_full --batch-id 2019-01_2704_all_hs2 --execute` read the approved cached files, staged 259 rows, recorded 11 quality results, inserted **0** facts, recognized **259** unchanged facts, and made **0** HTTP calls. The fact count remained **325,287**. This bounded rerun adds explained audit and staging rows to the temporary copy; it does not assert that every historical run was repeated again.

## Saved SQL and dashboard

The Phase 10 runner passed Q1–Q7 against the same restored snapshot, using the explicit model version above. Q1's fact and mart results matched across all 25,200 groups; Q2–Q7 matched their independent references. The clean clone's nine local dashboard tests passed. A live Streamlit `AppTest` compared displayed Q1/Q2 data for port 2704, HS2 84, January 2025 with the saved SQL, then compared Q6's **18** December 2025 flagged rows and Q7's **20** ranked rows; the top-row fields and counts matched. The actual Streamlit server started on a temporary port and its localhost health endpoint returned `ok`. This was programmatic and health-endpoint verification, not a new human visual sign-off; the completed Phase 12.6 browser acceptance remains the human evidence.

## Repeated physical-design comparison

The representative fact-based Q1 trend used the same port, HS2 and 2019–2025 date predicates before and after adding `p11_fact_pcp` **only to the isolated copy**. Both stages returned **84 rows** with identical SHA-256 result hashes. Each had two warmups and seven execute-and-fetch samples on the temporary MySQL 8.4.11 server. The required-index median was **17.853 ms**; the trial-index median was **1.920 ms**. These numbers are a new local check, not a replacement for the frozen Phase 11 measurements on a different server.

The [required-index plan](phase13_evidence/baseline.json) looked up about **18,875** commodity facts using `fk_trade_commodity`, filtered to the selected port, and explicitly sorted 1,260 joined rows before grouping. The [trial plan](phase13_evidence/candidate.json) looked up about **15** facts per period across **84** loops using `p11_fact_pcp`; its saved tree had no corresponding explicit sort node. `ANALYZE TABLE` was run after creating the trial index. The index was dropped afterward. The equal result hash rules out a changed answer in this comparison; local warmed timing alone does not promise the same speedup on another machine.

The committed [plan-check command](../experiments/phase13_plan_check.py) records the parameters, samples, result hash and full `EXPLAIN ANALYZE` tree. The tracked [Phase 11 representative verifier](phase11_evidence/README.md) also passed: 12 cases, 84 measured timings and 18 evidence files. It verifies the representative subset, not the complete ignored experiment directory.

## Credential check and remaining human step

The branch's tracked and staged file scan covered 347 files, including this report and its new evidence. It found no non-placeholder `CENSUS_API_KEY` or `MYSQL_PASSWORD` assignment, private-key block, or GitHub/OpenAI token-shaped string. `.env` and `database/dumps/` were ignored. A pattern scan of the extracted Phase 7 transfer files and the decompressed Phase 9 SQL dump found no matching credential markers. This is a focused scan, not a guarantee against every possible secret format. No test credentials or dump bytes are committed.

**Pending team review:** both teammates should walk through the [demo draft](phase14_demo_draft.md) on the final branch, confirm the speaking order and assigned demo date, run Q1/Q2/Q6 live, point to the before/after plan evidence, and agree on the database snapshot and model version shown. Record that joint review before calling all of Phase 13 complete. The [runbook](phase13_integration_runbook.md) gives the repeatable setup order.
