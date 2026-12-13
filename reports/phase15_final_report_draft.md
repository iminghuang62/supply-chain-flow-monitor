# Supply Chain Flow Monitor: Database Design and Query Performance

**Draft for the course report.** Replace the bracketed team/course details, confirm the final database-size measurement, verify and render the required ER diagram in the submitted format, and apply the course's citation/format rules before submission. Phase 12.6 has both teammates' sign-offs. The measured results below belong to the documented snapshots and machines; they should not be presented as universal performance claims.

**Team:** [names and contributions to confirm]  
**Course:** [course and section]  
**Repository revision and data snapshot:** [final commit/tag and approved snapshot ID]  
**Shareable Google Drive folder:** [add the course submission link after uploading code and reproducibility materials]  
**Report date:** [date]

**Course deadline:** December 10, 2026 at 11:59 PM. Confirm the required submission format and replace the draft placeholders before uploading.

## Abstract

The Supply Chain Flow Monitor is a local MySQL application for analyzing a fixed subset of U.S. monthly imports by port, origin country, and two-digit Harmonized System (HS2) commodity group. We selected 15 ports, 20 commodity groups, and 15 origins using 2019–2023 Census import values, then held those lists fixed across January 2019–December 2025. The completed extraction contains 325,287 detailed records in 1,260 month–port batches. Quality checks accepted all 325,287 rows for the approved snapshot; the MySQL fact table contains one record per observed port–country–HS2–month business key. A reconciled monthly mart has 25,200 port–HS2–month rows and supports seven saved application queries.

The main database contribution is a measured comparison of required indexes, composite-index alternatives, and preaggregation using actual `EXPLAIN ANALYZE` plans and repeated query timings on a frozen copy. In the isolated Phase 11 experiment, the port–HS2 fact trend's warmed median fell from 41.32 ms with required indexes to 7.08 ms with a supporting composite fact index; its equivalent mart query measured 2.10 ms. Results vary by filter and workload, and extra indexes consume storage and maintenance work. A seasonal forecasting baseline and a Streamlit interface demonstrate how the database supports analysis. Both teammates completed Phase 12.6 dashboard acceptance on 2026-11-18.

## 1. Questions and scope

The project asks how monthly import value changes for a selected port and commodity, which origins dominate its observed sourcing, where year-over-year declines persist, and which 2025 observations differ from a simple historical expectation. The database must answer these questions at both country-detail and monthly-summary grain. The application uses seven saved SQL queries, Q1–Q7, rather than an unrestricted API or an ad hoc spreadsheet. The database design and physical query plans are the primary subject of this report; forecasting provides a concrete downstream workload. This two-person team chose the course's **deeper MySQL physical-design analysis** option instead of implementing a NoSQL component. The Phase 11 experiments compare several index designs, column orders, selectivities, joins, sorting plans, and a preaggregated mart on the same workload. [Final query set](phase10_final_report.md), [physical-design evidence](phase11_final_report.md).

The data source is the public Census International Trade `imports/porths` API. Its [variable catalog](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html) identifies `GEN_VAL_MO` as monthly general import value and `COMM_LVL=HS2` as two-digit commodity totals. Census [defines general imports](https://www.census.gov/foreign-trade/reference/definitions/index.html) as physical merchandise arrivals that may enter consumption channels, warehouses, or foreign-trade zones. These are aggregate statistical records, not shipment-level transactions.

We chose the scope using cumulative 2019–2023 `GEN_VAL_MO`, before the 2024–2025 analysis window:

| Selection | Rule and denominator | 2019–2023 value coverage |
| --- | --- | ---: |
| 15 ports | Highest-value ports across all commodities and origins, divided by all candidate-port value | **59.06%** |
| 20 HS2 groups | Highest-value groups within the selected ports, divided by all-commodity value in those ports | **83.23%** |
| 15 origins | Highest-value individual origins within the selected ports and HS2 groups, divided by all-origin value in that restricted population | **80.40%** |

These percentages have different denominators and must not be described as one national coverage percentage. Coverage also varies by individual port–commodity cell. Frozen configuration prevents the list of included members from changing between months, which would otherwise confound trends. The final scope has 84 months, 15 ports, 20 HS2 groups, and 15 origins. [Port selection](port_selection_summary.md), [HS2 selection](hs2_selection_summary.md), [country selection](country_selection_summary.md), [frozen scope](../config/frozen_scope_v1.json).

## 2. Acquisition, units, and quality

The extractor sent detailed HS2 requests for each of 84 months and 15 ports: **1,260 month–port batches**. Each request selected the frozen HS2 and origin codes and required `SUMMARY_LVL=DET` and `COMM_LVL=HS2`. A successful full run used 1,251 new API responses and nine verified caches, producing 325,287 raw and processed detail records. It saved one raw JSON, metadata JSON, and processed CSV per batch, for 3,780 files. A cached rerun made zero HTTP requests and preserved the dataset fingerprint. The downloaded files are ignored by Git and transferred separately with their manifest and checksums. [Extraction report](phase5_extraction_report.md).

The four stored monthly measures are general import value in **USD** and separate vessel, air, and containerized-vessel shipping weights in **kg**. They are parsed as exact nonnegative whole numbers; USD is never added to kg. Containerized vessel weight overlaps vessel weight, so summing the two would double-count part of the same traffic. Missing optional weights remain SQL `NULL`; a reported zero stays zero. Missing required import value or invalid identifiers would be rejected rather than converted to zero. The source field meanings and exact storage rules are in the [data dictionary](../DATA_DICTIONARY.md) and the Census [variable catalog](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html).

Quality processing checked required fields, reporting levels, codes, numeric bounds, scope membership, duplicate business keys, and agreement between raw JSON and saved CSV. It assigned one final outcome to each raw row. For the approved snapshot, **325,287 raw = 325,287 accepted + 0 excluded + 0 rejected**; 13,860 recorded rule results passed with no warning or failed result. There were 325,287 observed keys out of 378,000 possible frozen combinations, or **86.05% occupancy**. The other 52,713 combinations are missing observations, not source-reported zeros. This occupancy figure is distinct from the value-coverage figures above. [Phase 6 quality review](phase6_quality_report.md).

The Phase 7 loader registered source-file lineage, staged approved records, inserted or recognized existing dimensions and facts, and wrote quality evidence in transactions. The completed load had **323,053 new facts** and **2,234 unchanged pilot facts**, producing **325,287 unique facts**. A repeat verified unchanged fact values and explained audit records. The Phase 7 report records 1,260 approved source batches, 325,287 staged rows, and 13,860 linked quality results. It also distinguishes an intentionally failed rollback test from successful runs. [Full-load report](phase7_5_full_load_report.md). The later mart and model rows were created in Phases 8–9, so Phase 7's 135.06 MiB allocated-space estimate is **not a final database-size measurement**. A read-only `information_schema.tables` check of the restored Phase 9 review snapshot on 2026-11-17 measured **75.58 MiB** of allocated table data (including clustered indexes) and **66.83 MiB** of secondary indexes, or **142.41 MiB** across its 13 tables including operational staging. These are allocated-space estimates; `TABLE_ROWS` from `information_schema` is approximate and was not used for the exact row counts above. Confirm the size again on the frozen submission snapshot.

## 3. Logical schema and integrity

The project has 12 permanent conceptual tables. `ports`, `countries`, `commodities`, and `time_periods` identify each fact dimension. `trade_flows` contains country-detail monthly measures, while `port_commodity_monthly` is a derived summary table. `pipeline_runs` and `source_files` record acquisition/loading provenance; `data_quality_results` and `rejected_records` preserve audit outcomes. `flow_forecasts` and `flow_anomalies` store versioned model outputs. `stage_trade_flows` is an operational staging table outside the 12-table conceptual count. The [CREATE scripts](../database/Create/) and [database guide](../database/README.md) define the authoritative schema.

The fact grain is one **port × origin country × HS2 × month**. Its surrogate `flow_id` is the primary key, while `UNIQUE(port_id, country_id, commodity_id, period_id)` enforces the business grain. The four dimension foreign keys prevent orphan detail rows; `source_file_id` links each fact to its saved input. The mart has one **port × HS2 × month** row, enforced by `UNIQUE(port_id, commodity_id, period_id)`. Forecasts use `UNIQUE(summary_id, model_version)` and anomalies use a unique forecast reference. The same-run composite foreign key in quality results prevents a quality result from referring to a source file from another run. [Fact DDL](../database/Create/07_create_trade_flows.sql), [mart DDL](../database/Create/08_create_port_commodity_monthly.sql), [quality DDL](../database/Create/11_create_data_quality_results.sql).

```mermaid
erDiagram
    PIPELINE_RUNS ||--o{ SOURCE_FILES : registers
    PIPELINE_RUNS ||--o{ DATA_QUALITY_RESULTS : records
    SOURCE_FILES ||--o{ TRADE_FLOWS : supplies
    SOURCE_FILES ||--o{ REJECTED_RECORDS : documents
    SOURCE_FILES o|--o{ DATA_QUALITY_RESULTS : scopes
    PORTS ||--o{ TRADE_FLOWS : identifies
    COUNTRIES ||--o{ TRADE_FLOWS : identifies
    COMMODITIES ||--o{ TRADE_FLOWS : identifies
    TIME_PERIODS ||--o{ TRADE_FLOWS : identifies
    PORTS ||--o{ PORT_COMMODITY_MONTHLY : groups
    COMMODITIES ||--o{ PORT_COMMODITY_MONTHLY : groups
    TIME_PERIODS ||--o{ PORT_COMMODITY_MONTHLY : groups
    PORT_COMMODITY_MONTHLY ||--o{ FLOW_FORECASTS : predicts
    FLOW_FORECASTS ||--o| FLOW_ANOMALIES : scores
```

*Draft relationship diagram. The monthly mart is derived by grouping facts on shared port, commodity and period keys; it has no direct fact foreign key. The quality-result source reference is optional for run-wide checks. Review the final ER figure against the CREATE scripts before submission.*

Separating labels into dimensions means port names and HS2 descriptions are stored once instead of repeated with every country-month measure. At the fact grain, the measure columns depend on the entire natural business key. The source run/file tables separate provenance from measurements. This gives the core fact representation atomic columns and avoids partial-key label dependencies, consistent with the project's 1NF/2NF design goal. The mart intentionally stores preaggregated values for query speed and is checked against the facts rather than treated as independent source data. The diagram is a working draft; confirm its cardinalities and the functional dependencies against the final DDL before submission.

The schema also checks nonnegative values, valid calendar months, paired forecast bounds, anomaly direction versus residual sign, and consistency between each monthly weight total's `NULL` status and its observation count. A reported zero weight must still have an observed count; an entirely missing weight is `NULL` with count zero. Writing connections set UTC, and audit defaults use UTC expressions. These guards complement the pipeline's validation; they do not establish that every Census observation is factually correct. [Integrity rules](../database/README.md).

## 4. Monthly mart and application SQL

The mart groups the 325,287 country facts into **25,200 observed port–HS2–month summaries**. It sums general import value and each weight separately, and counts observed countries and non-NULL weights. All 15 × 20 × 84 port–HS2–month groups happen to be observed in this snapshot; the build does not manufacture zero rows for absent groups. A read-only group-by-group check found no incorrect, missing, extra, or duplicate summaries. A refresh test preserved summary IDs for unchanged or revised groups, important because forecasts reference those IDs. [Mart report](phase8_monthly_mart_report.md).

| Query | Application question | Main source and database operation |
| --- | --- | --- |
| [Q1](../queries/01_monthly_trend.sql) | How did one port–HS2 series change by month? | Mart, dimension joins, calendar ordering and MoM/YoY comparisons |
| [Q2](../queries/02_country_dependency.sql) | Which origin dominates selected commodities? | Country facts, grouping, share denominator, ranking and joins |
| [Q3](../queries/03_yoy_declines.sql) | Which observed months have the largest YoY value declines? | Mart, exact-calendar comparison and sorting |
| [Q4](../queries/04_persistent_declines.sql) | Which series have at least three consecutive YoY decline months? | Mart, consecutive-month logic and grouping |
| [Q5](../queries/05_port_diversification.sql) | Which ports have more diversified origins or commodities? | Country facts, share calculations and ranking |
| [Q6](../queries/06_ranked_anomalies.sql) | Which flagged observations rank highest for a month and model version? | Forecast/anomaly joins, filter and absolute-score ordering |
| [Q7](../queries/07_forecast_differences.sql) | Which forecasts have the largest actual-versus-predicted USD gap? | Forecast, scored snapshot, current mart actual and ranking |

All seven SQL files document parameters, joins, filters, units, sorting and missing/zero behavior, with independently checked outputs. Q1 and Q3 were compared with country-fact calculations before using the mart. Q2 and Q5 still read facts because the mart intentionally loses country detail. Q6/Q7 require an explicit model version and distinguish historical scored actuals from current values after possible source revisions. [Query validation and selection](phase10_final_report.md).

The application question comes first in each analysis. For example, Q1 asks for a selected port–HS2 time series, so it filters a port, commodity and calendar interval, joins the three labels, and orders the observed monthly summaries. Q2 asks which selected origin contributes the largest share for each commodity; it must group country-detail facts, calculate the within-selection denominator, rank origins, and sort commodities by that share. Q6 asks for the most unusual flagged observations in a chosen month and model version; it joins anomalies to forecasts and monthly summaries and orders by absolute signed score. The **actual saved SQL** for these three representative queries appears in Appendix A. The other four full queries are linked in the table above. Their bound placeholders are executed through `mysql.connector`, not pasted unbound into the MySQL console.

## 5. Physical database design and measured plans

We froze the seven-query workload and a 13-table data snapshot, then ran controlled experiments on a **separate MySQL 26.7.0 laboratory server**. The source database retained its original keys and indexes. The lab preserved all required primary, unique, foreign-key, and constraint-supporting indexes, refreshed statistics after each design, warmed each query twice, and measured seven full execute-and-fetch runs. It also saved `EXPLAIN ANALYZE` trees, output hashes, actual rows/loops, sort counters, index pages, and before/after controls. This distinguishes measured client latency from an instrumented plan's iterator times. MySQL's [EXPLAIN ANALYZE documentation](https://dev.mysql.com/doc/refman/8.4/en/explain.html) describes its actual iterator rows, loops and timing fields. [Experiment protocol](phase11_1_report.md), [full conclusion](phase11_7_report.md).

| Physical support | Implemented where | Workload role and decision |
| --- | --- | --- |
| Required primary, unique, and foreign-key-supporting indexes | Main schema and lab baseline | Preserve integrity and ordinary joins; never removed in experiments. |
| Fact `(port_id, commodity_id, period_id)` trial, `fact_pcp` | Isolated lab only | Supported port–HS2 fact trend and aggregate reads; retained in the final **lab** combination after the workload check. |
| Anomaly flagged/absolute-score trial, `anomaly_abs` | Isolated lab only | Helped filter flagged rows; retained in the final **lab** combination, although the leaderboard still sorts. |
| Additional mart-prefix, period-first, port-first, and other anomaly trials | Isolated lab only | Compared and rejected when redundant with protected indexes, unused in material-gain plans, or unsupported across the measured workload. |

The source database currently has **no deployed optional Phase 11 indexes**. This report therefore distinguishes the recommended lab design from the source schema. If the team deploys the supported pair for the demo or submission, rerun the final workload and update the index inventory and measurements first. [Decision details](phase11_7_report.md).

The first representative workload is a Q1-style port–HS2 trend aggregated from facts. The required-index plan looked up about **18,875** fact rows through `fk_trade_commodity`, filtered to the selected port, grouped to **84** returned months, and sorted by calendar year/month. The trial `(port_id, commodity_id, period_id)` index let the optimizer seek a much narrower port/commodity/period combination; the saved plan shows about **15 fact rows per loop across 84 loops**. Its warmed median was **7.08 ms**, versus **41.32 ms** with required indexes. InnoDB stores secondary indexes as B-tree structures whose entries include the primary-key value; a narrower tree lookup can reduce the fact rows that flow into the later join and aggregation, while each additional index consumes pages and needs maintenance. [InnoDB index structure](https://dev.mysql.com/doc/refman/8.4/en/innodb-index-types.html). The leftmost column order matters: the fact table's required business key places `country_id` between `port_id` and `commodity_id`, so it is not the same access path for this predicate. MySQL's [composite-index rules](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html) explain why leftmost prefixes are useful. The experiment did not assume that ordering by the joined calendar fields was automatically supplied by the surrogate period index; the actual sort nodes decide that question. [Time-series plans and timings](phase11_2_report.md).

Relevant lines from the saved `EXPLAIN ANALYZE` plans, shortened here but preserved in full in the [tracked plan files](phase11_evidence/README.md):

```text
Required indexes:  Index lookup on f using fk_trade_commodity
                   actual rows=18,875, loops=1
                   Sort by report_year, report_month; actual rows=1,260

Trial fact_pcp:    Covering index scan on time_periods; actual rows=84
                   Index lookup on f using p11_fact_pcp
                   actual rows=15 per loop, loops=84
```

The first plan reads many facts for the selected commodity before applying the port filter. The second drives from observed periods and uses all three indexed fact columns per lookup. The presence or absence of a Sort node must be read from each saved plan, not inferred from the index definition alone. An index can supply ordering only when its order matches the requested order under the relevant predicates and joins. [Original baseline plan](phase11_evidence/plans/01_s2_baseline_facts_point.txt), [trial plan](phase11_evidence/plans/02_s2_fact_pcp_facts_point.txt).

| Frozen Phase 11 workload | Required-index median | Alternative median | Interpretation |
| --- | ---: | ---: | --- |
| Point port–HS2 fact trend, 84 rows | **41.32 ms** | **7.08 ms** with `fact_pcp` | More selective fact lookup; about **9.98 MB** of extra allocated index pages in this trial |
| Equivalent point trend from mart | **41.32 ms** from facts | **2.10 ms** from mart | Country aggregation was done once during mart maintenance |
| Full-range 25,200-row aggregation | **3.252 s** from facts | **0.416 s** from mart | Smaller preaggregated input; refresh and storage are separate costs |
| March anomaly leaderboard, 19 flags | **11.56 ms** first required-only pass | **2.68 ms** with `anomaly_abs` | Index filtered flagged rows; complete `ABS(score)` and joined tie ordering still sorted |

The broad fact-versus-mart comparison returned equivalent checked output. A supporting fact index reduced that full-range fact aggregation to **2.698 s**, still slower than the **0.407 s** mart query in that same candidate stage. The mart therefore helps this read workload but duplicates derived totals and requires refresh after approved fact changes. [Aggregation comparison](phase11_4_report.md).

The anomaly case shows why an index name alone cannot explain a plan. Month restriction lives in `port_commodity_monthly`, while signed `anomaly_score` lives in `flow_anomalies`; one ordinary composite index cannot cross those tables. The query orders by absolute score and additional joined tie fields. The trial `anomaly_abs` index helped locate `is_anomaly=1` rows, yet `EXPLAIN ANALYZE` still showed an explicit sort. A later required-only control changed join order and measured **4.65 ms** without that new index, so the entire first-pass gain cannot be attributed to the index. An explicit sort is observed; whether it stayed in memory or spilled is not asserted without supporting evidence. MySQL documents when an index can provide order and when it uses a [filesort](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html). [Anomaly experiment](phase11_3_report.md).

```text
Required-only first pass: table scan on forecasts, actual rows=3,600
                          primary-key probes into anomalies, loops=3,600
                          Sort by ABS(score), ABS(residual), joined tie fields

Trial anomaly_abs:       index lookup on anomalies where is_anomaly=1
                          actual flagged rows=194; Sort still present
```

The original full plans and later required-only control are linked in the [anomaly report](phase11_3_report.md). A nested-loop sequence of indexed probes was observed in the baseline; a hash or merge strategy would be a theoretical alternative for some joins, but this plan does not show one. We therefore explain the executed loops and row counts instead of claiming an unobserved algorithm.

The Q2 country-detail experiment varied predicate selectivity: the full seven-year case qualified all **325,287** facts, while a selected port/month qualified **275**, or **0.085%**. The required business-key access already supported the narrow case. Extra period-first and port-first indexes did not consistently improve end-to-end performance because joins, grouping, window ranking and sorting remained. Small dimension scans are not automatically defects. [Join/selectivity experiment](phase11_5_report.md).

The team's final optional **lab** combination was `fact_pcp` plus `anomaly_abs`. No optional index was installed on the source database. The extra fact index used about **9.98 MB** and the anomaly index about **0.13 MB** of allocated pages in their individual trials. Index entries also add maintenance work on writes, but the team did **not** benchmark write throughput. The decision rule required material improvement, no material workload regression, actual plan use of the candidate index, and no redundant required-key prefix. Timings are local warmed medians on one fixed snapshot and setting profile; different machines, cache states, optimizer statistics or data revisions may yield different plans. [Space and write-cost notes](phase11_6_report.md), [retention rule](phase11_7_report.md).

![Measured Phase 11 comparison across the selected workload](phase11_evidence/comparison.png)

*Figure: seven-sample distributions for selected index trials and their before/after required-index controls. The fact-versus-mart comparison is reported separately in the table and [11.4 evidence](phase11_4_report.md).*

## 6. Forecasts, anomalies, and dashboard

The monthly mart contains **300 complete port–HS2 series**. The Phase 9 model used January 2019–December 2024 as training and a fixed December 2024 origin to predict each observed 2025 month. Its main transparent baseline repeats the value from the same calendar month one year earlier. The reference carries the last observed training value. For the same 3,600 held-out observations, the main model's pooled MAE was **USD 122.88 million**, versus **USD 123.91 million** for the reference; its RMSE was **USD 735.37 million**, versus **USD 697.69 million** for the reference. The main baseline improved per-series MAE for only **111 of 300** series, so the pooled MAE difference does not establish general superiority. Its empirical training-error band covered **86.06%** of observed 2025 actuals; it has no guaranteed 90% coverage. [Model specification](phase9_5_model_specification.md), [paired evaluation](phase9_7_evaluation_report.md).

Each of the **3,600** stored forecasts links a model version to an observed monthly summary. The **3,600** scored rows store a historical actual snapshot, residual `actual − predicted`, signed score and direction. A fixed score threshold of at least **+3** or at most **−3** produced **130 high**, **64 low**, and **3,406 normal** rows; **194** are flagged. The score is residual divided by a series-specific typical absolute training error, not a z-score or probability. A review of 24 cases found five model-sensitive potential false alarms; the team has no ground-truth incident labels and makes no causal claim about any flag. [Scoring](phase9_9_scoring_report.md), [stored directions](phase9_10_anomaly_storage_report.md), [review](phase9_12_review_report.md).

The Streamlit application runs saved read-only SQL with bound parameters. Filters for ports, HS2 groups, observed months and model versions come from MySQL. It shows monthly import value in USD, mode-specific weight charts in kg, country dependency within the frozen origins, and Q6/Q7 model results. It keeps missing months and weights distinct from reported zeros, shows unavailable calendar comparisons as N/A, and displays a generic error rather than credentials when a database read fails. Local fixture tests, live SQL-to-dashboard checks, and the second teammate's Windows browser acceptance passed. The Windows setup used a fresh Python environment in an updated checkout; it was not a separate clean clone. Both teammates signed off on 2026-11-18. [Dashboard code](../dashboard/app.py), [Phase 12.6 checklist](phase12_6_acceptance_checklist.md).

## 7. Reproducibility, limitations, and next steps

The repository contains schema scripts, frozen scope, pinned Python dependencies, extraction/validation/loading code, saved SQL, and a representative subset of Phase 11 plans and timings. The full 3,780-file selected extract, complete experiment runs and database dumps are intentionally transferred outside Git; a clone alone does not reproduce their bytes. Each teammate keeps a private `.env` and credentials. To repeat the final analysis, use the same approved dataset snapshot, database dump or offline load path, model version, SQL parameters and experiment settings. The [Phase 11 representative verifier](phase11_evidence/README.md) checks archived plan/timing hashes without claiming to rerun MySQL. The shortened Phase 13 integration checklist in the project planner describes the final clean-setup check.

This analysis covers a deliberately selected population, not all U.S. imports. The port, commodity and country coverage denominators differ; within-series country coverage can be much lower than the aggregate 80.40%. Census revisions may change historical values. The model is a chronological backtest on an already explored dataset and cannot anticipate new regimes. No external labels confirm whether flagged trade changes are disruptions or errors. The dashboard runs locally and is not a production service. The lab measured read performance and index space, not concurrent-load behavior or write throughput. [Scope selection](country_selection_summary.md), [model limits](phase9_final_report.md), [physical-design limits](phase11_7_report.md).

Before submission, complete the Phase 13 clean-clone integration check, confirm database size on the **frozen release snapshot**, approve the ER figure and normalization discussion, and record accurate team contributions. Then freeze the integration revision, rehearse the [demo draft](phase14_demo_draft.md), check every figure/link and follow the course's final submission format.

## 8. Findings and lessons learned

The experiment's clearest result is that **the right access path depends on the query predicate and grain**. The fact table's required uniqueness index protects data integrity but does not give the port–commodity trend the same leading columns as the trial composite index. The mart serves recurring monthly totals because it stores already validated aggregation, while the fact table remains necessary for country-level questions. Both designs have costs: the optional fact index occupies pages and adds write maintenance, and the mart must be refreshed and reconciled after approved fact changes.

The optimizer did not treat every proposed index as useful. Some mart-prefix indexes duplicated a protected key. For Q2, narrowing to one port/month reduced qualifying facts to 275, but alternative period- and port-first indexes did not consistently beat the existing business-key access. For Q6, the first required-only and later required-only controls used different join orders, showing that refreshed estimates and execution state can change a plan even before attributing a gain to a new index. The observed leaderboard still sorted after filtering with an anomaly index. These findings support inspecting actual plans, row counts and repeated timings together, rather than choosing indexes by column names alone. [Index decision](phase11_7_report.md).

If the application expanded, the next database experiments would measure optional-index behavior after deployment on the real workload, quantify insert/update throughput and mart-refresh cost, and test more than one snapshot and server setting. These are proposed improvements, not results already measured. Better incident labels and source investigation would be needed before turning the anomaly screen into an operational alerting system.

## 9. Team contributions and submission materials

**Confirm these entries with both teammates before submission.** They are a draft based on the work areas discussed during development, not an audited attribution of every commit.

| Member | Draft major contributions to verify against commits and reports |
| --- | --- |
| [Member 1 name] | Frozen-scope extraction, Phase 4 pilot, Phase 5–7 validation/loading and handoff, Phase 12 dashboard and acceptance preparation. |
| [Member 2 name] | Phase 3 schema, Phase 8 mart, Phase 9 modeling, Phase 10 saved SQL workload, and Phase 11 physical-design experiments. |
| Both | Scope and schema review, interpretation of plans and model limits, demo rehearsal, final report editing, and ability to answer questions across the system. |

The professor requires a **shareable Google Drive link in the final report** and documented code plus reproducibility materials in that folder. The final upload should contain the reviewed source revision, README/runbook, schema scripts, saved SQL, report, demo evidence, and representative plans/timings. If the matching data snapshot or dump is shared there, include its manifest/checksum and access instructions. Exclude `.env`, API keys, MySQL passwords and local credential scripts. After upload, verify the link from an account other than the uploader and replace the placeholder at the top of this report. A GitHub link alone does not satisfy the stated Google Drive requirement.

## Appendix A: representative saved SQL

These are the project's actual parameterized SELECT statements. Q1's application question is the monthly value/weight trend for selected port and HS2 codes; its main operations are indexed filtering, joins to labels and ordered output from the mart. The fact-based aggregation used for the physical experiment is separately saved as [Q1 validation SQL](../queries/validation/01_monthly_trend_facts.sql).

```sql
SELECT p.port_code, p.port_name, h.hs2_code, h.hs2_description,
       CONCAT(t.report_year, '-', LPAD(t.report_month, 2, '0')) AS period,
       m.total_general_import_value AS import_value_usd,
       m.total_vessel_shipping_weight_kg AS vessel_weight_kg,
       m.total_air_shipping_weight_kg AS air_weight_kg,
       m.total_containerized_vessel_shipping_weight_kg AS container_weight_kg,
       m.observed_country_count,
       m.vessel_weight_observed_count,
       m.air_weight_observed_count,
       m.container_weight_observed_count
FROM port_commodity_monthly m
JOIN ports p ON p.port_id = m.port_id
JOIN commodities h ON h.commodity_id = m.commodity_id
JOIN time_periods t ON t.period_id = m.period_id
WHERE (%(port_code)s IS NULL OR p.port_code = %(port_code)s)
  AND (%(hs2_code)s IS NULL OR h.hs2_code = %(hs2_code)s)
  AND (t.report_year * 100 + t.report_month) BETWEEN %(start_ym)s AND %(end_ym)s
ORDER BY p.port_code, h.hs2_code, t.report_year, t.report_month;
```

Q2 asks which origin has the largest observed share for each selected commodity. Its fact joins preserve country detail; grouping, window calculations and deterministic ranking make the share denominator explicit. The full reviewed file is [Q2](../queries/02_country_dependency.sql).

```sql
WITH country_totals AS (
    SELECT h.hs2_code,h.hs2_description,c.country_code,c.country_name,
           SUM(f.general_import_value_usd) AS country_value_usd
    FROM trade_flows f
    JOIN ports p ON p.port_id=f.port_id
    JOIN commodities h ON h.commodity_id=f.commodity_id
    JOIN countries c ON c.country_id=f.country_id
    JOIN time_periods t ON t.period_id=f.period_id
    WHERE (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
      AND t.report_year*100+t.report_month BETWEEN %(start_ym)s AND %(end_ym)s
    GROUP BY h.hs2_code,h.hs2_description,c.country_code,c.country_name
), shares AS (
    SELECT country_totals.*,
           SUM(country_value_usd) OVER (PARTITION BY hs2_code) AS total_import_value_usd,
           COUNT(*) OVER (PARTITION BY hs2_code) AS observed_country_count,
           SUM(country_value_usd>0) OVER (PARTITION BY hs2_code) AS positive_country_count,
           MAX(country_value_usd) OVER (PARTITION BY hs2_code) AS largest_country_value,
           ROW_NUMBER() OVER (PARTITION BY hs2_code ORDER BY country_value_usd DESC,country_code) AS country_rank
    FROM country_totals
), ranked AS (
    SELECT shares.*,SUM(country_value_usd=largest_country_value) OVER (PARTITION BY hs2_code) AS top_country_tie_count
    FROM shares
)
SELECT hs2_code,hs2_description,total_import_value_usd,observed_country_count,positive_country_count,
       country_code AS top_country_code,country_name AS top_country_name,
       country_value_usd AS top_country_value_usd,
       ROUND(CAST(country_value_usd AS DECIMAL(65,30))*100/NULLIF(total_import_value_usd,0),12) AS top_country_share_pct,
       top_country_tie_count
FROM ranked
WHERE country_rank=1 AND total_import_value_usd>0
ORDER BY top_country_share_pct DESC,total_import_value_usd DESC,hs2_code
LIMIT %(row_limit)s;
```

Q6 asks for the highest-ranked flagged observations for a chosen month and **one model version**. It joins anomalies to their forecast and monthly-summary keys; ordering uses the absolute score, absolute USD residual and stable tie fields. The full reviewed file is [Q6](../queries/06_ranked_anomalies.sql).

```sql
SELECT a.anomaly_id,f.forecast_id,m.summary_id,p.port_code,p.port_name,h.hs2_code,h.hs2_description,
       CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,f.model_version,
       a.actual_value_snapshot,m.total_general_import_value AS current_actual_usd,
       (a.actual_value_snapshot<>m.total_general_import_value) AS actual_revised,
       f.predicted_value,a.residual AS residual_usd,a.anomaly_score,a.direction,a.scored_at
FROM flow_anomalies a JOIN flow_forecasts f ON f.forecast_id=a.forecast_id
JOIN port_commodity_monthly m ON m.summary_id=f.summary_id
JOIN ports p ON p.port_id=m.port_id JOIN commodities h ON h.commodity_id=m.commodity_id
JOIN time_periods t ON t.period_id=m.period_id
WHERE a.is_anomaly=1 AND f.model_version=%(model_version)s
  AND t.report_year*100+t.report_month=%(selected_ym)s
  AND (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
  AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
ORDER BY ABS(a.anomaly_score) DESC,ABS(a.residual) DESC,p.port_code,h.hs2_code,period,f.forecast_id
LIMIT %(row_limit)s;
```

## References and evidence map

- U.S. Census Bureau, [Imports by Port and Harmonized System variable catalog](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html) and [International Trade Definitions](https://www.census.gov/foreign-trade/reference/definitions/index.html).
- Oracle, [MySQL `EXPLAIN` and `EXPLAIN ANALYZE`](https://dev.mysql.com/doc/refman/8.4/en/explain.html), [multiple-column indexes](https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html), and [`ORDER BY` optimization](https://dev.mysql.com/doc/refman/8.4/en/order-by-optimization.html). These references explain the concepts; the project's observed plans are in its own Phase 11 evidence.
- Project acquisition and quality: [Phase 5](phase5_extraction_report.md), [Phase 6](phase6_quality_report.md), [Phase 7](phase7_5_full_load_report.md).
- Project schema and derived data: [CREATE scripts](../database/Create/), [data dictionary](../DATA_DICTIONARY.md), [Phase 8 mart](phase8_monthly_mart_report.md).
- Project workload and physical evidence: [Phase 10 queries](phase10_final_report.md), [Phase 11 protocol](phase11_1_report.md), [Phase 11 plans and conclusions](phase11_final_report.md), [tracked representative evidence](phase11_evidence/README.md).
- Project model and interface: [Phase 9 results](phase9_final_report.md), [Phase 12.6 acceptance](phase12_6_acceptance_checklist.md).
