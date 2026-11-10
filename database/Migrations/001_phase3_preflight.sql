-- Read-only checks for an EXISTING, original Phase 3 schema.
-- Every result must be zero before applying 001_phase3_integrity.sql.
-- Resolve discrepancies from source evidence; do not invent zeros or delete
-- audit records simply to make a constraint pass.
USE supplychain;

SELECT 'monthly_weight_observations' AS check_name, COUNT(*) AS inconsistent_rows
FROM port_commodity_monthly
WHERE (vessel_weight_observed_count = 0 AND total_vessel_shipping_weight_kg IS NOT NULL)
   OR (vessel_weight_observed_count > 0 AND total_vessel_shipping_weight_kg IS NULL)
   OR (air_weight_observed_count = 0 AND total_air_shipping_weight_kg IS NOT NULL)
   OR (air_weight_observed_count > 0 AND total_air_shipping_weight_kg IS NULL)
   OR (container_weight_observed_count = 0 AND total_containerized_vessel_shipping_weight_kg IS NOT NULL)
   OR (container_weight_observed_count > 0 AND total_containerized_vessel_shipping_weight_kg IS NULL);

SELECT 'quality_source_run' AS check_name, COUNT(*) AS inconsistent_rows
FROM data_quality_results AS q
JOIN source_files AS s ON s.source_file_id = q.source_file_id
WHERE q.run_id <> s.run_id;

SELECT 'anomaly_residual_direction' AS check_name, COUNT(*) AS inconsistent_rows
FROM flow_anomalies
WHERE (direction = 'high' AND residual <= 0)
   OR (direction = 'low' AND residual >= 0);
