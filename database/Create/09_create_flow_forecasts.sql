-- Phase 3 / 09 / flow_forecasts
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.
-- Forecasts and scores target monthly general import value in USD.

USE supplychain;

CREATE TABLE flow_forecasts (
    forecast_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    summary_id BIGINT UNSIGNED NOT NULL,
    model_version VARCHAR(100) NOT NULL,
    predicted_value DECIMAL(24, 2) NOT NULL,
    prediction_lower_bound DECIMAL(24, 2) NULL,
    prediction_upper_bound DECIMAL(24, 2) NULL,
    scored_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_forecast_summary_model UNIQUE (summary_id, model_version),
    CONSTRAINT fk_forecast_summary FOREIGN KEY (summary_id) REFERENCES port_commodity_monthly (summary_id),
    CONSTRAINT chk_forecast_bound_pair CHECK (
        (prediction_lower_bound IS NULL AND prediction_upper_bound IS NULL)
        OR (prediction_lower_bound IS NOT NULL AND prediction_upper_bound IS NOT NULL)
    ),
    CONSTRAINT chk_forecast_bound_order CHECK (prediction_lower_bound <= prediction_upper_bound)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
