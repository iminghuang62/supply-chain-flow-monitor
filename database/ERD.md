# Database ER diagram

**Schema structure — tables, keys, and relationships; not table population.**

![Supplychain database schema structure: 13 tables and their declared foreign-key relationships](supplychain_erd.png)

*Figure: The MySQL `supplychain` schema on 2026-11-18. The figure shows selected columns. Its 13 tables include 12 permanent conceptual tables and the operational `stage_trade_flows` table. The schema has 96 columns and 15 declared foreign-key constraints.*

The diagram describes which records **can** be related; it does not indicate how many rows currently occupy a table. At the 2026-11-18 review, the local `supplychain` database had 325,287 `trade_flows` rows, 25,200 `port_commodity_monthly` rows, and no `flow_forecasts` or `flow_anomalies` rows. The separate Phase 9 review database contains the model results. Recheck counts for the database snapshot used in the final report or demo.

The detail fact grain is one port, origin country, HS2 group, and month. The monthly mart groups facts by port, HS2 group, and month; no foreign key directly connects facts to the mart. `stage_trade_flows` and `data_quality_results` use composite source-file/run foreign keys so a source reference belongs to the stated run. A quality result may have no source-file reference when it covers a whole run. See the [CREATE scripts](Create/) and [staging script](Staging/01_create_stage_trade_flows.sql) for all columns and constraints.
