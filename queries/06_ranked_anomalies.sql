-- Q6 / 10.6: highest absolute anomaly scores for one selected month/model version.
-- Parameters: selected_ym YYYYMM, explicit model_version, optional port_code/hs2_code,
-- row_limit. Anomalies -> forecasts -> summaries -> three dimensions: no country fanout.
-- Filter flagged rows only; do not mix model versions. USD actual/residual/prediction;
-- signed dimensionless score, UTC scoring time. Historical actual snapshot is authoritative;
-- current actual and revision flag are separate. Rank ABS(score), ABS(residual), stable keys.
SELECT a.anomaly_id,f.forecast_id,m.summary_id,p.port_code,p.port_name,h.hs2_code,h.hs2_description,
       CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,f.model_version,
       a.actual_value_snapshot,m.total_general_import_value AS current_actual_usd,
       (a.actual_value_snapshot<>m.total_general_import_value) AS actual_revised,
       f.predicted_value,a.residual AS residual_usd,a.anomaly_score,a.direction,a.scored_at
FROM flow_anomalies a JOIN flow_forecasts f ON f.forecast_id=a.forecast_id
JOIN port_commodity_monthly m ON m.summary_id=f.summary_id
JOIN ports p ON p.port_id=m.port_id JOIN commodities h ON h.commodity_id=m.commodity_id
JOIN time_periods t ON t.period_id=m.period_id
WHERE a.is_anomaly=1 AND f.model_version=%(model_version)s
  AND t.report_year*100+t.report_month=%(selected_ym)s
  AND (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
  AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
ORDER BY ABS(a.anomaly_score) DESC,ABS(a.residual) DESC,p.port_code,h.hs2_code,period,f.forecast_id
LIMIT %(row_limit)s;
