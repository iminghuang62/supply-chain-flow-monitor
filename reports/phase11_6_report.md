# Phase 11.6: plans, warmed timings, index space and write-cost notes

**Complete:** every tested design has actual plans, warmed samples, median/range, result checks and measured index-page space.

Timing protocol: 2 warmups; 7 measured rounds. Baselines run before/after candidate batches. Full execute/fetch latency includes local client transfer and decoding; hashing and EXPLAIN are outside timing.

Each trial JSON records build time and `mysql.innodb_index_stats` size pages multiplied by the configured page size. Clustered PRIMARY pages include row data; candidate secondary-index bytes are separately identified. Space is allocated B-tree pages, not a byte-perfect logical key estimate.

Additional indexes require entries on insert/delete and maintenance when indexed fields change, consume buffer-pool space and storage, and incur DDL build work. No write-throughput benchmark was performed: do not turn measured read improvements or build seconds into claimed insert/update speedups. The aggregate mart also carries refresh and storage costs. Existing key/constraint indexes remain protected even when an experimental design overlaps them.

## Stage 11.2
- baseline: candidate index bytes 0; measured build seconds {}.
- fact_pc: candidate index bytes 8,929,280; measured build seconds {"fact_pc": 0.41839520004577935}.
- mart_pc: candidate index bytes 1,589,248; measured build seconds {"mart_pc": 0.167871700017713}.
- fact_cpp: candidate index bytes 9,977,856; measured build seconds {"fact_cpp": 0.5066358000040054}.
- mart_pcp: candidate index bytes 1,589,248; measured build seconds {"mart_pcp": 0.08382659999188036}.
- fact_pcp: candidate index bytes 9,977,856; measured build seconds {"fact_pcp": 0.5688955999794416}.
- baseline_after: candidate index bytes 0; measured build seconds {}.
## Stage 11.3
- baseline: candidate index bytes 0; measured build seconds {}.
- absolute_only: candidate index bytes 131,072; measured build seconds {"anomaly_abs": 0.05650969996349886}.
- signed_only: candidate index bytes 131,072; measured build seconds {"anomaly_signed": 0.09870860003866255}.
- together_signed: candidate index bytes 1,982,464; measured build seconds {"mart_period": 0.08654499996919185, "forecast_version": 0.07040789996972308, "anomaly_signed": 0.05527519999304786}.
- together_absolute: candidate index bytes 1,982,464; measured build seconds {"mart_period": 0.10020599997369573, "forecast_version": 0.05826969997724518, "anomaly_abs": 0.0449320999905467}.
- month_only: candidate index bytes 1,589,248; measured build seconds {"mart_period": 0.10116389999166131}.
- version_only: candidate index bytes 262,144; measured build seconds {"forecast_version": 0.06628410000121221}.
- baseline_after: candidate index bytes 0; measured build seconds {}.
## Stage 11.4
- baseline: candidate index bytes 0; measured build seconds {}.
- fact_support: candidate index bytes 9,977,856; measured build seconds {"fact_pcp": 0.5274137000087649}.
- baseline_after: candidate index bytes 0; measured build seconds {}.
## Stage 11.5
- baseline: candidate index bytes 0; measured build seconds {}.
- period_first: candidate index bytes 12,107,776; measured build seconds {"fact_period": 0.4809691000264138}.
- port_first: candidate index bytes 12,107,776; measured build seconds {"fact_port_period": 0.5044690999784507}.
- baseline_after: candidate index bytes 0; measured build seconds {}.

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
