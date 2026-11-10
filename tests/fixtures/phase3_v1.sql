-- Frozen legacy schema from fa2f6a0; used only to test the upgrade migration.

CREATE TABLE ports (
    port_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    port_code CHAR(4) NOT NULL,
    port_name VARCHAR(255) NOT NULL,
    CONSTRAINT uq_ports_code UNIQUE (port_code)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE countries (
    country_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    country_code CHAR(4) NOT NULL,
    country_name VARCHAR(255) NOT NULL,
    CONSTRAINT uq_countries_code UNIQUE (country_code)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE commodities (
    commodity_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    hs2_code CHAR(2) NOT NULL,
    hs2_description TEXT NOT NULL,
    CONSTRAINT uq_commodities_code UNIQUE (hs2_code)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE time_periods (
    period_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    report_year SMALLINT UNSIGNED NOT NULL,
    report_month TINYINT UNSIGNED NOT NULL,
    CONSTRAINT uq_time_year_month UNIQUE (report_year, report_month),
    CONSTRAINT chk_time_month CHECK (report_month BETWEEN 1 AND 12),
    CONSTRAINT chk_time_year CHECK (report_year BETWEEN 1900 AND 9999)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE pipeline_runs (
    run_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    pipeline_name VARCHAR(100) NOT NULL,
    scope_version VARCHAR(30) NOT NULL,
    scope_sha256 CHAR(64) NOT NULL,
    started_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    finished_at DATETIME(6) NULL,
    status ENUM('running', 'success', 'failed') NOT NULL DEFAULT 'running',
    error_message TEXT NULL,
    CONSTRAINT chk_runs_timestamps CHECK (finished_at IS NULL OR finished_at >= started_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE source_files (
    source_file_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT UNSIGNED NOT NULL,
    file_path VARCHAR(512) NOT NULL,
    endpoint VARCHAR(512) NOT NULL,
    request_parameters JSON NOT NULL,
    retrieved_at DATETIME(6) NOT NULL,
    source_last_update VARCHAR(64) NULL,
    payload_sha256 CHAR(64) NOT NULL,
    response_size_bytes BIGINT UNSIGNED NOT NULL,
    http_status SMALLINT UNSIGNED NOT NULL,
    raw_row_count BIGINT UNSIGNED NOT NULL,
    CONSTRAINT uq_source_run_path UNIQUE (run_id, file_path),
    CONSTRAINT fk_source_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    CONSTRAINT chk_source_http_status CHECK (http_status BETWEEN 100 AND 599)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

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
    refreshed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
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
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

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

CREATE TABLE flow_anomalies (
    anomaly_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    forecast_id BIGINT UNSIGNED NOT NULL,
    actual_value_snapshot DECIMAL(24, 0) NOT NULL,
    residual DECIMAL(24, 2) NOT NULL,
    anomaly_score DOUBLE NOT NULL,
    direction ENUM('high', 'low', 'normal') NOT NULL,
    is_anomaly BOOLEAN NOT NULL,
    scored_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT uq_anomaly_forecast UNIQUE (forecast_id),
    CONSTRAINT fk_anomaly_forecast FOREIGN KEY (forecast_id) REFERENCES flow_forecasts (forecast_id),
    CONSTRAINT chk_anomaly_actual CHECK (actual_value_snapshot >= 0),
    CONSTRAINT chk_anomaly_boolean CHECK (is_anomaly IN (0, 1)),
    CONSTRAINT chk_anomaly_direction CHECK (
        (is_anomaly = 0 AND direction = 'normal')
        OR (is_anomaly = 1 AND direction IN ('high', 'low'))
    )
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE data_quality_results (
    quality_result_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT UNSIGNED NOT NULL,
    source_file_id BIGINT UNSIGNED NULL,
    rule_name VARCHAR(100) NOT NULL,
    status ENUM('pass', 'warning', 'fail') NOT NULL,
    affected_rows BIGINT UNSIGNED NOT NULL DEFAULT 0,
    details TEXT NULL,
    checked_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_quality_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    CONSTRAINT fk_quality_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;

CREATE TABLE rejected_records (
    rejected_record_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    source_file_id BIGINT UNSIGNED NOT NULL,
    raw_record JSON NOT NULL,
    rejection_reason TEXT NOT NULL,
    rejected_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_rejected_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
