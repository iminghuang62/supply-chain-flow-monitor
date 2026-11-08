-- Operational staging, separate from the 12 permanent conceptual tables.
-- Create once with an administrator before starting loader transactions.
-- Rows are retained by source/run for the pilot audit; no DELETE privilege
-- or TRUNCATE is required by the application loader.
USE supplychain;

CREATE TABLE stage_trade_flows (
    stage_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT UNSIGNED NOT NULL,
    source_file_id BIGINT UNSIGNED NOT NULL,
    source_row_number INT UNSIGNED NOT NULL,
    period CHAR(7) NOT NULL,
    port_code CHAR(4) NOT NULL,
    country_code CHAR(4) NOT NULL,
    hs2_code CHAR(2) NOT NULL,
    general_import_value_usd DECIMAL(20, 0) NOT NULL,
    vessel_shipping_weight_kg DECIMAL(20, 0) NULL,
    air_shipping_weight_kg DECIMAL(20, 0) NULL,
    containerized_vessel_shipping_weight_kg DECIMAL(20, 0) NULL,
    quality_flags TEXT NULL,
    CONSTRAINT uq_stage_source_row UNIQUE (source_file_id, source_row_number),
    CONSTRAINT fk_stage_source_run FOREIGN KEY (source_file_id, run_id)
        REFERENCES source_files (source_file_id, run_id),
    CONSTRAINT chk_stage_value CHECK (general_import_value_usd >= 0),
    CONSTRAINT chk_stage_vessel CHECK (vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_stage_air CHECK (air_shipping_weight_kg >= 0),
    CONSTRAINT chk_stage_container CHECK (containerized_vessel_shipping_weight_kg >= 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
