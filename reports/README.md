# Reports

Start with the [final report (PDF)](final_report/Supply_Chain_Flow_Monitor_Database_Design_and_Query_Performance.pdf), its [LaTeX source](final_report/main.tex), and the [database ER diagram](../database/ERD.md). The [demo notes](phase14_demo_draft.md) preserve the presentation plan.

## Key phase summaries

- **Scope:** [ports](port_selection_summary.md), [HS2 commodities](hs2_selection_summary.md), and [origin countries](country_selection_summary.md) explain the frozen lists and coverage denominators.
- **Data engineering:** [pilot](phase4_pilot_report.md), [complete extraction](phase5_extraction_report.md), [quality review](phase6_quality_report.md), and [MySQL load](phase7_5_full_load_report.md) trace the Census data to validated facts.
- **Analysis:** [monthly mart](phase8_monthly_mart_report.md), [model results](phase9_final_report.md), and [saved SQL workload](phase10_final_report.md) describe the derived data and application questions.
- **Physical design:** [Phase 11 final report](phase11_final_report.md) and [representative plans](phase11_evidence/README.md) explain the index and query-plan experiments.
- **Application and integration:** [dashboard acceptance](phase12_6_acceptance_checklist.md) and [clean-clone integration](phase13_integration_report.md) record the verified handoff.

The numbered step reports, JSON, and CSV files preserve the measurements and checks behind these summaries. Historical checkpoint statuses may differ from later final reports. Full Census extracts and the matching MySQL dump are supplied through the course Drive folder linked in the final report; they are intentionally absent from GitHub.
