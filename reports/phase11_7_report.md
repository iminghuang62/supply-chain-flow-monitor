# Phase 11.7: physical-design conclusions and retained indexes

**Complete:** optional indexes are retained only in the isolated laboratory copy when the prespecified measured-workload rule supports them.

| Stage | Candidate | Material gains | Material regressions | Required-prefix duplicate | Supported |
| --- | --- | --- | --- | --- | --- |
| 2 | fact_pc | facts_point, facts_port_year | - | - | True |
| 2 | mart_pc | - | facts_point | mart_pc | False |
| 2 | fact_cpp | facts_point, facts_port_year | facts_commodity | - | False |
| 2 | mart_pcp | facts_point | - | mart_pcp | False |
| 2 | fact_pcp | facts_point, facts_port_year | - | - | True |
| 3 | absolute_only | anomaly_march, anomaly_april, anomaly_december | - | - | True |
| 3 | signed_only | anomaly_march, anomaly_april, anomaly_december | - | - | True |
| 3 | together_signed | anomaly_march, anomaly_april, anomaly_december | - | - | False |
| 3 | together_absolute | anomaly_march, anomaly_april, anomaly_december | - | - | False |
| 3 | month_only | anomaly_march, anomaly_april, anomaly_december | - | - | False |
| 3 | version_only | anomaly_march, anomaly_april, anomaly_december | - | - | False |
| 4 | fact_support | facts_point_full, facts_all_year, facts_all_full | - | - | True |
| 5 | period_first | - | all_month | - | False |
| 5 | port_first | - | point_month | - | False |

Retained optional index keys: `['fact_pcp', 'anomaly_abs']`. Combined-design regression cases: `[]`. If the supported combination regresses, the lab reverts to required indexes only; isolated wins are not silently treated as a validated combined design.

Plan attribution is checked conservatively in addition to the unchanged 15%/1ms rule: every candidate retained from a design must actually appear in a material-gain plan. This safeguard was added after the required-only anomaly controls showed a join-order change with no index change. A speed change without use of the trial index is not enough to attribute a benefit to that index. Original measurements and before/after plans remain retained.

The mart already supplies the port/commodity/period key, so extra two-/three-column mart-prefix indexes are redundant. Facts have country_id inside their unique business key, which can prevent direct use of later commodity/period columns for a port-HS2 restriction. Column order can matter for commodity-only versus port-only selection. Calendar ordering is on the joined year/month, not assumed from surrogate period IDs.

The anomaly leaderboard filters month on the mart and sorts absolute score on a different table. No ordinary index spans both. A signed-score index differs from the ABS(score) expression; even an expression index cannot necessarily satisfy cross-table tie ordering. The tested monthly/model/anomaly designs are evaluated both separately and together, with the optimizer free to choose the required indexes instead.

Aggregation and join conclusions must be read with the per-case medians and actual plans. A new index that is unused, duplicates an existing access path, or helps a low-selectivity filter little can leave latency unchanged. Selectivity changes rows flowing into joins and aggregation, but small dimension scans, sorting and end-to-end client overhead can dominate after filtering improves.

These are local warmed repeated measurements on one fixed copy/version/settings profile, not universal production guarantees. Seven samples and before/after controls reveal some variability; optimizer estimates and refreshed sampled statistics can also vary. No threshold is tuned after looking at results. No source index is installed or dropped by this experiment.

See the saved plan files and per-query actual rows/loops and session access/sort counters for evidence; the summary does not infer a particular access path merely from the presence of an index. All data checksums and all protected index definitions passed after experimentation.

## Observations from the saved measurements

Plan-attributed candidate designs passing their individual tests: `[(2, 'fact_pc'), (2, 'fact_pcp'), (3, 'absolute_only'), (3, 'signed_only'), (4, 'fact_support')]`.
Final optional indexes after the combined workload check: `['fact_pcp', 'anomaly_abs']`.
Combined regression cases: `[]`.

The source database retains its original required indexes and data. Trial successes and final retained choices are distinct: an isolated improvement is not sufficient when the combined workload regresses. Before/after controls and all original plans remain available, including the earlier combination that failed validation. No source production index was installed by this experiment.

### Paired follow-up control and supported combination

| Case | Required control ms | Combined candidate ms | Difference ms (positive improves) |
| --- | ---: | ---: | ---: |
| s2_facts_point | 75.155 | 9.950 | 65.205 |
| s2_facts_commodity | 246.873 | 248.007 | -1.134 |
| s2_facts_port_year | 180.415 | 53.071 | 127.344 |
| s2_mart_point | 3.766 | 3.985 | -0.218 |
| s3_anomaly_march | 7.180 | 6.431 | 0.748 |
| s3_anomaly_april | 6.952 | 5.990 | 0.962 |
| s3_anomaly_december | 7.071 | 6.412 | 0.658 |
| s4_facts_point_full | 80.925 | 10.005 | 70.920 |
| s4_mart_point_full | 3.851 | 3.953 | -0.102 |
| s4_facts_all_year | 2602.364 | 838.572 | 1763.792 |
| s4_mart_all_year | 131.446 | 122.678 | 8.768 |
| s4_facts_all_full | 7563.346 | 5894.057 | 1669.289 |
| s4_mart_all_full | 922.894 | 903.083 | 19.810 |
| s5_all_full | 5877.957 | 5911.241 | -33.284 |
| s5_all_year | 1149.785 | 1156.859 | -7.074 |
| s5_all_month | 402.337 | 382.706 | 19.631 |
| s5_point_month | 17.672 | 18.043 | -0.371 |

The follow-up control was slower than the original pass across several cases. Keep each candidate paired with its own pass's control; do not mix absolute timings across passes. Anomaly gains were smaller in the follow-up than in the isolated first-pass trials and are not a universal speed guarantee. The retained lab combination satisfies the stated no-material-regression check; production adoption still needs validation under its actual load.

## Shared evidence and verification

`reports/generated/phase11/` is ignored by Git. A clone includes the
[representative evidence](phase11_evidence/README.md): 12 original plans and
84 recorded timings, with environment details and a frozen snapshot manifest.

Repository-only verification (Python standard library; no MySQL or `.env`):

```powershell
py experiments/verify_phase11_delivery.py --representative
```

For complete evidence, obtain the entire `reports/generated/phase11/` folder
privately and place it at the same path in the checkout. Keep both run
subdirectories and the snapshots; the later run does not replace the first.
Then install the project dependencies and run:

```powershell
py -m experiments.verify_physical_design
```

This checks recorded plans, timing summaries and result equivalence without
starting MySQL. It does not re-execute SQL or reproduce identical timings.
See the representative README for original-snapshot rerun instructions.
Do not run `freeze` to verify the old snapshot: it creates a new snapshot.
