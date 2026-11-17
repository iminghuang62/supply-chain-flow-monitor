-- Q2 / 10.2: which commodities depend most on one observed origin country?
-- Parameters: port_code/hs2_code (NULL = all), start_ym/end_ym inclusive YYYYMM,
-- row_limit. Population: observed facts in the frozen country selection.
-- Group: HS2-country, across selected ports/months; rank commodities by their
-- largest country's USD share. Ties choose country code ascending and are counted.
-- Units: USD, percent. Zero-total commodities have undefined shares and are
-- excluded; zero country values remain observed. Missing facts are not imputed.
WITH country_totals AS (
    SELECT h.hs2_code,h.hs2_description,c.country_code,c.country_name,
           SUM(f.general_import_value_usd) AS country_value_usd
    FROM trade_flows f
    JOIN ports p ON p.port_id=f.port_id
    JOIN commodities h ON h.commodity_id=f.commodity_id
    JOIN countries c ON c.country_id=f.country_id
    JOIN time_periods t ON t.period_id=f.period_id
    WHERE (%(port_code)s IS NULL OR p.port_code=%(port_code)s)
      AND (%(hs2_code)s IS NULL OR h.hs2_code=%(hs2_code)s)
      AND t.report_year*100+t.report_month BETWEEN %(start_ym)s AND %(end_ym)s
    GROUP BY h.hs2_code,h.hs2_description,c.country_code,c.country_name
), shares AS (
    SELECT country_totals.*,
           SUM(country_value_usd) OVER (PARTITION BY hs2_code) AS total_import_value_usd,
           COUNT(*) OVER (PARTITION BY hs2_code) AS observed_country_count,
           SUM(country_value_usd>0) OVER (PARTITION BY hs2_code) AS positive_country_count,
           MAX(country_value_usd) OVER (PARTITION BY hs2_code) AS largest_country_value,
           ROW_NUMBER() OVER (PARTITION BY hs2_code ORDER BY country_value_usd DESC,country_code) AS country_rank
    FROM country_totals
), ranked AS (
    SELECT shares.*,SUM(country_value_usd=largest_country_value) OVER (PARTITION BY hs2_code) AS top_country_tie_count
    FROM shares
)
SELECT hs2_code,hs2_description,total_import_value_usd,observed_country_count,positive_country_count,
       country_code AS top_country_code,country_name AS top_country_name,
       country_value_usd AS top_country_value_usd,
       ROUND(CAST(country_value_usd AS DECIMAL(65,30))*100/NULLIF(total_import_value_usd,0),12) AS top_country_share_pct,
       top_country_tie_count
FROM ranked
WHERE country_rank=1 AND total_import_value_usd>0
ORDER BY top_country_share_pct DESC,total_import_value_usd DESC,hs2_code
LIMIT %(row_limit)s;
