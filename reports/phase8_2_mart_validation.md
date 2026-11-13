# Phase 8.2 monthly mart validation

Status: **PASS**

Checked at UTC: 2026-11-12T23:57:25.412232+00:00

All checks used one consistent, read-only database snapshot. No database rows were changed.

| Check | Expected | Observed |
| --- | ---: | ---: |
| trade_fact_rows | 325,287 | 325287 |
| monthly_rows | 25,200 | 25200 |
| observed_fact_groups | 25,200 | 25200 |
| missing_summary_rows | 0 | 0 |
| mismatched_summary_rows | 0 | 0 |
| extra_summary_rows | 0 | 0 |
| duplicate_summary_groups | 0 | 0 |
| frozen_ports | 15 | 15 |
| frozen_commodities | 20 | 20 |
| frozen_months | 84 | 84 |
| expected_groups | 25,200 | 25200 |
| uncovered_groups | 0 | 0 |

Every observed port-commodity-month group was compared on USD import value, each separate kg weight, distinct observed countries and each non-NULL weight count. NULL-safe comparisons distinguish missing weights from reported zeros. Coverage was checked against the frozen 15 ports, 20 HS2 commodities and 84 months without inserting missing groups.

This validates the initial build. Transactional refresh and rerun tests (8.3) remain outstanding.
