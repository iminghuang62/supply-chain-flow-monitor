import csv
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import requests


API_URL = (
    "https://api.census.gov/data/timeseries/"
    "intltrade/imports/porths"
)

API_KEY = os.getenv("CENSUS_API_KEY")

if not API_KEY:
    raise RuntimeError(
        "CENSUS_API_KEY is not set. "
        "Set your replacement key before running this script."
    )

# One sample partition:
# one month × one port × one HS2 commodity
SAMPLE_MONTH = "2025-01"
SAMPLE_PORT = "2704"
SAMPLE_HS2 = "84"

FIELDS = [
    "PORT",
    "PORT_NAME",
    "CTY_CODE",
    "CTY_NAME",
    "I_COMMODITY",
    "I_COMMODITY_LDESC",
    "COMM_LVL",
    "SUMMARY_LVL",
    "GEN_VAL_MO",
    "VES_WGT_MO",
    "AIR_WGT_MO",
    "LAST_UPDATE",
    "YEAR",
    "MONTH",
]

params = {
    "get": ",".join(FIELDS),
    "time": SAMPLE_MONTH,
    "PORT": SAMPLE_PORT,
    "I_COMMODITY": SAMPLE_HS2,
    "COMM_LVL": "HS2",
    "SUMMARY_LVL": "DET",
    "key": API_KEY,
}

print("Sending authenticated Census API request...")

start = time.perf_counter()

try:
    response = requests.get(
        API_URL,
        params=params,
        timeout=60,
    )
except requests.RequestException as error:
    print(f"Request failed: {type(error).__name__}")
    sys.exit(1)

elapsed_seconds = time.perf_counter() - start

# Avoid printing the complete request URL because it contains the API key.
if response.status_code != 200:
    print(f"API returned HTTP status {response.status_code}")
    print(response.text[:500])
    sys.exit(1)

response_size_bytes = len(response.content)

try:
    payload = response.json()
except requests.exceptions.JSONDecodeError:
    print("The API response was not valid JSON.")
    print(response.text[:500])
    sys.exit(1)

if not payload or len(payload) < 2:
    print("The API returned no data rows.")
    sys.exit(1)

headers = payload[0]

records = [
    dict(zip(headers, row))
    for row in payload[1:]
]

expected_fields = set(FIELDS)
missing_fields = expected_fields - set(headers)

# Keep only the intended detail-level records.
clean_records = [
    row
    for row in records
    if row.get("SUMMARY_LVL") == "DET"
    and row.get("COMM_LVL") == "HS2"
    and row.get("CTY_CODE") not in {"-", "", None}
]

# Identify any total, grouping, or otherwise excluded records.
aggregate_records = [
    row
    for row in records
    if row.get("SUMMARY_LVL") != "DET"
    or row.get("COMM_LVL") != "HS2"
    or row.get("CTY_CODE") in {"-", "", None}
]

# Test the proposed trade_flows business key.
business_key_fields = [
    "PORT",
    "CTY_CODE",
    "I_COMMODITY",
    "YEAR",
    "MONTH",
]

business_keys = [
    tuple(row.get(field) for field in business_key_fields)
    for row in clean_records
]

key_counts = Counter(business_keys)

duplicate_keys = {
    key: count
    for key, count in key_counts.items()
    if count > 1
}

grain_is_valid = len(duplicate_keys) == 0

metrics = {
    "sample_month": SAMPLE_MONTH,
    "sample_port_code": SAMPLE_PORT,
    "sample_hs2_code": SAMPLE_HS2,
    "returned_port_name": (
        records[0].get("PORT_NAME") if records else None
    ),
    "returned_commodity_description": (
        records[0].get("I_COMMODITY_LDESC") if records else None
    ),
    "raw_row_count": len(records),
    "clean_detail_row_count": len(clean_records),
    "aggregate_records_found": len(aggregate_records),
    "duplicate_business_keys": len(duplicate_keys),
    "grain_is_valid": grain_is_valid,
    "response_size_bytes": response_size_bytes,
    "response_size_kb": round(response_size_bytes / 1024, 2),
    "request_latency_seconds": round(elapsed_seconds, 3),
    "missing_expected_fields": sorted(missing_fields),
}

# Save the unchanged API response.
Path("sample_raw_response.json").write_text(
    json.dumps(payload, indent=2),
    encoding="utf-8",
)

# Save the test measurements.
Path("sample_metrics.json").write_text(
    json.dumps(metrics, indent=2),
    encoding="utf-8",
)

# Save the cleaned detail records.
if clean_records:
    with open(
        "sample_clean_records.csv",
        "w",
        newline="",
        encoding="utf-8",
    ) as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=headers,
        )
        writer.writeheader()
        writer.writerows(clean_records)

print("\nSample test completed:")
print(json.dumps(metrics, indent=2))

print("\nCreated files:")
print("- sample_raw_response.json")
print("- sample_metrics.json")

if clean_records:
    print("- sample_clean_records.csv")
