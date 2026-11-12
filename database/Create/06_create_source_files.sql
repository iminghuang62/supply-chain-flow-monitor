-- Phase 3 / 06 / source_files
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.
-- source_last_update preserves source text, including the token "0".

USE supplychain;

CREATE TABLE source_files (
    source_file_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    run_id BIGINT UNSIGNED NOT NULL,
    file_path VARCHAR(512) NOT NULL,
    endpoint VARCHAR(512) NOT NULL,
    request_parameters JSON NOT NULL,
    retrieved_at DATETIME(6) NOT NULL,
    source_last_update VARCHAR(64) NULL,
    payload_sha256 CHAR(64) NOT NULL,
    -- Original HTTP response size is unknown for older cached extracts.
    response_size_bytes BIGINT UNSIGNED NULL,
    http_status SMALLINT UNSIGNED NOT NULL,
    raw_row_count BIGINT UNSIGNED NOT NULL,
    CONSTRAINT uq_source_run_path UNIQUE (run_id, file_path),
    -- Explicit unique parent key for the quality-result composite foreign key.
    CONSTRAINT uq_source_id_run UNIQUE (source_file_id, run_id),
    CONSTRAINT fk_source_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    CONSTRAINT chk_source_http_status CHECK (http_status BETWEEN 100 AND 599)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
