-- Phase 3 / 11 / data_quality_results
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

CREATE TABLE data_quality_results (
    quality_result_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT UNSIGNED NOT NULL,
    source_file_id BIGINT UNSIGNED NULL,
    rule_name VARCHAR(100) NOT NULL,
    status ENUM('pass', 'warning', 'fail') NOT NULL,
    affected_rows BIGINT UNSIGNED NOT NULL DEFAULT 0,
    details TEXT NULL,
    checked_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
    CONSTRAINT fk_quality_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    -- NULL source_file_id still permits checks covering an entire valid run.
    CONSTRAINT fk_quality_source_run FOREIGN KEY (source_file_id, run_id)
        REFERENCES source_files (source_file_id, run_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
