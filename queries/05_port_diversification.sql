-- Q5 / 10.5: rank ports by USD diversification across origin countries OR HS2.
-- Parameters: diversification_dimension='country' or 'commodity', optional
-- port_code/hs2_code, inclusive start_ym/end_ym, row_limit. Facts retain country detail.
-- Group by port-category, then port. HHI=sum(category USD squared)/(total USD)^2;
-- lower HHI ranks first. Effective categories=1/HHI; observed zero categories count
-- as observed but contribute no share. Zero-total ports are excluded as undefined.
-- Units: USD, dimensionless HHI/effective count, percent largest-category share.
WITH category_totals AS (
    SELECT p.port_code,p.port_name,
           CASE WHEN %(diversification_dimension)s='country' THEN c.country_code ELSE h.hs2_code END AS category_code,
           SUM(f.general_import_value_usd) AS category_value_usd
    FROM trade_flows f
    JOIN ports p ON p.port_id=f.port_id JOIN countries c ON c.country_id=f.country_id
    JOIN commodities h ON h.commodity_id=f.commodity_id JOIN time_periods t ON t.period_id=f.period_id
    WHERE (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
      AND t.report_year*100+t.report_month BETWEEN %(start_ym)s AND %(end_ym)s
    GROUP BY p.port_code,p.port_name,category_code
), totals AS (
    SELECT port_code,port_name,SUM(category_value_usd) AS total_import_value_usd,
           COUNT(*) AS observed_category_count,SUM(category_value_usd>0) AS positive_category_count,
           SUM(category_value_usd*category_value_usd) AS sum_squares,
           MAX(category_value_usd) AS largest_value
    FROM category_totals GROUP BY port_code,port_name
)
SELECT port_code,port_name,%(diversification_dimension)s AS diversification_dimension,
       total_import_value_usd,observed_category_count,positive_category_count,
       ROUND(CAST(sum_squares AS DECIMAL(65,30))/NULLIF(total_import_value_usd*total_import_value_usd,0),12) AS hhi_0_to_1,
       ROUND(CAST(total_import_value_usd*total_import_value_usd AS DECIMAL(65,30))/NULLIF(sum_squares,0),12) AS effective_category_count,
       ROUND(CAST(largest_value AS DECIMAL(65,30))*100/NULLIF(total_import_value_usd,0),12) AS largest_category_share_pct
FROM totals WHERE total_import_value_usd>0
ORDER BY hhi_0_to_1,positive_category_count DESC,total_import_value_usd DESC,port_code
LIMIT %(row_limit)s;
