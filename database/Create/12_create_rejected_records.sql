-- Phase 3 / 12 / rejected_records
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

CREATE TABLE rejected_records (
    rejected_record_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    source_file_id BIGINT UNSIGNED NOT NULL,
    raw_record JSON NOT NULL,
    rejection_reason TEXT NOT NULL,
    rejected_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_rejected_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
