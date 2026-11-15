-- Q4 / 10.4: maximal runs of at least minimum_streak (default 3) consecutive
-- calendar months with negative YoY growth. Reuses Q3's identical change CTE.
-- Same parameters as Q3 plus minimum_streak. Runs must lie inside display range.
-- A missing current/base month or a non-decline breaks the run, not bridges it.
-- Group: port-HS2 and calendar gaps/islands key. Units: months and percent.
-- Sort longest run, worst percentage decline, then port/HS2/start for stable ties.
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
, declining AS (
    SELECT changes.*,month_index-ROW_NUMBER() OVER (PARTITION BY port_code,hs2_code ORDER BY month_index) AS island
    FROM changes WHERE prior_year_import_value_usd>0 AND yoy_change_usd<0
)
SELECT port_code,port_name,hs2_code,hs2_description,MIN(period) AS decline_start,MAX(period) AS decline_end,
       COUNT(*) AS consecutive_months,MIN(yoy_growth_pct) AS worst_yoy_growth_pct,
       ROUND(AVG(yoy_growth_pct),12) AS mean_yoy_growth_pct
FROM declining
GROUP BY port_code,port_name,hs2_code,hs2_description,island
HAVING COUNT(*)>=%(minimum_streak)s
ORDER BY consecutive_months DESC,worst_yoy_growth_pct,port_code,hs2_code,decline_start
LIMIT %(row_limit)s;
