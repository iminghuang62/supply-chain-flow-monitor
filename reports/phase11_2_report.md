# Phase 11.2: time-series indexes and column order

**Complete:** warmed timings and EXPLAIN ANALYZE plans saved for every tested design.

| Design | Case | Returned rows | Median ms | Min ms | Max ms |
| --- | --- | ---: | ---: | ---: | ---: |
| baseline | facts_point | 84 | 41.322 | 30.087 | 48.145 |
| baseline | facts_commodity | 1260 | 118.305 | 102.053 | 156.649 |
| baseline | facts_port_year | 240 | 81.638 | 72.130 | 106.386 |
| baseline | mart_point | 84 | 2.102 | 1.637 | 3.219 |
| fact_pc | facts_point | 84 | 5.714 | 4.892 | 7.186 |
| fact_pc | facts_commodity | 1260 | 116.617 | 94.009 | 140.074 |
| fact_pc | facts_port_year | 240 | 62.732 | 53.904 | 80.460 |
| fact_pc | mart_point | 84 | 2.043 | 1.744 | 3.313 |
| mart_pc | facts_point | 84 | 46.644 | 33.171 | 51.422 |
| mart_pc | facts_commodity | 1260 | 113.329 | 94.276 | 120.551 |
| mart_pc | facts_port_year | 240 | 89.682 | 74.413 | 122.278 |
| mart_pc | mart_point | 84 | 1.988 | 1.553 | 3.027 |
| fact_cpp | facts_point | 84 | 4.829 | 3.947 | 6.883 |
| fact_cpp | facts_commodity | 1260 | 140.110 | 94.186 | 145.078 |
| fact_cpp | facts_port_year | 240 | 22.635 | 19.602 | 33.423 |
| fact_cpp | mart_point | 84 | 1.769 | 1.547 | 2.959 |
| mart_pcp | facts_point | 84 | 33.750 | 30.479 | 46.127 |
| mart_pcp | facts_commodity | 1260 | 105.501 | 90.414 | 144.842 |
| mart_pcp | facts_port_year | 240 | 81.523 | 71.121 | 90.879 |
| mart_pcp | mart_point | 84 | 1.894 | 1.609 | 2.936 |
| fact_pcp | facts_point | 84 | 7.078 | 5.633 | 7.737 |
| fact_pcp | facts_commodity | 1260 | 108.567 | 90.814 | 119.551 |
| fact_pcp | facts_port_year | 240 | 33.582 | 20.498 | 37.158 |
| fact_pcp | mart_point | 84 | 2.676 | 1.615 | 3.551 |
| baseline_after | facts_point | 84 | 39.599 | 33.679 | 54.492 |
| baseline_after | facts_commodity | 1260 | 116.359 | 106.180 | 170.849 |
| baseline_after | facts_port_year | 240 | 91.622 | 83.604 | 97.891 |
| baseline_after | mart_point | 84 | 2.461 | 1.688 | 4.699 |

All seven samples, access/sort counters, row hashes, raw plans, index inventories, build seconds and per-index pages are in `reports/generated/phase11/runs/20261115T075455822399Z`.

The selected mart query already has UNIQUE(port_id,commodity_id,period_id). Its two-column and three-column trial indexes duplicate protected key prefixes. The fact draft is also tested: its required unique key has country_id between port_id and commodity_id. A commodity-first alternative is justified by commodity-only filtering; a port-first design is justified by port-only filtering. period_id is a surrogate, so its index order is not assumed to satisfy ORDER BY calendar year/month across the dimension join. Inspect the saved sort nodes.


## Observations from the saved measurements

The following numbers are measured warmed execute-and-fetch medians; plan excerpts are separate instrumented executions.

### baseline: 41.32 ms for the port-HS2 fact trend
```text
-> Index lookup on f using fk_trade_commodity (commodity_id = '14')  (cost=2067 rows=34708) (actual time=7.36..42.7 rows=18875 loops=1)
-> Sort: t.report_year, t.report_month  (actual time=46.7..46.8 rows=1260 loops=1)
```

### fact_pc: 5.71 ms for the port-HS2 fact trend
```text
-> Index lookup on f using p11_fact_pc (port_id = '1', commodity_id = '14')  (cost=441 rows=1260) (actual time=0.182..2.01 rows=1260 loops=1)
-> Sort: t.report_year, t.report_month  (actual time=3.79..3.98 rows=1260 loops=1)
```

### fact_pcp: 7.08 ms for the port-HS2 fact trend
```text
-> Index lookup on f using p11_fact_pcp (port_id = '1', commodity_id = '14', period_id = t.period_id)  (cost=3.35 rows=13.3) (actual time=0.0284..0.0309 rows=15 loops=84)
```

### fact_cpp: 4.83 ms for the port-HS2 fact trend
```text
-> Index lookup on f using p11_fact_cpp (commodity_id = '14', port_id = '1', period_id = t.period_id)  (cost=3.15 rows=12.6) (actual time=0.0234..0.0276 rows=15 loops=84)
```

### baseline_after: 39.60 ms for the port-HS2 fact trend
```text
-> Index lookup on f using fk_trade_commodity (commodity_id = '14')  (cost=2067 rows=34708) (actual time=4.45..32.2 rows=18875 loops=1)
-> Sort: t.report_year, t.report_month  (actual time=36.2..36.4 rows=1260 loops=1)
```

The required-only plan reads the commodity index then filters port. The port/commodity candidates reduce unrelated fact reads. The three-column candidate can drive from ordered time periods and seek port, commodity and period together, whereas the two-column candidate still joins calendar rows for the selected facts. The actual saved loops and sort nodes, rather than index names alone, establish these differences.

Commodity-only median: required 118.30 ms, commodity-first alternative 140.11 ms. A column-order alternative can improve one case and regress another; the retention rule checks both. Added mart prefixes duplicate the protected unique key and are rejected even if small timing variations appear.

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
