-- Phase 3 / 04 / time_periods
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

CREATE TABLE time_periods (
    period_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    report_year SMALLINT UNSIGNED NOT NULL,
    report_month TINYINT UNSIGNED NOT NULL,
    CONSTRAINT uq_time_year_month UNIQUE (report_year, report_month),
    CONSTRAINT chk_time_month CHECK (report_month BETWEEN 1 AND 12),
    CONSTRAINT chk_time_year CHECK (report_year BETWEEN 1900 AND 9999)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
