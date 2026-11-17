-- Phase 10.1 / fact-based draft and independent Q1 source comparison.
-- Same question, parameters, output columns and ordering as 01_monthly_trend.sql.
-- Tables: trade_flows f, ports p, commodities h, time_periods t.
-- Join dimensions on their IDs; group by port, HS2 and calendar month,
-- including displayed labels for strict ONLY_FULL_GROUP_BY compatibility.
-- Country facts are combined within each group; COUNT(DISTINCT country_id)
-- counts observed countries, and COUNT(weight) includes zero but excludes NULL.
-- SUM(weight) stays NULL when all contributing weights are missing.
-- USD import values and kg weights are summed separately; no gap filling.
-- This validation alternative is not an additional final workload query.
SELECT p.port_code, p.port_name, h.hs2_code, h.hs2_description,
       CONCAT(t.report_year, '-', LPAD(t.report_month, 2, '0')) AS period,
       SUM(f.general_import_value_usd) AS import_value_usd,
       SUM(f.vessel_shipping_weight_kg) AS vessel_weight_kg,
       SUM(f.air_shipping_weight_kg) AS air_weight_kg,
       SUM(f.containerized_vessel_shipping_weight_kg) AS container_weight_kg,
       COUNT(DISTINCT f.country_id) AS observed_country_count,
       COUNT(f.vessel_shipping_weight_kg) AS vessel_weight_observed_count,
       COUNT(f.air_shipping_weight_kg) AS air_weight_observed_count,
       COUNT(f.containerized_vessel_shipping_weight_kg) AS container_weight_observed_count
FROM trade_flows f
JOIN ports p ON p.port_id = f.port_id
JOIN commodities h ON h.commodity_id = f.commodity_id
JOIN time_periods t ON t.period_id = f.period_id
WHERE (%(port_code)s IS NULL OR p.port_code = %(port_code)s)
  AND (%(hs2_code)s IS NULL OR h.hs2_code = %(hs2_code)s)
  AND (t.report_year * 100 + t.report_month) BETWEEN %(start_ym)s AND %(end_ym)s
GROUP BY p.port_code, p.port_name, h.hs2_code, h.hs2_description,
         t.report_year, t.report_month
ORDER BY p.port_code, h.hs2_code, t.report_year, t.report_month;
