# Supply Chain Flow Monitor

A team project analyzing monthly U.S. imports by port, origin country, and two-digit HS commodity group. We selected a fixed scope of 15 ports, 20 HS2 groups, and 15 countries using 2019–2023 import values, then compared that same population from January 2019 through December 2025. The selected countries covered 80.40% of value within the chosen ports and commodities during the selection period; this is not a total for all U.S. imports.

## Project results

- Extracted **1,260 month–port batches** from the U.S. Census API and validated **325,287 trade records** before loading them into MySQL with source lineage and duplicate-safe reruns.
- Built **25,200 monthly summaries** and stored **3,600 forecasts and 3,600 anomaly scores** in the reviewed model snapshot.
- Answered seven saved SQL questions on trends, sourcing concentration, and flagged changes; compared MySQL execution plans and measured index effects on the same query results.
- Presented trends, country dependence, forecasts, and anomalies in a local Streamlit dashboard. Flags identify cases for investigation, not confirmed supply-chain disruptions.

**Stack:** Python, MySQL, SQL, Streamlit, U.S. Census International Trade API.

## Team contributions

- **Jui-Ching Yu:** Frozen-scope selection and extraction, pilot pipeline, full-data validation and MySQL loading, Streamlit dashboard, and integration verification.
- **I-Ming Huang:** Database schema, monthly mart, forecasting and anomaly scoring, saved SQL workload, and physical-design experiments.
- **Both:** Scope and schema review, interpretation of results and limitations, and final report review.

## Explore the work

- [Final report (PDF)](reports/final_report/Supply_Chain_Flow_Monitor_Database_Design_and_Query_Performance.pdf) and [LaTeX source](reports/final_report/main.tex)
- [ER diagram](database/ERD.md), [schema scripts](database/README.md), and [data dictionary](DATA_DICTIONARY.md)
- [Saved SQL questions](queries/README.md) and [measured query-plan evidence](reports/phase11_evidence/README.md)
- [Streamlit dashboard](dashboard/README.md) and [key phase summaries](reports/README.md)

## Reproduce locally

Clone this repository, use Python 3.13 and the pinned [requirements](requirements.txt), and create a private `.env` from [.env.example](.env.example). The full extracts and matching MySQL handoff are supplied separately through the course Drive folder linked in the final report; they are not stored in GitHub. Follow the [clean-clone runbook](reports/phase13_integration_runbook.md) to restore and verify the database, saved queries, and dashboard. Keep credentials out of Git.

The [teammate setup guide](TEAMMATE_SETUP.md) covers local Python and MySQL accounts. The [project setup and implementation history](PROJECT_SETUP_AND_HISTORY.md) preserves the detailed build log and early setup instructions.
