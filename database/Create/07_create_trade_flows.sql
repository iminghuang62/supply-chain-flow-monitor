-- Phase 3 / 07 / trade_flows
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

CREATE TABLE trade_flows (
    flow_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    port_id INT UNSIGNED NOT NULL,
    country_id INT UNSIGNED NOT NULL,
    commodity_id INT UNSIGNED NOT NULL,
    period_id INT UNSIGNED NOT NULL,
    source_file_id BIGINT UNSIGNED NOT NULL,
    general_import_value_usd DECIMAL(20, 0) NOT NULL,
    vessel_shipping_weight_kg DECIMAL(20, 0) NULL,
    air_shipping_weight_kg DECIMAL(20, 0) NULL,
    containerized_vessel_shipping_weight_kg DECIMAL(20, 0) NULL,
    loaded_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_trade_business_key UNIQUE (port_id, country_id, commodity_id, period_id),
    CONSTRAINT fk_trade_port FOREIGN KEY (port_id) REFERENCES ports (port_id),
    CONSTRAINT fk_trade_country FOREIGN KEY (country_id) REFERENCES countries (country_id),
    CONSTRAINT fk_trade_commodity FOREIGN KEY (commodity_id) REFERENCES commodities (commodity_id),
    CONSTRAINT fk_trade_period FOREIGN KEY (period_id) REFERENCES time_periods (period_id),
    CONSTRAINT fk_trade_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id),
    CONSTRAINT chk_trade_value CHECK (general_import_value_usd >= 0),
    CONSTRAINT chk_trade_vessel_weight CHECK (vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_trade_air_weight CHECK (air_shipping_weight_kg >= 0),
    CONSTRAINT chk_trade_container_weight CHECK (containerized_vessel_shipping_weight_kg >= 0)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
