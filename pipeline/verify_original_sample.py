"""Archive and verify Phase 4.1's original sample offline from a fixed Git commit.

Run: python -m pipeline.verify_original_sample
No API calls, credentials, database access, or changes to working sample files.
"""

from collections import Counter
import csv
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path, PureWindowsPath
import subprocess
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE_COMMIT = "fa2f6a045aa6963aab1c426ae95976cbe6b0d9bd"
FILES = ("sample_raw_response.json", "sample_clean_records.csv", "sample_metrics.json")
KEY = ("PORT", "CTY_CODE", "I_COMMODITY", "YEAR", "MONTH")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git_file(path):
    result = subprocess.run(["git", "show", f"{SOURCE_COMMIT}:{path}"], cwd=ROOT,
                            capture_output=True, check=False)
    require(result.returncode == 0, "Original sample commit/file unavailable; fetch its history before verifying.")
    return result.stdout


def records(table):
    require(isinstance(table, list) and len(table) > 1, "The archived table is empty.")
    header = table[0]
    output = []
    for values in table[1:]:
        require(len(header) == len(values), "Malformed archived row.")
        row = {}
        for name, value in zip(header, values):
            require(name not in row or row[name] == value, "Conflicting repeated source columns.")
            row[name] = value
        output.append(row)
    return output


def verify():
    content = {name: git_file(name) for name in FILES}
    historical = {
        PureWindowsPath(row["Path"]).name: row["Hash"].lower()
        for row in csv.DictReader(io.StringIO(git_file("reports/sample_checksums.csv").decode("utf-8-sig")))
    }
    raw = records(json.loads(content[FILES[0]]))
    clean = [row for row in raw if row["SUMMARY_LVL"] == "DET" and row["COMM_LVL"] == "HS2"
             and row["CTY_CODE"] not in ("-", "", None)]
    require(len(raw) == 66 and len(clean) == 65 and len(raw) - len(clean) == 1,
            "Original sample row counts changed.")
    require(sum(row["CTY_CODE"] == "-" for row in raw) == 1, "Expected exactly one all-country total.")
    require(all((r["PORT"], r["I_COMMODITY"], r["YEAR"], r["MONTH"]) == ("2704", "84", "2025", "01")
                for r in raw), "Original sample partition changed.")
    keys = Counter(tuple(row[name] for name in KEY) for row in clean)
    duplicate_keys = sum(count > 1 for count in keys.values())
    require(duplicate_keys == 0, "Duplicate original business keys.")
    csv_rows = records(list(csv.reader(io.StringIO(content[FILES[1]].decode("utf-8"), newline=""))))
    require(len(csv_rows) == 65 and csv_rows == clean, "Archived CSV does not exactly match cleaned JSON records.")
    metrics = json.loads(content[FILES[2]])
    expected = {"sample_month": "2025-01", "sample_port_code": "2704", "sample_hs2_code": "84",
                "raw_row_count": 66, "clean_detail_row_count": 65, "aggregate_records_found": 1,
                "duplicate_business_keys": 0, "grain_is_valid": True, "missing_expected_fields": [],
                "response_size_bytes": 14440, "response_size_kb": 14.1, "request_latency_seconds": 1.372}
    require(all(metrics.get(k) == v for k, v in expected.items()), "Recorded original metrics differ from the baseline.")
    checksums = []
    for name, data in content.items():
        digest = hashlib.sha256(data).hexdigest()
        saved = historical[name]
        comparison = "exact"
        if digest != saved:
            crlf = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            require(name == "sample_clean_records.csv" and hashlib.sha256(crlf).hexdigest() == saved,
                    "Unexplained historical checksum mismatch.")
            comparison = "CRLF historical copy; LF Git archive; newline-only difference verified"
        checksums.append({"file": name, "archive_sha256": digest, "archive_bytes": len(data),
                          "historical_sha256": saved, "comparison": comparison, "source_commit": SOURCE_COMMIT})

    archive = ROOT / "reports/generated/phase4/original_sample"
    # Review all existing destinations before writing any archive files.
    for name, data in content.items():
        destination = archive / name
        require(not destination.exists() or destination.read_bytes() == data,
                "Existing archive differs; investigate before replacing it.")
    archive.mkdir(parents=True, exist_ok=True)
    for name, data in content.items():
        destination = archive / name
        if not destination.exists():
            destination.write_bytes(data)
        require(destination.read_bytes() == data, "Archive byte verification failed.")
    manifest = ROOT / "reports/phase4_sample_checksums.csv"
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(checksums[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(checksums)
    checked_on = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    report = f"""# Phase 4.1 original sample verification

Result: **PASS**. Verified {checked_on} (America/Los_Angeles).

## Source and archive

The three original January 2025 sample files were copied byte-for-byte from
Git commit `{SOURCE_COMMIT}`. The archive is under
`reports/generated/phase4/original_sample/` and is ignored by Git; the source
files remain available in the recorded Git commit. Working sample files were
not overwritten. No API call, environment-file read, or database connection
was made by the verifier.

## Record checks

| Check | Verified result |
| --- | --- |
| Reporting partition | January 2025, Los Angeles port 2704, HS2 84 |
| Raw data rows, excluding header | 66 |
| Individual-country detail rows | 65 |
| Excluded all-country total | 1 |
| Duplicate port-country-HS2-year-month keys | 0 |
| CSV versus cleaned JSON | All 65 records match, including field values and order |
| Repeated source columns | Repeated names have agreeing values |

## Checksum reconciliation

[The checksum manifest](phase4_sample_checksums.csv) records the actual archived
byte counts and SHA-256 hashes alongside the existing historical hashes.
The JSON and metrics files match their historical hashes exactly.

The Git CSV has LF line endings. Its historical Windows checksum describes
the CRLF version. Replacing LF with CRLF in memory reproduces that historical
hash exactly. The archived CSV retains its original Git bytes; no data values
were modified to obtain a match. This explained byte difference is not a
trade-data discrepancy. The historical Windows paths are compared by filename;
they are not paths on this computer.

## Historical request measurements

The saved metrics record **14,440 response bytes (14.1 KiB, labeled KB in the
original metrics)** and **1.372 seconds**. These are historical observations,
not measurements repeated during this verification. The saved pretty-printed
JSON is {len(content[FILES[0]]):,} bytes; it need not equal the original HTTP
response size. The row counts and record contents were checked independently.

## Scope and completion

Phase **4.1 is complete**. This original all-country sample is archival
evidence, predates the containerized-vessel weight field, and includes countries
outside frozen scope v1. Use the separate frozen-scope 259-record MVP fixture
for the first MySQL pilot load. This verification does not complete broader
pilot coverage, MySQL loading, or rerun checks.

## Reproduce offline

From the project root with the agreed Python environment active:

```bash
python -m pipeline.verify_original_sample
```

The command verifies the fixed committed baseline and historical hashes,
creates the ignored archive when absent, and regenerates this report and its
checksum manifest. It stops on conflicting archive bytes or unexplained
checksum/record differences. It does not change the historical reference
`reports/sample_checksums.csv` or the original recorded metrics.
"""
    ROOT.joinpath("reports/phase4_sample_verification.md").write_text(report, encoding="utf-8")
    print("PASS: 66 raw rows = 65 detail rows + 1 excluded total; 0 duplicate keys.")
    print("PASS: CSV matches JSON; historical CSV checksum difference is explained by CRLF versus LF.")
    print("Archived committed files and wrote reports/phase4_sample_checksums.csv and phase4_sample_verification.md.")


if __name__ == "__main__":
    try:
        verify()
    except ValueError as error:
        raise SystemExit(f"FAIL: {error}") from None
