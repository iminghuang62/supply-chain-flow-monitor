-- Q3 / 10.3: largest percentage YoY import-value declines in observed months.
-- Parameters: port_code/hs2_code NULL=all; inclusive start_ym/end_ym; row_limit.
-- Source: validated monthly mart and dimensions. Exact calendar year join;
-- the base may precede the requested display range. Missing bases are omitted.
-- Only positive bases and negative changes rank; observed current zero is -100%.
-- Units: USD and percent. Sort most negative percent, then dollar change and keys.
-- BEGIN SHARED_MONTHLY_CHANGE
WITH monthly AS (
    SELECT p.port_code,p.port_name,h.hs2_code,h.hs2_description,
           t.report_year*12+t.report_month AS month_index,
           t.report_year*100+t.report_month AS ym,
           CONCAT(t.report_year,'-',LPAD(t.report_month,2,'0')) AS period,
           m.total_general_import_value AS import_value_usd
    FROM port_commodity_monthly m
    JOIN ports p ON p.port_id=m.port_id
    JOIN commodities h ON h.commodity_id=m.commodity_id
    JOIN time_periods t ON t.period_id=m.period_id
    WHERE (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
      AND t.report_year*100+t.report_month<=%(end_ym)s
), changes AS (
    SELECT c.*,b.period AS base_period,b.import_value_usd AS prior_year_import_value_usd,
           c.import_value_usd-b.import_value_usd AS yoy_change_usd,
           ROUND(CAST(c.import_value_usd-b.import_value_usd AS DECIMAL(65,30))*100/NULLIF(b.import_value_usd,0),12) AS yoy_growth_pct
    FROM monthly c JOIN monthly b
      ON b.port_code=c.port_code AND b.hs2_code=c.hs2_code AND b.month_index=c.month_index-12
    WHERE c.ym BETWEEN %(start_ym)s AND %(end_ym)s
)
-- END SHARED_MONTHLY_CHANGE
SELECT port_code,port_name,hs2_code,hs2_description,period,base_period,
       import_value_usd,prior_year_import_value_usd,yoy_change_usd,yoy_growth_pct
FROM changes
WHERE prior_year_import_value_usd>0 AND yoy_change_usd<0
ORDER BY yoy_growth_pct,yoy_change_usd,port_code,hs2_code,period
LIMIT %(row_limit)s;
