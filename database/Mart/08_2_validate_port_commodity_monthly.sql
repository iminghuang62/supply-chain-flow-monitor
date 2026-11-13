-- Phase 8.2: read-only reconciliation against the detailed facts.
-- Each mismatch, missing-row, extra-row and duplicate count must be zero.
USE supplychain;
START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY;

SELECT
    (SELECT COUNT(*) FROM trade_flows) AS trade_fact_rows,
    (SELECT COUNT(*) FROM port_commodity_monthly) AS monthly_rows;

WITH expected AS (
    SELECT port_id, commodity_id, period_id,
        SUM(general_import_value_usd) AS import_value,
        SUM(vessel_shipping_weight_kg) AS vessel_weight,
        SUM(air_shipping_weight_kg) AS air_weight,
        SUM(containerized_vessel_shipping_weight_kg) AS container_weight,
        COUNT(DISTINCT country_id) AS countries,
        COUNT(vessel_shipping_weight_kg) AS vessel_observations,
        COUNT(air_shipping_weight_kg) AS air_observations,
        COUNT(containerized_vessel_shipping_weight_kg) AS container_observations
    FROM trade_flows
    GROUP BY port_id, commodity_id, period_id
)
SELECT COUNT(*) AS observed_fact_groups,
    SUM(m.summary_id IS NULL) AS missing_summary_rows,
    SUM(m.summary_id IS NOT NULL AND NOT (
        (m.total_general_import_value <=> e.import_value)
        AND (m.total_vessel_shipping_weight_kg <=> e.vessel_weight)
        AND (m.total_air_shipping_weight_kg <=> e.air_weight)
        AND (m.total_containerized_vessel_shipping_weight_kg <=> e.container_weight)
        AND (m.observed_country_count <=> e.countries)
        AND (m.vessel_weight_observed_count <=> e.vessel_observations)
        AND (m.air_weight_observed_count <=> e.air_observations)
        AND (m.container_weight_observed_count <=> e.container_observations)
    )) AS mismatched_summary_rows
FROM expected e
LEFT JOIN port_commodity_monthly m
    USING (port_id, commodity_id, period_id);

SELECT COUNT(*) AS extra_summary_rows
FROM port_commodity_monthly m
WHERE NOT EXISTS (
    SELECT 1 FROM trade_flows f
    WHERE f.port_id = m.port_id AND f.commodity_id = m.commodity_id
        AND f.period_id = m.period_id
);

SELECT COUNT(*) AS duplicate_summary_groups
FROM (
    SELECT port_id, commodity_id, period_id
    FROM port_commodity_monthly
    GROUP BY port_id, commodity_id, period_id
    HAVING COUNT(*) > 1
) duplicates;

-- Frozen scope v1: 15 ports x 20 HS2 codes x 84 months = 25,200 groups.
WITH frozen_ports AS (
    SELECT port_id FROM ports WHERE port_code IN (
        '2704','3901','1003','2304','1012','1703','5301','2720',
        '2709','3801','2002','1601','3802','1401','1303')
), frozen_commodities AS (
    SELECT commodity_id FROM commodities WHERE hs2_code IN (
        '84','85','87','30','27','71','90','98','39','94',
        '29','61','73','95','62','40','64','22','72','76')
), frozen_months AS (
    SELECT period_id FROM time_periods
    WHERE report_year BETWEEN 2019 AND 2025 AND report_month BETWEEN 1 AND 12
)
SELECT (SELECT COUNT(*) FROM frozen_ports) AS frozen_ports,
    (SELECT COUNT(*) FROM frozen_commodities) AS frozen_commodities,
    (SELECT COUNT(*) FROM frozen_months) AS frozen_months,
    COUNT(*) AS expected_groups,
    SUM(m.summary_id IS NULL) AS uncovered_groups
FROM frozen_ports p CROSS JOIN frozen_commodities c CROSS JOIN frozen_months t
LEFT JOIN port_commodity_monthly m
    ON m.port_id=p.port_id AND m.commodity_id=c.commodity_id AND m.period_id=t.period_id;

ROLLBACK;
