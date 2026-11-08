# Census measures and units

This dictionary defines the value, shipping-weight, identifier, and date fields
for the Supply Chain Flow Monitor's Census `imports/porths` endpoint. Store
reported values in their source units and keep vessel, air, and containerized
vessel weights in separate columns. Use the frozen scope v1 membership for all
2019–2025 MVP months.

## Reporting grain and periods

The intended monthly fact grain is **one port × origin country × HS2 group ×
reporting month**. Its natural business key is
`PORT, CTY_CODE, I_COMMODITY, YEAR, MONTH` after detail-level cleaning.
`SUMMARY_LVL=DET` and `COMM_LVL=HS2` identify the requested levels. Country
total rows (`CTY_CODE='-'`) are used separately for selection/reconciliation
and do not belong in the individual-country fact table.

`_MO` fields describe the named month. `_YR` fields total January through the
reporting month and reset each calendar year. A December YTD value
represents the full year; never sum all 12 monthly YTD observations. The country
selection uses December `GEN_VAL_YR`, reconciled to the corresponding 12-month
`GEN_VAL_MO` sum. Monthly fact and modeling columns use `_MO` data.

The full endpoint field inventory and period labels are documented in the
[Census API metadata](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html).
Query levels and total-row conventions are described in the
[trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).

## Value and weight measures

The table covers all **14 numeric value/weight fields** published by this
endpoint: seven monthly measures and their seven YTD counterparts.

| Monthly API field | YTD API field | Source unit | Definition |
| --- | --- | --- | --- |
| `GEN_VAL_MO` | `GEN_VAL_YR` | USD | General import value, all transportation modes |
| `VES_VAL_MO` | `VES_VAL_YR` | USD | Vessel import value |
| `AIR_VAL_MO` | `AIR_VAL_YR` | USD | Air import value |
| `CNT_VAL_MO` | `CNT_VAL_YR` | USD | Containerized-vessel import value; overlaps vessel value |
| `VES_WGT_MO` | `VES_WGT_YR` | kg | Gross vessel shipping weight |
| `AIR_WGT_MO` | `AIR_WGT_YR` | kg | Gross air shipping weight |
| `CNT_WGT_MO` | `CNT_WGT_YR` | kg | Gross containerized-vessel shipping weight; overlaps vessel weight |

Field names and integer types follow the
[endpoint's variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.json).

### What the value represents

General imports cover physical arrivals, including goods entering bonded
warehouses and foreign-trade zones. Customs valuation excludes U.S. import
duties and international freight, insurance, and related transport charges.
It is not a landed-cost measure. See the Census definitions of
[general imports and customs value](https://www.census.gov/foreign-trade/reference/definitions/index.html).

Project policy: retain the reported whole-dollar amounts without rescaling.
For example, `1000000` means USD 1,000,000, not USD 1,000,000,000. Any later
inflation adjustment or seasonal transformation must have a separate name,
method, and source; it must not overwrite the reported-value column.

### What the weight represents

Shipping weight is gross kilograms including normal packaging and moisture;
substantial outer cargo containers are excluded. These import statistics
provide shipping-weight measures for vessel and air traffic, with reporting
coverage limitations. They do not supply a matching total weight for every
land-transport shipment. See the
[port methodology's shipping-weight definition](https://www2.census.gov/programs-surveys/trade/reference/guides/methodology/port.html).

Containerized-vessel fields describe a portion of vessel traffic. A kilogram
is a mass unit: `CNT_WGT_MO` is not a container count or a TEU count. Census
also notes limitations in identifying containerized imports entering trade
zones; treat containerization ratios as ratios of reported measures. See
[Census containerized-shipment definitions](https://www.census.gov/foreign-trade/reference/definitions/index.html).

## MVP collection status

| Field or family | Status in this project |
| --- | --- |
| `GEN_VAL_MO` | Collected in the original sample and port/HS2 selection; required for monthly facts |
| `VES_WGT_MO`, `AIR_WGT_MO` | Collected in the original sample; required for monthly facts |
| `CNT_WGT_MO` | Required by the monthly extractor; collected in the verified January 2019 pilot |
| `GEN_VAL_YR` | Used as December full-year value in country selection, reconciled to monthly values |
| `VES_VAL_*`, `AIR_VAL_*`, `CNT_VAL_*` | Available endpoint measures, not currently requested; optional future additions |
| `VES_WGT_YR`, `AIR_WGT_YR`, `CNT_WGT_YR` | Available YTD measures, not currently requested |

The existing root sample files and archived fixtures under `data/raw/`,
`data/processed/`, and `reports/` retain the original response. They **do not
contain `CNT_WGT_MO`**. Adding a request field does not backfill those files.
The new monthly pilot is stored separately under `data/raw/mvp_v1/` and
`data/processed/mvp_v1/`, with all four measures. The archived fixtures were
not refreshed or backfilled. The complete historical run is still pending.

The archived manual sample and ranking caches are source/selection evidence,
not the completed frozen MVP fact table. `pipeline.extract_mvp` restricts API
predicates and validates frozen port, HS2, and country membership before
saving each batch. Its CSVs preserve exact integers, missing weights as blank
values with quality flags, and source-reported zeros as zero. No-data responses
produce an explicit no-data status and a header-only CSV, not fabricated zeros.

The monthly measure contract implemented by the extractor is:

```python
MONTHLY_MEASURES = [
    "GEN_VAL_MO",
    "VES_WGT_MO",
    "AIR_WGT_MO",
    "CNT_WGT_MO",
]
```

Request those fields alongside the necessary identifiers and reporting dates.
The selection scripts intentionally request value-only fields; they are not
weight datasets. Optional endpoint fields in the inventory above are not a
claim that they have already been acquired.

## Monthly storage names and numeric policy

These monthly fact columns are defined in the Phase 3 CREATE scripts.
This document describes the schema; editing it does not execute SQL.

| API field | Database column | Storage unit |
| --- | --- | --- |
| `GEN_VAL_MO` | `general_import_value_usd` | USD |
| `VES_WGT_MO` | `vessel_shipping_weight_kg` | kg |
| `AIR_WGT_MO` | `air_shipping_weight_kg` | kg |
| `CNT_WGT_MO` | `containerized_vessel_shipping_weight_kg` | kg |

- Parse valid whole-number source strings using Python `int`, not binary
  floating-point values. API measure metadata specifies integer values.
- Use exact MySQL storage such as `DECIMAL(20,0)` for these columns.
  Permit SQL `NULL` when a measure is unavailable, or reject/flag the row under
  an explicit required-field rule. Do not replace a missing measure with zero.
- Check nonnegativity and numeric bounds before loading. Preserve the raw token
  and a quality reason when parsing fails; do not silently round an unexpected
  fractional value. Review aggregate precision before building larger marts.
- Keep YTD data separate and name any persisted YTD column with a `ytd_`
  prefix. Do not put `GEN_VAL_YR` into a monthly-value column.

`DECIMAL` precision and scale are described in the
[MySQL 8.4 exact-value documentation](https://dev.mysql.com/doc/refman/8.4/en/fixed-point-types.html).
No DDL is executed by this dictionary.

For optional mode-value columns, use `vessel_import_value_usd`,
`air_import_value_usd`, and `containerized_vessel_import_value_usd` if acquired.
Use corresponding `ytd_` names for cumulative fields.

## Aggregation and derived-metric rules

1. Sum each monthly measure only across unique, non-overlapping detail rows
   at compatible levels and source units. Enforce the business key before
   aggregation. Keep the same frozen members throughout the full MVP.
2. Keep USD and kg separate. Never add value and weight or store them in a
   generic combined measure.
3. Do not add containerized-vessel value/weight to vessel value/weight: those
   populations overlap. Avoid a generic `shipping_weight` column that sums the
   three weight fields. Vessel-plus-air is also not an all-mode weight measure.
4. A port-HS2-month mart should aggregate each of the four monthly fact measures
   independently across the frozen origin countries, retaining four columns.
5. Sum monthly amounts across months for period totals. Compare a December YTD
   value with the same year's monthly sum when the scope and data vintage match.
6. Preserve reported numeric zero as distinct from an absent field or missing
   observation. Investigate coverage and suppression before interpreting zero
   weight as no trade. Missing observations require an explicit policy.
7. For derived value per kg, use matching modes and reporting coverage, with a
   positive denominator. Total `GEN_VAL_MO` divided by vessel-only weight is not
   automatically a comparable price measure. Optional matching mode-value
   fields must be collected before using them in such a ratio.
8. Treat `CNT_WGT_MO > VES_WGT_MO` or analogous value inconsistencies as quality
   flags for source/coverage review. Do not silently clip the numerator, invent
   zero values, or impose an unexplained correction.

Port confidentiality measures can suppress or relocate published value and
weight, and reporting errors can affect transportation attribution. This limits
interpretation of individual ports and ratios. See the
[port disclosure and data-quality notes](https://www2.census.gov/programs-surveys/trade/reference/guides/methodology/port.html).

### Presentation conversions

Keep source-unit columns intact and create explicitly labeled display values:

| Display measure | Calculation | Label |
| --- | --- | --- |
| Import value in millions | `general_import_value_usd / 1_000_000` | USD millions |
| Import value in billions | `general_import_value_usd / 1_000_000_000` | USD billions |
| Vessel weight in metric tonnes | `vessel_shipping_weight_kg / 1_000` | Vessel shipping weight, metric tonnes |
| Air weight in metric tonnes | `air_shipping_weight_kg / 1_000` | Air shipping weight, metric tonnes |
| Containerized-vessel weight in metric tonnes | `containerized_vessel_shipping_weight_kg / 1_000` | Containerized-vessel shipping weight, metric tonnes |

Use these unit labels on dashboard axes, tooltips, query results, and exports.
An import-value forecast/anomaly score should identify its underlying USD
measure; a weight model should identify the mode and kg unit separately.

## Identifiers, dimensions, and lineage fields

The remaining 14 endpoint fields are not additive value/weight measures,
even when the API metadata groups some of them under the concept "Measures."

| API field | Interpretation and project handling |
| --- | --- |
| `PORT` | Four-character Census port code; string identifier |
| `PORT_NAME` | Port description; not the stable identifier |
| `CTY_CODE` | Four-character country/area code for detail rows; `-` denotes the all-country total |
| `CTY_NAME` | Country/area description; not a measure or business-key substitute |
| `I_COMMODITY` | Commodity code; exactly two characters in this HS2 MVP; preserve leading zeros |
| `I_COMMODITY_LDESC` | Long commodity description; retain alongside the code as appropriate |
| `I_COMMODITY_SDESC` | Short commodity description, if requested |
| `COMM_LVL` | Commodity aggregation level; require `HS2` for MVP facts |
| `SUMMARY_LVL` | `DET` for detail/total-country records; `CGP` identifies country groupings |
| `SUMMARY_LVL2` | Additional source summary metadata, if requested; not part of the fact business key |
| `time` | Reporting month in this workflow, `YYYY-MM`; a query predicate and returned period |
| `YEAR` | Four-character reporting year; combine with month to identify the period |
| `MONTH` | Two-character reporting month; preserve `01` through `12` |
| `LAST_UPDATE` | Source revision-date metadata; retain the raw value and parse a date when valid |

`LAST_UPDATE` is different from the trade reporting month and local retrieval
timestamp. Preserve source-file lineage and the retrieval timestamp separately.
Normalize repeated API header names only after verifying that their values
agree; the archived sample preserves repeated columns from its original query.

Endpoint fields, description lengths, and source types are listed in the
[Census metadata](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.json).
The identifier rows are this project's handling policy, not numeric-unit claims.

## Phase 3 — MySQL table dictionary

本節以隨附的 `database/Create/01_...sql` 至 `12_...sql` 為依據；不是對使用者目前資料庫的完整反向驗證。若 SQL 曾手動修改，請以實際 `SHOW CREATE TABLE` 再核對。

所有表使用 InnoDB、utf8mb4；自動時間欄位使用 (UTC_TIMESTAMP(6)) 預設值。DATETIME 本身不儲存時區；載入連線使用 pipeline.mysql_connection.connect_project_database() 設為 UTC，外部時間用 mysql_utc() 轉換後寫入。除自動遞增欄位外，無明確 DEFAULT 的 NOT NULL 欄位由載入程式提供。NULL 與 0 不同；可空且無明確 DEFAULT 的欄位省略時為 NULL。所有外鍵未指定級聯，採預設限制行為。

凍結範圍：2019-01 至 2025-12、15 港口、20 HS2、恰好 15 國家。SHA-256：`5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`。維度成員與年份範圍仍須由載入程式依凍結設定驗證，DDL 不會自動限制到這份名單。


### 01. `ports` — 港口維度

建表檔：`database/Create/01_create_ports.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `port_id` | `INT UNSIGNED` | 否 | AUTO_INCREMENT | 港口內部識別碼 |
| `port_code` | `CHAR(4)` | 否 | 無；必須提供 | Census 四字元港口代碼，保留前導零 |
| `port_name` | `VARCHAR(255)` | 否 | 無；必須提供 | 港口名稱 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (port_id),
CONSTRAINT uq_ports_code UNIQUE (port_code)
```


### 02. `countries` — 國家／地區維度

建表檔：`database/Create/02_create_countries.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `country_id` | `INT UNSIGNED` | 否 | AUTO_INCREMENT | 國家／地區內部識別碼 |
| `country_code` | `CHAR(4)` | 否 | 無；必須提供 | Census 四字元國家／地區代碼，保留前導零 |
| `country_name` | `VARCHAR(255)` | 否 | 無；必須提供 | 國家／地區名稱 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (country_id),
CONSTRAINT uq_countries_code UNIQUE (country_code)
```


### 03. `commodities` — HS2 商品群維度

建表檔：`database/Create/03_create_commodities.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `commodity_id` | `INT UNSIGNED` | 否 | AUTO_INCREMENT | HS2 商品群內部識別碼 |
| `hs2_code` | `CHAR(2)` | 否 | 無；必須提供 | 兩字元 HS2 代碼，保留前導零 |
| `hs2_description` | `TEXT` | 否 | 無；必須提供 | HS2 商品群說明 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (commodity_id),
CONSTRAINT uq_commodities_code UNIQUE (hs2_code)
```


### 04. `time_periods` — 報告月份維度

建表檔：`database/Create/04_create_time_periods.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `period_id` | `INT UNSIGNED` | 否 | AUTO_INCREMENT | 報告月份內部識別碼 |
| `report_year` | `SMALLINT UNSIGNED` | 否 | 無；必須提供 | 報告年度；DDL 允許 1900–9999，MVP 限定 2019–2025 |
| `report_month` | `TINYINT UNSIGNED` | 否 | 無；必須提供 | 報告月份 1–12 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (period_id),
CONSTRAINT uq_time_year_month UNIQUE (report_year, report_month),
    CONSTRAINT chk_time_month CHECK (report_month BETWEEN 1 AND 12),
    CONSTRAINT chk_time_year CHECK (report_year BETWEEN 1900 AND 9999)
```


### 05. `pipeline_runs` — 管線執行與凍結範圍追蹤

建表檔：`database/Create/05_create_pipeline_runs.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `run_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 管線執行識別碼 |
| `pipeline_name` | `VARCHAR(100)` | 否 | 無；必須提供 | 管線名稱 |
| `scope_version` | `VARCHAR(30)` | 否 | 無；必須提供 | 執行使用的凍結範圍版本 |
| `scope_sha256` | `CHAR(64)` | 否 | 無；必須提供 | 凍結範圍 SHA-256；載入前比對設定，不重新計算或改寫設定 |
| `started_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 執行開始時間（UTC） |
| `finished_at` | `DATETIME(6)` | 是 | 未明訂（可空欄位為 NULL） | 執行結束時間（UTC）；執行中可空 |
| `status` | `ENUM('running', 'success', 'failed')` | 否 | 'running' | 狀態；合法值見型別 |
| `error_message` | `TEXT` | 是 | 未明訂（可空欄位為 NULL） | 執行失敗原因 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (run_id),
CONSTRAINT chk_runs_timestamps CHECK (finished_at IS NULL OR finished_at >= started_at)
```


### 06. `source_files` — 原始來源與擷取追蹤

建表檔：`database/Create/06_create_source_files.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `source_file_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 來源檔案識別碼 |
| `run_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 管線執行識別碼 |
| `file_path` | `VARCHAR(512)` | 否 | 無；必須提供 | 來源檔案路徑 |
| `endpoint` | `VARCHAR(512)` | 否 | 無；必須提供 | API 端點；不得儲存 API 金鑰 |
| `request_parameters` | `JSON` | 否 | 無；必須提供 | 請求參數 JSON；記錄範圍與條件，排除 API 金鑰等秘密 |
| `retrieved_at` | `DATETIME(6)` | 否 | 無；必須提供 | 來源擷取時間（UTC） |
| `source_last_update` | `VARCHAR(64)` | 是 | 未明訂（可空欄位為 NULL） | 來源 LAST_UPDATE 原始文字；保留 0，不強制轉日期 |
| `payload_sha256` | `CHAR(64)` | 否 | 無；必須提供 | 原始回應內容 SHA-256 |
| `response_size_bytes` | `BIGINT UNSIGNED` | 是 | 未明訂（可空欄位為 NULL） | 原始 HTTP 回應大小（bytes）；未量測時為 NULL，不以儲存的 JSON 檔案大小或 0 代替 |
| `http_status` | `SMALLINT UNSIGNED` | 否 | 無；必須提供 | HTTP 狀態碼 100–599 |
| `raw_row_count` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 原始資料列數，不含標題列 |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (source_file_id),
CONSTRAINT uq_source_run_path UNIQUE (run_id, file_path),
    -- Explicit unique parent key for the quality-result composite foreign key.
    CONSTRAINT uq_source_id_run UNIQUE (source_file_id, run_id),
    CONSTRAINT fk_source_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    CONSTRAINT chk_source_http_status CHECK (http_status BETWEEN 100 AND 599)
```


### 07. `trade_flows` — 港口 × 國家 × HS2 × 月份觀測

建表檔：`database/Create/07_create_trade_flows.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `flow_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 月度貿易觀測識別碼；不是單筆交易編號 |
| `port_id` | `INT UNSIGNED` | 否 | 無；必須提供 | 港口內部識別碼 |
| `country_id` | `INT UNSIGNED` | 否 | 無；必須提供 | 國家／地區內部識別碼 |
| `commodity_id` | `INT UNSIGNED` | 否 | 無；必須提供 | HS2 商品群內部識別碼 |
| `period_id` | `INT UNSIGNED` | 否 | 無；必須提供 | 報告月份內部識別碼 |
| `source_file_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 來源檔案識別碼 |
| `general_import_value_usd` | `DECIMAL(20, 0)` | 否 | 無；必須提供 | 該港口、國家、HS2、月份的一般進口金額（整數 USD） |
| `vessel_shipping_weight_kg` | `DECIMAL(20, 0)` | 是 | 未明訂（可空欄位為 NULL） | 船運毛重（整數 kg）；未知為 NULL |
| `air_shipping_weight_kg` | `DECIMAL(20, 0)` | 是 | 未明訂（可空欄位為 NULL） | 空運毛重（整數 kg）；未知為 NULL |
| `containerized_vessel_shipping_weight_kg` | `DECIMAL(20, 0)` | 是 | 未明訂（可空欄位為 NULL） | 貨櫃船運毛重（整數 kg）；與船運重疊，未知為 NULL |
| `loaded_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 載入時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (flow_id),
CONSTRAINT uq_trade_business_key UNIQUE (port_id, country_id, commodity_id, period_id),
    CONSTRAINT fk_trade_port FOREIGN KEY (port_id) REFERENCES ports (port_id),
    CONSTRAINT fk_trade_country FOREIGN KEY (country_id) REFERENCES countries (country_id),
    CONSTRAINT fk_trade_commodity FOREIGN KEY (commodity_id) REFERENCES commodities (commodity_id),
    CONSTRAINT fk_trade_period FOREIGN KEY (period_id) REFERENCES time_periods (period_id),
    CONSTRAINT fk_trade_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id),
    CONSTRAINT chk_trade_value CHECK (general_import_value_usd >= 0),
    CONSTRAINT chk_trade_vessel_weight CHECK (vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_trade_air_weight CHECK (air_shipping_weight_kg >= 0),
    CONSTRAINT chk_trade_container_weight CHECK (containerized_vessel_shipping_weight_kg >= 0)
```


### 08. `port_commodity_monthly` — 港口 × HS2 × 月份衍生彙總

建表檔：`database/Create/08_create_port_commodity_monthly.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `summary_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 港口 × HS2 × 月份彙總識別碼 |
| `port_id` | `INT UNSIGNED` | 否 | 無；必須提供 | 港口內部識別碼 |
| `commodity_id` | `INT UNSIGNED` | 否 | 無；必須提供 | HS2 商品群內部識別碼 |
| `period_id` | `INT UNSIGNED` | 否 | 無；必須提供 | 報告月份內部識別碼 |
| `total_general_import_value` | `DECIMAL(24, 0)` | 否 | 無；必須提供 | 凍結國家範圍內已觀測進口金額合計（整數 USD） |
| `total_vessel_shipping_weight_kg` | `DECIMAL(24, 0)` | 是 | 未明訂（可空欄位為 NULL） | 已觀測船運重量合計（整數 kg） |
| `total_air_shipping_weight_kg` | `DECIMAL(24, 0)` | 是 | 未明訂（可空欄位為 NULL） | 已觀測空運重量合計（整數 kg） |
| `total_containerized_vessel_shipping_weight_kg` | `DECIMAL(24, 0)` | 是 | 未明訂（可空欄位為 NULL） | 已觀測貨櫃船運重量合計（整數 kg），與船運重疊 |
| `observed_country_count` | `TINYINT UNSIGNED` | 否 | 無；必須提供 | 具有有效金額觀測的國家數（1–15） |
| `vessel_weight_observed_count` | `TINYINT UNSIGNED` | 否 | 無；必須提供 | 船運重量非 NULL 的國家數；零值也算觀測 |
| `air_weight_observed_count` | `TINYINT UNSIGNED` | 否 | 無；必須提供 | 空運重量非 NULL 的國家數；零值也算觀測 |
| `container_weight_observed_count` | `TINYINT UNSIGNED` | 否 | 無；必須提供 | 貨櫃重量非 NULL 的國家數；零值也算觀測 |
| `refreshed_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 彙總更新時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (summary_id),
CONSTRAINT uq_monthly_business_key UNIQUE (port_id, commodity_id, period_id),
    CONSTRAINT fk_monthly_port FOREIGN KEY (port_id) REFERENCES ports (port_id),
    CONSTRAINT fk_monthly_commodity FOREIGN KEY (commodity_id) REFERENCES commodities (commodity_id),
    CONSTRAINT fk_monthly_period FOREIGN KEY (period_id) REFERENCES time_periods (period_id),
    CONSTRAINT chk_monthly_value CHECK (total_general_import_value >= 0),
    CONSTRAINT chk_monthly_vessel CHECK (total_vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_air CHECK (total_air_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_container CHECK (total_containerized_vessel_shipping_weight_kg >= 0),
    CONSTRAINT chk_monthly_countries CHECK (observed_country_count BETWEEN 1 AND 15),
    CONSTRAINT chk_monthly_weight_counts CHECK (
        vessel_weight_observed_count <= observed_country_count
        AND air_weight_observed_count <= observed_country_count
        AND container_weight_observed_count <= observed_country_count
    ),
    CONSTRAINT chk_monthly_vessel_observation CHECK (
        (vessel_weight_observed_count = 0 AND total_vessel_shipping_weight_kg IS NULL)
        OR (vessel_weight_observed_count > 0 AND total_vessel_shipping_weight_kg IS NOT NULL)
    ),
    CONSTRAINT chk_monthly_air_observation CHECK (
        (air_weight_observed_count = 0 AND total_air_shipping_weight_kg IS NULL)
        OR (air_weight_observed_count > 0 AND total_air_shipping_weight_kg IS NOT NULL)
    ),
    CONSTRAINT chk_monthly_container_observation CHECK (
        (container_weight_observed_count = 0 AND total_containerized_vessel_shipping_weight_kg IS NULL)
        OR (container_weight_observed_count > 0 AND total_containerized_vessel_shipping_weight_kg IS NOT NULL)
    )
```


### 09. `flow_forecasts` — 月度進口金額預測

建表檔：`database/Create/09_create_flow_forecasts.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `forecast_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 預測識別碼 |
| `summary_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 港口 × HS2 × 月份彙總識別碼 |
| `model_version` | `VARCHAR(100)` | 否 | 無；必須提供 | 模型版本；相同彙總與版本只留一筆預測 |
| `predicted_value` | `DECIMAL(24, 2)` | 否 | 無；必須提供 | 月度一般進口金額預測（USD，兩位小數） |
| `prediction_lower_bound` | `DECIMAL(24, 2)` | 是 | 未明訂（可空欄位為 NULL） | 預測區間下界（USD，兩位小數） |
| `prediction_upper_bound` | `DECIMAL(24, 2)` | 是 | 未明訂（可空欄位為 NULL） | 預測區間上界（USD，兩位小數） |
| `scored_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 預測／異常評分時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (forecast_id),
CONSTRAINT uq_forecast_summary_model UNIQUE (summary_id, model_version),
    CONSTRAINT fk_forecast_summary FOREIGN KEY (summary_id) REFERENCES port_commodity_monthly (summary_id),
    CONSTRAINT chk_forecast_bound_pair CHECK (
        (prediction_lower_bound IS NULL AND prediction_upper_bound IS NULL)
        OR (prediction_lower_bound IS NOT NULL AND prediction_upper_bound IS NOT NULL)
    ),
    CONSTRAINT chk_forecast_bound_order CHECK (prediction_lower_bound <= prediction_upper_bound)
```


### 10. `flow_anomalies` — 預測對應的異常判定

建表檔：`database/Create/10_create_flow_anomalies.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `anomaly_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 異常評分識別碼 |
| `forecast_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 預測識別碼 |
| `actual_value_snapshot` | `DECIMAL(24, 0)` | 否 | 無；必須提供 | 評分當下的實際金額快照（整數 USD），不隨後續修訂改變 |
| `residual` | `DECIMAL(24, 2)` | 否 | 無；必須提供 | 實際金額減預測金額（USD）；由應用程式計算 |
| `anomaly_score` | `DOUBLE` | 否 | 無；必須提供 | 異常分數；定義及尺度由模型版本說明，DDL 未限制正負 |
| `direction` | `ENUM('high', 'low', 'normal')` | 否 | 無；必須提供 | high／low／normal；方向判定由模型規則定義 |
| `is_anomaly` | `BOOLEAN` | 否 | 無；必須提供 | 是否異常（0 或 1） |
| `scored_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 預測／異常評分時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (anomaly_id),
CONSTRAINT uq_anomaly_forecast UNIQUE (forecast_id),
    CONSTRAINT fk_anomaly_forecast FOREIGN KEY (forecast_id) REFERENCES flow_forecasts (forecast_id),
    CONSTRAINT chk_anomaly_actual CHECK (actual_value_snapshot >= 0),
    CONSTRAINT chk_anomaly_boolean CHECK (is_anomaly IN (0, 1)),
    CONSTRAINT chk_anomaly_direction CHECK (
        (is_anomaly = 0 AND direction = 'normal')
        OR (is_anomaly = 1 AND direction IN ('high', 'low'))
    ),
    -- A normal observation may have a nonzero residual below the model threshold.
    CONSTRAINT chk_anomaly_residual_direction CHECK (
        direction = 'normal'
        OR (direction = 'high' AND residual > 0)
        OR (direction = 'low' AND residual < 0)
    )
```


### 11. `data_quality_results` — 管線與來源的品質檢查結果

建表檔：`database/Create/11_create_data_quality_results.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `quality_result_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 資料品質檢查結果識別碼 |
| `run_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 管線執行識別碼 |
| `source_file_id` | `BIGINT UNSIGNED` | 是 | 未明訂（可空欄位為 NULL） | 來源檔案識別碼 |
| `rule_name` | `VARCHAR(100)` | 否 | 無；必須提供 | 品質檢查規則名稱 |
| `status` | `ENUM('pass', 'warning', 'fail')` | 否 | 無；必須提供 | 狀態；合法值見型別 |
| `affected_rows` | `BIGINT UNSIGNED` | 否 | 0 | 受影響列數 |
| `details` | `TEXT` | 是 | 未明訂（可空欄位為 NULL） | 檢查細節 |
| `checked_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 檢查時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (quality_result_id),
CONSTRAINT fk_quality_run FOREIGN KEY (run_id) REFERENCES pipeline_runs (run_id),
    -- NULL source_file_id still permits checks covering an entire valid run.
    CONSTRAINT fk_quality_source_run FOREIGN KEY (source_file_id, run_id)
        REFERENCES source_files (source_file_id, run_id)
```


### 12. `rejected_records` — 來源資料的拒收紀錄

建表檔：`database/Create/12_create_rejected_records.sql`

| 欄位 | MySQL 型別 | 可為 NULL | 預設／自動產生 | 意義／單位 |
| --- | --- | --- | --- | --- |
| `rejected_record_id` | `BIGINT UNSIGNED` | 否 | AUTO_INCREMENT | 拒收紀錄識別碼 |
| `source_file_id` | `BIGINT UNSIGNED` | 否 | 無；必須提供 | 來源檔案識別碼 |
| `raw_record` | `JSON` | 否 | 無；必須提供 | 被拒收資料的原始 JSON |
| `rejection_reason` | `TEXT` | 否 | 無；必須提供 | 拒收原因 |
| `rejected_at` | `DATETIME(6)` | 否 | (UTC_TIMESTAMP(6)) | 拒收時間（UTC） |

約束（逐字取自建表 SQL）：

```sql
PRIMARY KEY (rejected_record_id),
CONSTRAINT fk_rejected_source FOREIGN KEY (source_file_id) REFERENCES source_files (source_file_id)
```


### 載入與彙總契約

- `trade_flows` 的一列是月度彙總觀測，不是逐筆進口交易。以四個維度 ID 的組合防止重複。
- `port_commodity_monthly` 由有效貿易觀測按港口、HS2、月份彙總，與 `trade_flows` 沒有直接外鍵。缺少國家組合不補零。各重量觀測數為 0 時總重必須為 NULL；大於 0 時總重必須非 NULL，已報告零值仍算有效觀測。三種重量皆由 CHECK 約束驗證。
- `flow_forecasts.summary_id` 連到目標月份彙總；要對尚無實際金額的未來月份預測，目前 NOT NULL 的彙總金額設計需要先協議調整，不能為了建目標列而填入假零。本次僅記錄此待決事項，未修改 SQL。
- `data_quality_results.source_file_id` 可為 NULL，用於整次執行的檢查；若有來源檔案，複合外鍵 (source_file_id, run_id) 強制它屬於相同執行。source_files 的 uq_source_id_run 提供對應唯一鍵。
- `pipeline/load_pilot.py` 已實作 Phase 4 的 manifest 驗證及 staging → dimensions → trade_flows 載入。`source_files` 記錄來源 LAST_UPDATE；`trade_flows` 透過 source_file_id 保留來源。CSV 的 quality_flags 及來源更新 token 記錄於品質檢查結果；scope_version／scope_sha256 寫入執行紀錄。HTTP response_size_bytes 未量測時為 NULL，儲存檔案 bytes 另記錄於載入稽核。
- `flow_anomalies` 每筆預測至多一筆評分。CHECK 強制 high 的 residual > 0、low 的 residual < 0；normal 可有未超過模型門檻的非零 residual。Phase 9 程式仍須計算 actual_value_snapshot - predicted_value，並依模型版本的分數與門檻決定是否異常。
- `stage_trade_flows` 是 Phase 4 的操作暫存表，保留每次 run/source 的已驗證列；不算第 13 張永久概念表。透過 (source_file_id, run_id) 參照 source_files，供 staging → dimensions → trade_flows 載入及稽核使用。


### 目前驗證紀錄

Phase 3 以 MySQL Community Server 8.4.11 的獨立暫存實例驗證全新建表與舊版遷移；測試涵蓋 NULL／零重量、執行與來源一致性、異常方向、非 UTC 連線下的預設時間、既有資料保留及原有唯一鍵／外鍵／JSON 約束，當時未改動使用者資料庫。Phase 4.4 的 loader、整批 rollback、既有值衝突及真實 pilot 均通過獨立暫存實例測試；使用者完成本機 schema 建立後，已成功載入 2,234 筆唯一 trade_flows，四種 measure 與檔案完全一致。詳細紀錄見 reports/phase4_load_verification.md；執行方式見 database/README.md。ER 圖與正規化說明仍需另行完成。


### Existing databases

Use `database/Migrations/001_phase3_preflight.sql` to check an original Phase 3 database before applying `001_phase3_integrity.sql` once. Fresh databases use the corrected CREATE files only. The migration preserves stored values; it does not reinterpret historical timestamp zones. See [database setup and upgrade instructions](database/README.md).
