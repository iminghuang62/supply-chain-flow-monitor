-- Q7 / 10.7: largest absolute USD forecast-versus-actual differences, with model version.
-- Parameters: explicit model_version, optional port_code/hs2_code, inclusive
-- start_ym/end_ym, row_limit. Unique anomaly/forecast link permits LEFT JOIN without fanout.
-- Prefer the scored actual snapshot; for unscored forecasts use the observed live mart
-- and label it live_mart_unscored. Do not replace a zero snapshot with a different value.
-- Units: USD, UTC forecast timestamp. No grouping; rank ABS(difference), stable keys.
WITH differences AS (
    SELECT f.forecast_id,m.summary_id,p.port_code,p.port_name,h.hs2_code,h.hs2_description,
           CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,f.model_version,
           CASE WHEN a.anomaly_id IS NOT NULL THEN 'scored_snapshot' ELSE 'live_mart_unscored' END AS actual_source,
           CASE WHEN a.anomaly_id IS NOT NULL THEN a.actual_value_snapshot ELSE m.total_general_import_value END AS actual_value_usd,
           m.total_general_import_value AS current_actual_usd,
           CASE WHEN a.anomaly_id IS NOT NULL THEN a.actual_value_snapshot<>m.total_general_import_value ELSE 0 END AS actual_revised,
           f.predicted_value,
           (CASE WHEN a.anomaly_id IS NOT NULL THEN a.actual_value_snapshot ELSE m.total_general_import_value END)-f.predicted_value AS difference_usd,
           f.prediction_lower_bound,f.prediction_upper_bound,f.scored_at AS forecast_scored_at
    FROM flow_forecasts f JOIN port_commodity_monthly m ON m.summary_id=f.summary_id
    LEFT JOIN flow_anomalies a ON a.forecast_id=f.forecast_id
    JOIN ports p ON p.port_id=m.port_id JOIN commodities h ON h.commodity_id=m.commodity_id
    JOIN time_periods t ON t.period_id=m.period_id
    WHERE f.model_version=%(model_version)s
      AND t.report_year*100+t.report_month BETWEEN %(start_ym)s AND %(end_ym)s
      AND (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
)
SELECT * FROM differences
ORDER BY ABS(difference_usd) DESC,port_code,hs2_code,period,forecast_id
LIMIT %(row_limit)s;
