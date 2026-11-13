-- Phase 8.1: initial build of the monthly analytical mart.
-- Run in an administrator MySQL session against the restored Phase 7 database.
-- Requires an empty port_commodity_monthly table; existing keys cause an error.
-- Grain: one row per port, HS2 commodity and month, aggregated across countries.
-- SUM ignores missing weights and returns NULL if every weight is missing.
-- COUNT(weight) counts reported zeros, but excludes NULL observations.
-- Weight measures overlap: never add vessel, air and container weights together.

USE supplychain;

START TRANSACTION;

INSERT INTO port_commodity_monthly (
    port_id, commodity_id, period_id,
    total_general_import_value,
    total_vessel_shipping_weight_kg,
    total_air_shipping_weight_kg,
    total_containerized_vessel_shipping_weight_kg,
    observed_country_count,
    vessel_weight_observed_count,
    air_weight_observed_count,
    container_weight_observed_count,
    refreshed_at
)
SELECT
    port_id, commodity_id, period_id,
    SUM(general_import_value_usd),
    SUM(vessel_shipping_weight_kg),
    SUM(air_shipping_weight_kg),
    SUM(containerized_vessel_shipping_weight_kg),
    COUNT(DISTINCT country_id),
    COUNT(vessel_shipping_weight_kg),
    COUNT(air_shipping_weight_kg),
    COUNT(containerized_vessel_shipping_weight_kg),
    UTC_TIMESTAMP(6)
FROM trade_flows
GROUP BY port_id, commodity_id, period_id;

COMMIT;

SELECT COUNT(*) AS monthly_rows FROM port_commodity_monthly;
