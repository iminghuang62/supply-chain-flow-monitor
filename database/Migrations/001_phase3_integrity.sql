-- One-time upgrade for the original Phase 3 schema from fa2f6a0.
-- Use a migration/admin account. Back up first, pause writers, and run
-- 001_phase3_preflight.sql: every inconsistent_rows count must be zero.
-- Do not run this on a fresh database created with the corrected CREATE files.
-- DDL commits implicitly. If a statement fails, inspect SHOW CREATE TABLE
-- before retrying; successful earlier statements are not rolled back.
-- This changes constraints/defaults only, not existing data/timestamps.
USE supplychain;

ALTER TABLE source_files
    ADD CONSTRAINT uq_source_id_run UNIQUE (source_file_id, run_id);

ALTER TABLE data_quality_results
    DROP FOREIGN KEY fk_quality_source,
    DROP INDEX fk_quality_source,
    ADD CONSTRAINT fk_quality_source_run FOREIGN KEY (source_file_id, run_id)
        REFERENCES source_files (source_file_id, run_id);

ALTER TABLE port_commodity_monthly
    ADD CONSTRAINT chk_monthly_vessel_observation CHECK (
        (vessel_weight_observed_count = 0 AND total_vessel_shipping_weight_kg IS NULL)
        OR (vessel_weight_observed_count > 0 AND total_vessel_shipping_weight_kg IS NOT NULL)
    ),
    ADD CONSTRAINT chk_monthly_air_observation CHECK (
        (air_weight_observed_count = 0 AND total_air_shipping_weight_kg IS NULL)
        OR (air_weight_observed_count > 0 AND total_air_shipping_weight_kg IS NOT NULL)
    ),
    ADD CONSTRAINT chk_monthly_container_observation CHECK (
        (container_weight_observed_count = 0 AND total_containerized_vessel_shipping_weight_kg IS NULL)
        OR (container_weight_observed_count > 0 AND total_containerized_vessel_shipping_weight_kg IS NOT NULL)
    );

ALTER TABLE flow_anomalies
    ADD CONSTRAINT chk_anomaly_residual_direction CHECK (
        direction = 'normal'
        OR (direction = 'high' AND residual > 0)
        OR (direction = 'low' AND residual < 0)
    );

ALTER TABLE pipeline_runs
    ALTER COLUMN started_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE trade_flows
    ALTER COLUMN loaded_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE port_commodity_monthly
    ALTER COLUMN refreshed_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE flow_forecasts
    ALTER COLUMN scored_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE flow_anomalies
    ALTER COLUMN scored_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE data_quality_results
    ALTER COLUMN checked_at SET DEFAULT (UTC_TIMESTAMP(6));
ALTER TABLE rejected_records
    ALTER COLUMN rejected_at SET DEFAULT (UTC_TIMESTAMP(6));
