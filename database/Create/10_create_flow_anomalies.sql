-- Phase 3 / 10 / flow_anomalies
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.
-- Forecasts and scores target monthly general import value in USD.

USE supplychain;

CREATE TABLE flow_anomalies (
    anomaly_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    forecast_id BIGINT UNSIGNED NOT NULL,
    actual_value_snapshot DECIMAL(24, 0) NOT NULL,
    residual DECIMAL(24, 2) NOT NULL,
    anomaly_score DOUBLE NOT NULL,
    direction ENUM('high', 'low', 'normal') NOT NULL,
    is_anomaly BOOLEAN NOT NULL,
    scored_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
    CONSTRAINT uq_anomaly_forecast UNIQUE (forecast_id),
    CONSTRAINT fk_anomaly_forecast FOREIGN KEY (forecast_id) REFERENCES flow_forecasts (forecast_id),
    CONSTRAINT chk_anomaly_actual CHECK (actual_value_snapshot >= 0),
    CONSTRAINT chk_anomaly_boolean CHECK (is_anomaly IN (0, 1)),
    CONSTRAINT chk_anomaly_direction CHECK (
        (is_anomaly = 0 AND direction = 'normal')
        OR (is_anomaly = 1 AND direction IN ('high', 'low'))
    ),
    -- A normal observation may have a nonzero residual below the model threshold.
    CONSTRAINT chk_anomaly_residual_direction CHECK (
        direction = 'normal'
        OR (direction = 'high' AND residual > 0)
        OR (direction = 'low' AND residual < 0)
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
