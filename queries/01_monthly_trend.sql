-- Phase 10.1 / candidate application query Q1 / preferred source after validation.
-- Question: How do monthly import values and separate weight measures change
-- for a selected port and HS2 commodity over an inclusive calendar range?
-- Bind parameters through mysql.connector: port_code (CHAR(4) or NULL for all),
-- hs2_code (CHAR(2) or NULL for all), start_ym and end_ym (integers YYYYMM).
-- Tables: port_commodity_monthly m; ports p; commodities h; time_periods t.
-- Joins: each summary joins one row in each dimension by its foreign key.
-- Grain: one observed port-HS2-month. No further grouping or country join.
-- Sort: port code, HS2 code, year, month ascending; no implicit LIMIT.
-- Units: import value USD; each weight kg; counts observed countries/weights.
-- Missing months stay absent; all-missing weights stay NULL; zeros stay zero.
-- Weight measures overlap and must not be added together.
SELECT p.port_code, p.port_name, h.hs2_code, h.hs2_description,
       CONCAT(t.report_year, '-', LPAD(t.report_month, 2, '0')) AS period,
       m.total_general_import_value AS import_value_usd,
       m.total_vessel_shipping_weight_kg AS vessel_weight_kg,
       m.total_air_shipping_weight_kg AS air_weight_kg,
       m.total_containerized_vessel_shipping_weight_kg AS container_weight_kg,
       m.observed_country_count,
       m.vessel_weight_observed_count,
       m.air_weight_observed_count,
       m.container_weight_observed_count
FROM port_commodity_monthly m
JOIN ports p ON p.port_id = m.port_id
JOIN commodities h ON h.commodity_id = m.commodity_id
JOIN time_periods t ON t.period_id = m.period_id
WHERE (%(port_code)s IS NULL OR p.port_code = %(port_code)s)
  AND (%(hs2_code)s IS NULL OR h.hs2_code = %(hs2_code)s)
  AND (t.report_year * 100 + t.report_month) BETWEEN %(start_ym)s AND %(end_ym)s
ORDER BY p.port_code, h.hs2_code, t.report_year, t.report_month;
