# Phase 11.4: facts, supporting index and validated mart

**Complete:** warmed timings and EXPLAIN ANALYZE plans saved for every tested design.

| Design | Case | Returned rows | Median ms | Min ms | Max ms |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | facts_point_full | 84 | 43.110 | 32.595 | 45.359 |
| baseline | mart_point_full | 84 | 1.845 | 1.682 | 2.745 |
| baseline | facts_all_year | 3600 | 1374.901 | 1300.173 | 1413.749 |
| baseline | mart_all_year | 3600 | 57.851 | 47.928 | 91.013 |
| baseline | facts_all_full | 25200 | 3251.624 | 2894.972 | 3564.530 |
| baseline | mart_all_full | 25200 | 416.215 | 371.955 | 436.147 |
| fact_support | facts_point_full | 84 | 4.135 | 3.816 | 5.830 |
| fact_support | mart_point_full | 84 | 1.760 | 1.599 | 4.893 |
| fact_support | facts_all_year | 3600 | 348.328 | 322.353 | 357.147 |
| fact_support | mart_all_year | 3600 | 59.351 | 46.364 | 67.934 |
| fact_support | facts_all_full | 25200 | 2697.693 | 2598.452 | 2816.936 |
| fact_support | mart_all_full | 25200 | 407.144 | 354.440 | 429.446 |
| baseline_after | facts_point_full | 84 | 35.490 | 31.453 | 60.410 |
| baseline_after | mart_point_full | 84 | 2.084 | 1.724 | 3.364 |
| baseline_after | facts_all_year | 3600 | 1305.808 | 1212.235 | 1337.729 |
| baseline_after | mart_all_year | 3600 | 51.807 | 46.386 | 117.764 |
| baseline_after | facts_all_full | 25200 | 3210.561 | 3076.998 | 3314.676 |
| baseline_after | mart_all_full | 25200 | 376.007 | 359.135 | 414.066 |

All seven samples, access/sort counters, row hashes, raw plans, index inventories, build seconds and per-index pages are in `reports/generated/phase11/runs/20261115T075455822399Z`.

The exact saved Q1 fact draft is compared with required indexes, the fact (port_id,commodity_id,period_id) supporting index, and the saved Q1 mart query. All sources must return identical ordered contents for each filter case; no query rewrite or row-limit change is permitted. Aggregation moves repeated country-level summation into the validated monthly mart, trading refresh/storage work for query-time work.


## Observations from the saved measurements

| Design | Case | Fact median ms | Mart median ms | Fact/mart latency ratio |
| --- | --- | ---: | ---: | ---: |
| baseline | point_full | 43.11 | 1.85 | 23.36 |
| baseline | all_year | 1374.90 | 57.85 | 23.77 |
| baseline | all_full | 3251.62 | 416.22 | 7.81 |
| fact_support | point_full | 4.13 | 1.76 | 2.35 |
| fact_support | all_year | 348.33 | 59.35 | 5.87 |
| fact_support | all_full | 2697.69 | 407.14 | 6.63 |
| baseline_after | point_full | 35.49 | 2.08 | 17.03 |
| baseline_after | all_year | 1305.81 | 51.81 | 25.21 |
| baseline_after | all_full | 3210.56 | 376.01 | 8.54 |

The broad comparison reads a frozen population of 325,287 facts versus 25,200 preaggregated summaries. All output hashes match. The mart avoids repeated country summation and works on a smaller input, at the separate cost of storing and refreshing summaries. Client transfer/decoding still matters when returning 25,200 labeled rows; EXPLAIN instrumented server time is not interchangeable with end-to-end medians.

### baseline, facts_all_full
```text
-> Index lookup on f using uq_trade_business_key (port_id = p.port_id)  (cost=1717 rows=23102) (actual time=3.48..45.2 rows=21686 loops=15)
-> Sort: p.port_code, h.hs2_code, t.report_year, t.report_month  (actual time=3645..3658 rows=25200 loops=1)
```

### fact_support, facts_all_full
```text
-> Index lookup on f using p11_fact_pcp (port_id = p.port_id, commodity_id = h.commodity_id, period_id = t.period_id)  (cost=3.27 rows=13.1) (actual time=0.0255..0.0281 rows=12.9 loops=25200)
-> Sort: p.port_code, h.hs2_code, t.report_year, t.report_month  (actual time=2626..2639 rows=25200 loops=1)
```

### baseline, mart_all_full
```text
-> Single-row index lookup on m using uq_monthly_business_key (port_id = p.port_id, commodity_id = h.commodity_id, period_id = t.period_id)  (cost=0.25 rows=1) (actual time=0.00339..0.00342 rows=1 loops=25200)
-> Sort: p.port_code, h.hs2_code, t.report_year, t.report_month  (actual time=178..191 rows=25200 loops=1)
```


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
