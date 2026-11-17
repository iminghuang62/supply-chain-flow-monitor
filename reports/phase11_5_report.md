# Phase 11.5: fact-to-dimension joins and selectivity

**Complete:** warmed timings and EXPLAIN ANALYZE plans saved for every tested design.

| Design | Case | Returned rows | Median ms | Min ms | Max ms |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | all_full | 20 | 2523.362 | 2384.859 | 2888.127 |
| baseline | all_year | 20 | 488.770 | 434.788 | 586.945 |
| baseline | all_month | 20 | 142.605 | 133.529 | 215.341 |
| baseline | point_month | 20 | 8.330 | 7.212 | 13.188 |
| period_first | all_full | 20 | 2519.376 | 2267.551 | 2641.932 |
| period_first | all_year | 20 | 509.132 | 462.083 | 619.854 |
| period_first | all_month | 20 | 166.755 | 127.457 | 188.899 |
| period_first | point_month | 20 | 7.221 | 6.987 | 7.903 |
| port_first | all_full | 20 | 2533.672 | 2426.242 | 2630.253 |
| port_first | all_year | 20 | 482.978 | 451.001 | 502.578 |
| port_first | all_month | 20 | 140.901 | 130.373 | 183.471 |
| port_first | point_month | 20 | 10.685 | 7.608 | 12.761 |
| baseline_after | all_full | 20 | 2535.846 | 2374.573 | 2667.274 |
| baseline_after | all_year | 20 | 506.865 | 460.808 | 574.892 |
| baseline_after | all_month | 20 | 136.805 | 133.533 | 175.094 |
| baseline_after | point_month | 20 | 7.491 | 7.079 | 14.880 |

All seven samples, access/sort counters, row hashes, raw plans, index inventories, build seconds and per-index pages are in `reports/generated/phase11/runs/20261115T075455822399Z`.

The selected country-detail query is Q2. Broad seven-year, one-year, one-month, and one-port/one-month cases vary month and port selectivity without changing SQL. Period-first and port-first fact indexes are compared with required indexes. All origin-country and commodity dimension joins remain one-to-one. There is no country filter in this frozen query, so a country-filter-specific design is not invented or claimed tested.


## Observations from the saved measurements

Qualifying fact counts were calculated independently from the frozen snapshot, outside all timing intervals.

| Filter case | Qualifying facts | Fraction of facts | Baseline ms | Period-first ms | Port-first ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| all_full | 325,287 | 100.000% | 2523.36 | 2519.38 | 2533.67 |
| all_year | 46,619 | 14.332% | 488.77 | 509.13 | 482.98 |
| all_month | 3,769 | 1.159% | 142.61 | 166.76 | 140.90 |
| point_month | 275 | 0.085% | 8.33 | 7.22 | 10.68 |

The selected-port/month case can use the protected fact business key after resolving dimension IDs. Extra port-first or period-first composites are not automatically better: Q2 also groups by country/commodity and performs window ranking, materialization and sorting. Small dimension scans are not by themselves a performance defect. The measured filter reductions change work substantially even where the trial index is unused.

### baseline, selected port/month
```text
-> Single-row index lookup on f using uq_trade_business_key (port_id = '1', country_id = c.country_id, commodity_id = h.commodity_id, period_id = t.period_id)  (cost=0.25 rows=1) (actual time=0.00296..0.00298 rows=0.917 loops=300)
-> Sort: top_country_share_pct DESC, ranked.total_import_value_usd DESC, ranked.hs2_code, limit input to 20 row(s) per chunk  (cost=2.85..2.85 rows=0) (actual time=5.83..5.84 rows=20 loops=1)
```

### period_first, selected port/month
```text
-> Single-row index lookup on f using uq_trade_business_key (port_id = '1', country_id = c.country_id, commodity_id = h.commodity_id, period_id = t.period_id)  (cost=0.25 rows=1) (actual time=0.00317..0.00319 rows=0.917 loops=300)
-> Sort: top_country_share_pct DESC, ranked.total_import_value_usd DESC, ranked.hs2_code, limit input to 20 row(s) per chunk  (cost=2.85..2.85 rows=0) (actual time=5.96..5.96 rows=20 loops=1)
```

### port_first, selected port/month
```text
-> Single-row index lookup on f using uq_trade_business_key (port_id = '1', country_id = c.country_id, commodity_id = h.commodity_id, period_id = t.period_id)  (cost=0.25 rows=1) (actual time=0.00663..0.00668 rows=0.917 loops=300)
-> Sort: top_country_share_pct DESC, ranked.total_import_value_usd DESC, ranked.hs2_code, limit input to 20 row(s) per chunk  (cost=2.85..2.85 rows=0) (actual time=10..10 rows=20 loops=1)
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
