-- Q3 fact-based draft / independent source comparison, not another workload query.
-- Same bound parameters, output, exact-calendar YoY logic and ordering as Q3.
-- Facts are summed across observed countries before the year-to-year join.
WITH monthly AS (
    SELECT p.port_code,p.port_name,h.hs2_code,h.hs2_description,
           t.report_year*12+t.report_month AS month_index,
           t.report_year*100+t.report_month AS ym,
           CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,
           SUM(f.general_import_value_usd) AS import_value_usd
    FROM trade_flows f
    JOIN ports p ON p.port_id=f.port_id
    JOIN commodities h ON h.commodity_id=f.commodity_id
    JOIN time_periods t ON t.period_id=f.period_id
    WHERE (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
      AND t.report_year*100+t.report_month<=%(end_ym)s
    GROUP BY p.port_code,p.port_name,h.hs2_code,h.hs2_description,t.report_year,t.report_month
), changes AS (
    SELECT c.*,b.period AS base_period,b.import_value_usd AS prior_year_import_value_usd,
           c.import_value_usd-b.import_value_usd AS yoy_change_usd,
           ROUND(CAST(c.import_value_usd-b.import_value_usd AS DECIMAL(65,30))*100/NULLIF(b.import_value_usd,0),12) AS yoy_growth_pct
    FROM monthly c JOIN monthly b
      ON b.port_code=c.port_code AND b.hs2_code=c.hs2_code AND b.month_index=c.month_index-12
    WHERE c.ym BETWEEN %(start_ym)s AND %(end_ym)s
)
SELECT port_code,port_name,hs2_code,hs2_description,period,base_period,
       import_value_usd,prior_year_import_value_usd,yoy_change_usd,yoy_growth_pct
FROM changes
WHERE prior_year_import_value_usd>0 AND yoy_change_usd<0
ORDER BY yoy_growth_pct,yoy_change_usd,port_code,hs2_code,period
LIMIT %(row_limit)s;
