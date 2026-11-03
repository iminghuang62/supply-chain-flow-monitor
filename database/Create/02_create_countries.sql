-- Phase 3 / 02 / countries
-- Execute files in numeric order using an administrator or migration account.
-- Target database must already exist. Do not execute as scfm_app.
-- First schema draft: validate on the team's agreed MySQL server.
-- Project convention: DATETIME values are UTC; monetary values are USD;
-- shipping weights are kg. Container weight overlaps vessel weight.
-- This file creates an empty table; it does not load data or modify scope.
-- Existing tables cause an error deliberately; inspect before any rerun.

USE supplychain;

CREATE TABLE countries (
    country_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    country_code CHAR(4) NOT NULL,
    country_name VARCHAR(255) NOT NULL,
    CONSTRAINT uq_countries_code UNIQUE (country_code)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
