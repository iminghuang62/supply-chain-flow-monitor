# Course demonstration draft

**Purpose:** Explain how the selected Census data becomes a trustworthy MySQL workload, then show what physical design changes do to real query plans and measured performance. This is a proposed **10-minute** script; adjust the timing to the course's actual limit. Assign speakers after both teammates review it.

**Course schedule:** The in-class demos are November 24 and December 1, 2026. Confirm the team's assigned date and any speaking-time limit. All required functionality must work before that demo.

**Current acceptance boundary:** Phase 12.6 is complete. Both teammates signed off on 2026-11-18 after local and Windows checks of the live dashboard, saved SQL, and nine dashboard tests. The Windows check used an updated checkout with a fresh Python environment; a separate clean-clone integration check remains part of Phase 13. See the [acceptance checklist](phase12_6_acceptance_checklist.md).

**Course fit:** The professor requires a **working database demonstration**, several meaningful queries actually run, an implemented schema with representative data and approximate size, and at least one before/after physical-design experiment. For this two-person team, we chose the **deeper MySQL analysis** route in place of a NoSQL component. Keep the live query and plan comparison in the presentation even if the time limit changes.

## Prepare the demo environment

1. Use a database snapshot that contains the same **325,287 trade facts**, **25,200 monthly summaries**, **3,600 forecasts**, and **3,600 anomaly-score rows** reported in [Phase 8](phase8_monthly_mart_report.md) and [Phase 9](phase9_final_report.md). The local Phase 9 review database has passed these count and foreign-key checks; the teammate's copy needs its own check.
   A read-only `information_schema` check on that restored review snapshot measured about **142.41 MiB** of allocated data and secondary-index space across 13 physical tables, including staging. Treat this as an approximate snapshot size, not an exact portable file size. Show a genuine Q1 database row alongside the counts during the schema segment.
2. Have the saved [Q1](../queries/01_monthly_trend.sql), [Q2](../queries/02_country_dependency.sql), [Q6](../queries/06_ranked_anomalies.sql), and [Q7](../queries/07_forecast_differences.sql) queries ready. Use the matching parameters and model version for any SQL-to-dashboard comparison.
3. Open the [Phase 11 comparison figure](phase11_evidence/comparison.png), the [time-series plan report](phase11_2_report.md), and the [anomaly plan report](phase11_3_report.md). The tracked [representative evidence](phase11_evidence/README.md) is enough to show original plans and timings; the complete run is a separate ignored transfer.
4. Start the dashboard against the matching database. On the project owner's Mac, the separate review copy is `supplychain_phase9_review`; pass it as a process variable so the private `.env` remains pointed at the normal database:

   ```bash
   MYSQL_DATABASE=supplychain_phase9_review .venv/bin/python -m streamlit run dashboard/app.py --server.port 8502
   ```

   If port 8502 is already in use by the review dashboard, open the existing `http://127.0.0.1:8502` tab instead of starting a second process. On a teammate's computer, use that computer's own database name and port.
5. Keep a screenshot of each dashboard view and the selected `EXPLAIN ANALYZE` plan as a fallback. Screenshots supplement the live database demonstration; they do not replace the saved SQL and measurement evidence.

## Proposed run of show

| Time | Screen and action | Suggested words | Evidence |
| --- | --- | --- | --- |
| 0:00–0:45 | Title and one architecture view | “We study monthly U.S. import value by port, HS2 commodity, and origin country. Our main database question is how to store this grain safely and make the queries our application needs run efficiently.” | [Scope](../config/frozen_scope_v1.json), [schema scripts](../database/Create/) |
| 0:45–1:40 | Frozen scope and pipeline | “We ranked candidates using 2019–2023 data, froze 15 ports, 20 HS2 groups, and 15 origins, and then extracted January 2019 through December 2025. We load only that fixed scope.” Show the flow from Census response to validated fact. | [Selection reports](port_selection_summary.md), [extraction report](phase5_extraction_report.md), [quality report](phase6_quality_report.md) |
| 1:40–2:35 | Schema, representative row, size, and one integrity rule | “One fact means one port, origin, HS2, and month. The unique business key prevents a duplicate. Dimension foreign keys, source-file lineage, exact USD and kg columns, and checks protect the data.” Show a live fact row, the final counts, the review snapshot's approximate 142.41 MiB allocation, and one monthly NULL/count check. | [Fact DDL](../database/Create/07_create_trade_flows.sql), [mart DDL](../database/Create/08_create_port_commodity_monthly.sql), [Phase 3 notes](../database/README.md) |
| 2:35–3:20 | Run saved SQL against live MySQL | “Seven saved queries answer trend, sourcing, decline, diversification, forecast, and anomaly questions. Here Q1 reads the mart, Q2 still needs country facts, and Q6 joins model scores to monthly summaries.” Run Q1, Q2, and Q6 with the prepared read-only command below; explain each question before showing output. | [Final query set](phase10_final_report.md), [query notes](../queries/README.md) |
| 3:20–5:55 | **Physical design comparison** | “For the port–HS2 fact trend, the required-index plan looked up a commodity and read many unrelated facts. A composite index starting with port and commodity narrowed the lookup. The validated monthly mart avoided repeated country aggregation.” Show the actual `EXPLAIN ANALYZE` nodes and medians below. Explain why the calendar `ORDER BY` can still need sorting after a join. | [11.2](phase11_2_report.md), [11.4](phase11_4_report.md), [figure](phase11_evidence/comparison.png) |
| 5:55–6:35 | Second physical-design case | “The anomaly query filters one month but ranks `ABS(score)` across joined tables. An ordinary composite index cannot span both tables, and the saved plan still sorts. The trial anomaly index helped filter flagged rows; its benefit is a measured local result.” | [11.3](phase11_3_report.md), [11.7 decisions](phase11_7_report.md) |
| 6:35–7:15 | Forecast as application data | “Our fixed-origin seasonal baseline uses only 2019–2024 observations to predict 2025, then stores an actual snapshot and signed residual for auditability. A flag is a review candidate, not a confirmed disruption.” | [Model specification](phase9_5_model_specification.md), [Phase 9 results](phase9_final_report.md) |
| 7:15–9:15 | Live Streamlit | Select port **2704**, HS2 **84**, and January 2025 for Q1/Q2. Point out USD versus separate kg charts and the selected-country denominator. Then select all ports and HS2 groups, full date range, the matching model version, and December 2025 anomaly month. Show Q6/Q7 rows and the snapshot/current-actual distinction. | [Dashboard](../dashboard/app.py), [acceptance checks](phase12_6_acceptance_checklist.md) |
| 9:15–10:00 | Limits and close | “The selected population is not all U.S. imports. Phase 11 timings are warmed local measurements on a frozen MySQL 26.7.0 laboratory copy; proposed optional indexes were retained only there. The model is a simple backtest without verified incident labels.” End with the reproducible code/evidence path. | [Scope coverage](country_selection_summary.md), [11.1 protocol](phase11_1_report.md), [9.12 review](phase9_12_review_report.md) |

## Spoken draft

**Opening and scope — Speaker A.** “Our project follows U.S. monthly imports through a database, from public Census responses to queries and a small dashboard. The central design choice is the grain: one port, one origin country, one two-digit commodity category, and one month. We selected high-value ports, commodities, and origins using 2019–2023 values, then froze those lists for every month from January 2019 through December 2025. This makes the later comparisons refer to the same selected population. It does not make our results national totals.”

**Data and schema — Speaker A.** “The selected download produced 325,287 detail records in 1,260 month–port batches. Every saved response has metadata and a checksum; validation reconciled each raw row to an accepted, excluded, or rejected outcome. The approved snapshot had 325,287 accepted rows and no unexplained difference. In MySQL, a unique four-part business key prevents repeated port–origin–HS2–month facts. Dimensions hold the codes and labels; source files and pipeline runs provide lineage. Values are exact USD amounts and weights are separate kilograms. A missing weight stays NULL, whereas a reported zero remains a real observation. The 25,200-row monthly mart sums country facts only after those facts are validated and can be checked group by group.”

**SQL workload and physical design — Speaker B.** “We saved seven application queries. Q1 asks for a monthly port–HS2 trend, Q2 for origin dependence, and Q6 for ranked model flags. We will run all three against this MySQL snapshot. For our two-person project, we chose deeper MySQL analysis rather than a separate NoSQL implementation. We tested the query workload on a frozen copy without changing the source database. Here is the Q1-style fact plan with only required indexes: it starts at the commodity index, reads many facts for other ports, and later sorts by calendar month. A trial composite index beginning with port and commodity narrows the lookup. The warmed median for the same fact result changes from 41.32 to 7.08 milliseconds. The equivalent validated mart query measured 2.10 milliseconds because its country aggregation was already performed. For a broad 25,200-row result, fact aggregation measured 3.252 seconds and the mart measured 0.416 seconds. The mart buys read speed at a refresh and storage cost.”

### Read-only live SQL command

This command uses the exact saved Q1, Q2, and Q6 SQL files through the dashboard's read-only query helper. It was checked against the restored review database. Change the database name and model version only if the teammate's verified snapshot differs. It prints a few representative fields rather than dumping large result tables or credentials.

```bash
MYSQL_DATABASE=supplychain_phase9_review .venv/bin/python - <<'PY'
from dashboard.data_access import run_saved_query

version = 'sn12-emp90-v1-bee9d892e6d8-ff51b427-7095761e'
checks = [
    ('Q1', dict(port_code='2704', hs2_code='84', start_ym=202501, end_ym=202501),
     ('period', 'import_value_usd')),
    ('Q2', dict(port_code='2704', hs2_code='84', start_ym=202501, end_ym=202501, row_limit=5),
     ('hs2_code', 'top_country_name', 'top_country_share_pct')),
    ('Q6', dict(port_code=None, hs2_code=None, selected_ym=202512,
                model_version=version, row_limit=5),
     ('period', 'port_code', 'hs2_code', 'direction', 'anomaly_score')),
]
for label, params, fields in checks:
    rows = run_saved_query(label, params)
    print(label, 'rows:', len(rows), 'first:',
          {field: rows[0][field] for field in fields} if rows else None)
PY
```

**Second plan and limits of indexing — Speaker B.** “The anomaly leaderboard is different: the month filter is on the monthly table but the score is on the anomaly table. We cannot create one ordinary composite index across both. Its requested order uses absolute score and joined tie-break fields, so the saved plan still has a Sort node even with the trial anomaly index. The index helps find flagged rows, and the first-pass March median fell from 11.56 to 2.68 milliseconds. A later control also changed join order without a new index, so we do not credit the entire change to the index. The final optional index combination was supported only in the isolated lab; the source database retains its original indexes.”

**Application and close — Speakers A and B.** “The forecast model gives the database another real workload. It repeats the same calendar month from the previous year to predict 2025, saves the model version, and keeps the actual value used when each score was created. A high or low score points to an observation worth reviewing; it is not proof of a disruption. In the live dashboard, we can choose Los Angeles port 2704, HS2 84, and January 2025 to see the value trend and the leading origin within our selected countries. Switching to all ports and commodities and choosing the model version shows the ranked Q6 and Q7 results. The dashboard reads saved SQL from MySQL. We can reproduce the code, schema, query examples and representative plans from the repository, while the large data snapshot and full experimental evidence are transferred separately.”

### Physical-design numbers to show, with their conditions

The figures below are **seven-run warmed execute-and-fetch medians** from the isolated Phase 11 experiment, not timings measured on the presenter's Mac or speed guarantees for another server. Keep each result paired with its query, filter, snapshot, and experiment stage.

| Same workload comparison | Required-index baseline | Alternative | What the plan shows |
| --- | ---: | ---: | --- |
| Port–HS2 fact trend, 84 returned months | **41.32 ms** | **7.08 ms** with fact `(port_id, commodity_id, period_id)` index | Baseline used the commodity index then filtered port; the trial index supported narrower lookups. [Plan details](phase11_2_report.md) |
| Same point trend, fact versus validated mart | **41.32 ms** from facts | **2.10 ms** from mart | Country aggregation is already materialized in 25,200 monthly rows. These are different physical sources with equivalent checked output. [Comparison](phase11_2_report.md) |
| Full-range 25,200-row aggregation | **3.252 s** from facts | **0.416 s** from mart | The mart avoids regrouping 325,287 country facts for each read. [Comparison](phase11_4_report.md) |
| March anomaly leaderboard, 19 returned flags | **11.56 ms** required-only first pass | **2.68 ms** with the isolated `anomaly_abs` index | The index helped find `is_anomaly=1` rows; the complete ranked order still required a sort. A later required-only control changed join order and measured **4.65 ms**, so the first-pass difference is not solely attributable to the index. [Plans](phase11_3_report.md) |

The tested final optional combination was `fact_pcp` plus `anomaly_abs` **in the lab copy**. The source database was not altered. The extra fact index occupied about **9.98 MB** of allocated pages and the anomaly index about **0.13 MB** in the recorded trial; neither figure measures write-throughput cost. [Index space and write notes](phase11_6_report.md), [retention decision](phase11_7_report.md).

## Live dashboard path

1. Show that the title loads and filters are populated from MySQL.
2. For **2704 / 84 / 2025-01**, Q1 shows **USD 5,494,955,403**, MoM **+37.34%**, YoY **+40.23%** in the verified snapshot. Q2 shows **China** as the leading origin with **48.20%** of that selected population's USD value. The weights use separate **kg** columns; containerized vessel overlaps vessel.
3. Choose the explicit model version recorded in the [Phase 12.6 checklist](phase12_6_acceptance_checklist.md). With all ports/HS2, anomaly month **2025-12**, and range **2019-01–2025-12**, Q6 shows 18 flagged rows and Q7 shows 20 ranked rows in the reviewed snapshot. Point to predicted USD, scored actual snapshot, current actual, residual/difference, and revision flag.
4. If the live snapshot differs, compare the exact version, date and port/HS2 filters with the saved SQL before quoting these figures. Do not improvise a causal explanation for a high or low flag.

## Roles and rehearsal checks

- **Speaker A — assign later:** source and scope, schema, pipeline, and one constraint.
- **Speaker B — assign later:** query workload, physical plans, index/mart tradeoff, and live dashboard. Both teammates should be able to explain the other's section.
- Rehearse the handoff between the Q1 SQL screen, the plan comparison, and the dashboard. Time the actual run and shorten the model segment first if needed; keep the plan interpretation and measurement conditions.
- Before the presentation, record the exact database snapshot, model version, evidence files, and speaker names here. The Phase 12.6 acceptance is complete; check that the backup screenshots show the same snapshot as the live database.

## Likely questions and short answers

| Question | Answer to prepare |
| --- | --- |
| Why are there fewer facts than the 378,000 possible combinations? | A combination without a Census detail row is **unobserved**, not a reported zero. The 325,287 accepted facts occupy 86.05% of the frozen key grid. [Quality review](phase6_quality_report.md) |
| Why use a monthly mart? | It keeps the country-level fact for Q2/Q5 but precomputes port–HS2–month sums for Q1/Q3/Q4 and modeling. Its 25,200 rows were reconciled against facts group by group. [Mart report](phase8_monthly_mart_report.md) |
| Did every index help? | No. Added mart prefixes duplicated its existing unique key; some country-query alternatives did not materially improve the workload. Retention used measured gains, regressions, actual index use in plans, and storage cost. [Conclusions](phase11_7_report.md) |
| Does `EXPLAIN ANALYZE` alone prove faster user experience? | No. It gives actual iterator rows, loops and timing. The experiment separately repeated warmed full execute-and-fetch timings and checked equivalent output. [Protocol](phase11_1_report.md) |
| Are flagged anomalies confirmed disruptions? | No. Scores are scaled residuals from a simple historical baseline. The team has no verified incident labels; flags require source and domain review. [Review](phase9_12_review_report.md) |
