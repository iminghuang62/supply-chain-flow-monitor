# Phase 10.8: query notes and sample validation

**Complete: notes and checks were recorded as each query was written.**

| Candidate | Required notes | Checked evidence |
| --- | --- | --- |
| Q1 | Question, bound parameters, sources, joins, filters, monthly grain, sort, USD/kg units, missing/zero rules | Full fact/mart comparison and selected example |
| Q2 | All eight structured note fields plus bound parameters | [Checked examples](phase10_2_query_results.json) and independent calculation |
| Q3 | All eight structured note fields plus bound parameters | [Checked examples](phase10_3_query_results.json) and independent calculation |
| Q4 | All eight structured note fields plus bound parameters | [Checked examples](phase10_4_query_results.json) and independent calculation |
| Q5 | All eight structured note fields plus bound parameters | [Checked examples](phase10_5_query_results.json) and independent calculation |
| Q6 | All eight structured note fields plus bound parameters | [Checked examples](phase10_6_query_results.json) and independent calculation |
| Q7 | All eight structured note fields plus bound parameters | [Checked examples](phase10_7_query_results.json) and independent calculation |

The saved SQL headers and per-query reports state exact semantics. Ten disposable-MySQL tests passed, covering absent months, reported zeros, all-NULL weights, undefined denominators, valid -100% declines, calendar streak gaps, diversification, model-version filtering, signed-score ordering, revised actuals and unscored forecasts.

Validation drafts are not extra workload questions. Every ranked output has deterministic ties and an explicit limit. Project data was read only.

[Test output](phase10_query_test_results.json). Final selection follows in 10.9.
