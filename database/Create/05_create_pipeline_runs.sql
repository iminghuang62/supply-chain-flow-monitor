-- Phase 3 / 05 / pipeline_runs
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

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
