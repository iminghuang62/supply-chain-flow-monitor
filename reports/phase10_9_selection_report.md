# Phase 10.9: final validated query set

**Complete: Q1-Q7 selected.**

Seven questions cover five historical and two forecast/anomaly uses. All have saved SQL, parameter notes, units, independently checked output and missing/zero checks.

- **Q1**: Monthly port-HS2 trend ([SQL](../queries/01_monthly_trend.sql)).
- **Q2**: Which commodities depend most on one origin country within the selected ports and months? ([SQL](../queries/02_country_dependency.sql)).
- **Q3**: Which observed port-HS2 months have the largest year-over-year percentage import-value declines? ([SQL](../queries/03_yoy_declines.sql)).
- **Q4**: Which port-HS2 series have maximal runs of at least three consecutive months of YoY declines? ([SQL](../queries/04_persistent_declines.sql)).
- **Q5**: Which ports are most diversified by observed origin-country or commodity import-value shares? ([SQL](../queries/05_port_diversification.sql)).
- **Q6**: What are the highest-ranked flagged anomalies for one selected month and explicit model version? ([SQL](../queries/06_ranked_anomalies.sql)).
- **Q7**: Which forecasts have the largest absolute USD differences from their recorded actuals, with model version? ([SQL](../queries/07_forecast_differences.sql)).

Q5 has country and commodity modes in one SQL file. Q1/Q3 validation drafts do not add to the count. SQL hashes are recorded in the [selected query set](phase10_final_query_set.json).

The set supports the dashboard, physical-design experiments and report. Those later deliverables and performance measurements are not claimed complete.
