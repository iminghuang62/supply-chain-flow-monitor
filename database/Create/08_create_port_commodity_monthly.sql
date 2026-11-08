-- Phase 3 / 08 / port_commodity_monthly
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.
-- Derived aggregation; no foreign key connects it to trade_flows.
-- Missing country combinations are not assumed to be zeros.

USE supplychain;

CREATE TABLE port_commodity_monthly (
    summary_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    port_id INT UNSIGNED NOT NULL,
    commodity_id INT UNSIGNED NOT NULL,
    period_id INT UNSIGNED NOT NULL,
    total_general_import_value DECIMAL(24, 0) NOT NULL,
    total_vessel_shipping_weight_kg DECIMAL(24, 0) NULL,
    total_air_shipping_weight_kg DECIMAL(24, 0) NULL,
    total_containerized_vessel_shipping_weight_kg DECIMAL(24, 0) NULL,
    observed_country_count TINYINT UNSIGNED NOT NULL,
    vessel_weight_observed_count TINYINT UNSIGNED NOT NULL,
    air_weight_observed_count TINYINT UNSIGNED NOT NULL,
    container_weight_observed_count TINYINT UNSIGNED NOT NULL,
    refreshed_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
    CONSTRAINT uq_monthly_business_key UNIQUE (port_id, commodity_id, period_id),
    CONSTRAINT fk_monthly_port FOREIGN KEY (port_id) REFERENCES ports (port_id),
    CONSTRAINT fk_monthly_commodity FOREIGN KEY (commodity_id) REFERENCES commodities (commodity_id),
    CONSTRAINT fk_monthly_period FOREIGN KEY (period_id) REFERENCES time_periods (period_id),
    CONSTRAINT chk_monthly_value CHECK (total_general_import_value >= 0),
    CONSTRAINT chk_monthly_vessel CHECK (total_vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_air CHECK (total_air_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_container CHECK (total_containerized_vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_countries CHECK (observed_country_count BETWEEN 1 AND 15),
    CONSTRAINT chk_monthly_weight_counts CHECK (
        vessel_weight_observed_count <= observed_country_count
        AND air_weight_observed_count <= observed_country_count
        AND container_weight_observed_count <= observed_country_count
    ),
    CONSTRAINT chk_monthly_vessel_observation CHECK (
        (vessel_weight_observed_count = 0 AND total_vessel_shipping_weight_kg IS NULL)
        OR (vessel_weight_observed_count > 0 AND total_vessel_shipping_weight_kg IS NOT NULL)
    ),
    CONSTRAINT chk_monthly_air_observation CHECK (
        (air_weight_observed_count = 0 AND total_air_shipping_weight_kg IS NULL)
        OR (air_weight_observed_count > 0 AND total_air_shipping_weight_kg IS NOT NULL)
    ),
    CONSTRAINT chk_monthly_container_observation CHECK (
        (container_weight_observed_count = 0 AND total_containerized_vessel_shipping_weight_kg IS NULL)
        OR (container_weight_observed_count > 0 AND total_containerized_vessel_shipping_weight_kg IS NOT NULL)
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
