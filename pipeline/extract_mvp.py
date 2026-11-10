"""Monthly Census extraction within the frozen MVP; preview unless --execute."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from uuid import uuid4

from pipeline.scope import ROOT, FrozenScope, load_frozen_scope

API_URL = "https://api.census.gov/data/timeseries/intltrade/imports/porths"
REQUEST_TIMEOUT_SECONDS = 60
MAX_REQUEST_ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 60
RETRYABLE_HTTP_STATUSES = (429, 500, 502, 503, 504)
MEASURES = {
    "GEN_VAL_MO": "general_import_value_usd",
    "VES_WGT_MO": "vessel_shipping_weight_kg",
    "AIR_WGT_MO": "air_shipping_weight_kg",
    "CNT_WGT_MO": "containerized_vessel_shipping_weight_kg",
}
FIELDS = ("PORT", "PORT_NAME", "CTY_CODE", "CTY_NAME", "I_COMMODITY",
          "I_COMMODITY_LDESC", *MEASURES, "LAST_UPDATE")
OUTPUT_FIELDS = ("period", "port_code", "country_code", "hs2_code", *MEASURES.values(),
                 "port_name", "country_name", "hs2_description", "source_last_update",
                 "quality_flags", "scope_version", "scope_sha256")


@dataclass(frozen=True)
class Batch:
    period: str
    port_code: str
    hs2_codes: tuple[str, ...]


def plan_batches(scope: FrozenScope, *, month=None, port=None, hs2=None, limit=None):
    """Selectors may narrow the frozen population, never expand it."""
    for value, members, label in ((month, scope.months, "month"), (port, scope.ports, "port"),
                                  (hs2, scope.hs2_codes, "HS2")):
        if value is not None and value not in members:
            raise ValueError(f"Requested {label} is outside the frozen scope.")
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError("Limit must be a positive integer.")
    batches = [Batch(period, code, (hs2,) if hs2 else scope.hs2_codes)
               for period in ((month,) if month else scope.months)
               for code in ((port,) if port else scope.ports)]
    return batches[:limit] if limit is not None else batches


def request_params(scope: FrozenScope, batch: Batch):
    """Public parameters; a private key is added solely at request time."""
    if batch.period not in scope.months or batch.port_code not in scope.ports:
        raise ValueError("Request batch is outside the frozen scope.")
    if not batch.hs2_codes or len(set(batch.hs2_codes)) != len(batch.hs2_codes) or any(
        code not in scope.hs2_codes for code in batch.hs2_codes
    ):
        raise ValueError("Request HS2 groups are outside the frozen scope.")
    return {"get": ",".join(FIELDS), "YEAR": batch.period[:4], "MONTH": batch.period[5:],
            "PORT": batch.port_code, "I_COMMODITY": list(batch.hs2_codes),
            "CTY_CODE": list(scope.country_codes), "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"}


def parse_payload(payload, scope: FrozenScope, batch: Batch, *, status=200):
    """Reject unsolicited rows, duplicate keys, or malformed measures before saving."""
    request_params(scope, batch)
    if status == 204:
        if payload is not None:
            raise ValueError("Unexpected content for a no-data response.")
        return []
    if status != 200 or not isinstance(payload, list) or not payload:
        raise ValueError("Expected a Census JSON table.")
    header = payload[0]
    if not isinstance(header, list) or not all(isinstance(v, str) for v in header):
        raise ValueError("Invalid Census response header.")
    required = set(FIELDS) | {"YEAR", "MONTH", "COMM_LVL", "SUMMARY_LVL"}
    if not required.issubset(header):
        raise ValueError("Census response lacks required fields.")
    if len(payload) - 1 > len(batch.hs2_codes) * len(scope.country_codes):
        raise ValueError("Response exceeds the scoped row ceiling.")
    result, seen = [], set()
    for values in payload[1:]:
        if not isinstance(values, list) or len(values) != len(header):
            raise ValueError("Invalid Census response row.")
        row = {}
        for name, value in zip(header, values):
            if name in row and row[name] != value:
                raise ValueError("Conflicting repeated Census columns.")
            row[name] = value
        if row["YEAR"] != batch.period[:4] or row["MONTH"] != batch.period[5:]:
            raise ValueError("Response contains an unrequested month.")
        if "time" in row and row["time"] != batch.period:
            raise ValueError("Conflicting response time fields.")
        if row["PORT"] != batch.port_code or row["I_COMMODITY"] not in batch.hs2_codes:
            raise ValueError("Response contains an unrequested port or HS2 group.")
        if row["COMM_LVL"] != "HS2" or row["SUMMARY_LVL"] != "DET":
            raise ValueError("Response is not detailed HS2 data.")
        scope.validate_membership(period=batch.period, port_code=row["PORT"],
                                  hs2_code=row["I_COMMODITY"], country_code=row["CTY_CODE"])
        flow_key = (batch.period, row["PORT"], row["I_COMMODITY"], row["CTY_CODE"])
        if flow_key in seen:
            raise ValueError("Duplicate monthly trade-flow key.")
        seen.add(flow_key)
        clean = dict(zip(("period", "port_code", "hs2_code", "country_code"), flow_key))
        flags = []
        for source, target in MEASURES.items():
            value = row[source]
            if value in (None, "") and source != "GEN_VAL_MO":
                clean[target] = None
                flags.append(f"missing_{source}")
            elif isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
                clean[target] = int(value)
            else:
                raise ValueError(f"Invalid nonnegative integer measure: {source}.")
        vessel, container = clean["vessel_shipping_weight_kg"], clean["containerized_vessel_shipping_weight_kg"]
        if vessel is not None and container is not None and container > vessel:
            flags.append("container_weight_exceeds_vessel_weight")
        clean.update(port_name=row["PORT_NAME"], country_name=row["CTY_NAME"],
                     hs2_description=row["I_COMMODITY_LDESC"], source_last_update=row["LAST_UPDATE"],
                     quality_flags=";".join(flags), scope_version=scope.scope_version, scope_sha256=scope.sha256)
        result.append(clean)
    return result


def retry_delay(response, attempt):
    """Honor Retry-After without shortening server waits or sleeping indefinitely."""
    delay = 2 ** attempt
    value = response.headers.get("Retry-After")
    if isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"[0-9]+", value):
            digits = value.lstrip("0") or "0"
            # Avoid converting an arbitrarily large server-supplied integer.
            seconds = (MAX_RETRY_WAIT_SECONDS + 1 if len(digits) > len(str(MAX_RETRY_WAIT_SECONDS))
                       else int(digits))
            delay = max(delay, seconds)
        else:
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is not None:
                    delay = max(delay, math.ceil((retry_at - datetime.now(timezone.utc)).total_seconds()))
            except (ValueError, TypeError, OverflowError):
                pass  # Missing or malformed dates use the existing exponential backoff.
    if delay > MAX_RETRY_WAIT_SECONDS:
        raise ValueError("Census requested a longer Retry-After wait; stopped without an early retry. "
                         "Resume only after the server's waiting period.")
    return delay


def wait_before_retry(attempt, delay):
    attempt["retry_wait_requested_seconds"] = delay
    started = time.perf_counter()
    try:
        time.sleep(delay)
    except KeyboardInterrupt:
        attempt["failure_category"] = "interrupted"
        raise
    finally:
        attempt["retry_wait_seconds"] = round(time.perf_counter() - started, 6)


def fetch_payload(session, params, key, *, attempts=None):
    """Never expose authenticated URLs, response bodies, or keys in errors."""
    import requests
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Set your own CENSUS_API_KEY before downloading.")
    attempts = attempts if attempts is not None else []
    for attempt in range(MAX_REQUEST_ATTEMPTS):
        measured = {"attempt_number": attempt + 1, "http_status": None,
                    "request_duration_seconds": None, "response_body_bytes": None,
                    "failure_category": None, "retry_wait_requested_seconds": 0,
                    "retry_wait_seconds": 0}
        attempts.append(measured)
        started = time.perf_counter()
        try:
            response = session.get(API_URL, params={**params, "key": key},
                                   timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=False)
        except KeyboardInterrupt:
            measured["failure_category"] = "interrupted"
            raise
        except requests.RequestException as error:
            measured["failure_category"] = "timeout" if isinstance(error, requests.Timeout) else "request_error"
            measured["request_duration_seconds"] = round(time.perf_counter() - started, 6)
            if attempt < MAX_REQUEST_ATTEMPTS - 1:
                wait_before_retry(measured, 2 ** attempt)
                continue
            raise ValueError("Census request failed after three attempts.") from None
        finally:
            if measured["request_duration_seconds"] is None:
                measured["request_duration_seconds"] = round(time.perf_counter() - started, 6)
        measured["http_status"] = response.status_code
        # requests.content is the decoded response body, not compressed wire traffic.
        if isinstance(response.content, (bytes, bytearray)):
            measured["response_body_bytes"] = len(response.content)
        if response.status_code in RETRYABLE_HTTP_STATUSES and attempt < MAX_REQUEST_ATTEMPTS - 1:
            measured["failure_category"] = "http_error"
            try:
                delay = retry_delay(response, attempt)
            except ValueError:
                measured["failure_category"] = "retry_after_limit"
                raise
            wait_before_retry(measured, delay)
            continue
        if response.status_code not in (200, 204):
            measured["failure_category"] = "redirect" if 300 <= response.status_code < 400 else "http_error"
            raise ValueError(f"Census request failed (HTTP {response.status_code}); private details omitted.")
        if response.status_code == 204:
            return None, 204
        if key in response.text:
            measured["failure_category"] = "secret_echo"
            raise ValueError("Response contains private request details; it will not be saved.")
        try:
            payload = response.json()
        except ValueError:
            measured["failure_category"] = "invalid_json"
            raise ValueError("Census did not return valid JSON; private details omitted.") from None
        # JSON escape sequences may hide a key from the raw-text check above.
        if key in json.dumps(payload, ensure_ascii=False):
            measured["failure_category"] = "secret_echo"
            raise ValueError("Response contains private request details; it will not be saved.")
        return payload, 200


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def atomic_write(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def cache_paths(root, scope, batch):
    suffix = "all_hs2" if batch.hs2_codes == scope.hs2_codes else "hs2_" + "_".join(batch.hs2_codes)
    relative = Path(f"mvp_{scope.scope_version}") / batch.period / f"{batch.port_code}_{suffix}"
    raw = Path(root) / "data/raw" / relative.with_suffix(".json")
    return raw, raw.with_suffix(".meta.json"), Path(root) / "data/processed" / relative.with_suffix(".csv")


def process_batch(root, scope, batch, session, key, *, outcome=None, extraction_run_id=None):
    params = request_params(scope, batch)
    raw, meta, processed = cache_paths(root, scope, batch)
    cached = raw.exists() or meta.exists()
    summary = outcome if outcome is not None else {}
    summary.update(batch_id=f"{batch.period}_{raw.stem}",
                   period=batch.period, port_code=batch.port_code, hs2_codes=list(batch.hs2_codes),
                   cached=cached, status="running", data_status=None, raw_rows=None,
                   rows=0, processed_rows=0, quality_flagged_rows=None, request_attempts=[],
                   failure_category=None, raw_file_bytes=None, processed_file_bytes=None,
                   request_parameters=params,
                   files=dict(zip(("raw_json", "metadata_json", "processed_csv"),
                                  (p.relative_to(root).as_posix() for p in (raw, meta, processed)))))
    stage = "cache_error" if cached else "request_error"
    try:
        if cached:
            if not raw.is_file() or not meta.is_file():
                raise ValueError("Incomplete cache; review/remove the incomplete pair before retrying.")
            content = raw.read_bytes()
            metadata = json.loads(meta.read_text(encoding="utf-8"))
            if (metadata.get("scope_sha256") != scope.sha256 or metadata.get("request") != params
                    or metadata.get("payload_sha256") != hashlib.sha256(content).hexdigest()):
                raise ValueError("Cached batch does not match its scope, request, or checksum.")
            payload, status = json.loads(content), metadata.get("http_status")
        else:
            payload, status = fetch_payload(session, params, key, attempts=summary["request_attempts"])
        summary["raw_rows"] = (0 if status == 204 else len(payload) - 1
                               if isinstance(payload, list) and payload and isinstance(payload[0], list) else None)
        stage = "validation_error"
        records = parse_payload(payload, scope, batch, status=status)
        summary["quality_flagged_rows"] = sum(bool(row["quality_flags"]) for row in records)
        stage = "file_error"
        if not cached:
            content = json_bytes(payload)
            final_attempt = summary["request_attempts"][-1]
            metadata = {"scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                        "endpoint": API_URL, "request": params, "http_status": status,
                        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                        "payload_sha256": hashlib.sha256(content).hexdigest(), "row_count": len(records),
                        "data_status": "observed_rows" if records else "no_data",
                        "extraction_run_id": extraction_run_id,
                        "retrieval_measurements": {
                            "response_body_bytes": final_attempt["response_body_bytes"],
                            "request_duration_seconds": final_attempt["request_duration_seconds"],
                            "http_attempts": len(summary["request_attempts"]),
                            "retries": len(summary["request_attempts"]) - 1}}
            atomic_write(raw, content)
            atomic_write(meta, json_bytes(metadata))
        summary["raw_file_bytes"] = len(content)
        summary["source"] = {"retrieved_at_utc": metadata.get("retrieved_at_utc"),
                             "extraction_run_id": metadata.get("extraction_run_id"),
                             "payload_sha256": metadata["payload_sha256"], "http_status": status,
                             "retrieval_measurements": metadata.get("retrieval_measurements"),
                             "source_last_update_values": sorted({str(row["source_last_update"])
                                 for row in records if row["source_last_update"] is not None})}
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(records)
        csv_content = output.getvalue().encode("utf-8")
        atomic_write(processed, csv_content)
        summary.update(rows=len(records), processed_rows=len(records), processed_file_bytes=len(csv_content),
                       data_status="observed_rows" if records else "no_data", status="complete")
        return summary
    except KeyboardInterrupt:
        summary.update(status="interrupted", failure_category="interrupted")
        raise
    except Exception:
        attempts = summary["request_attempts"]
        failure = attempts[-1]["failure_category"] if stage == "request_error" and attempts else None
        summary.update(status="failed", failure_category=failure or stage)
        raise
    finally:
        attempts = summary["request_attempts"]
        summary["http_attempts"] = len(attempts)
        summary["retries"] = max(0, len(attempts) - 1)
        summary["request_duration_seconds"] = (round(sum(a["request_duration_seconds"] or 0 for a in attempts), 6)
                                                if attempts else None)


def run_totals(report):
    completed = report["batches"]
    other = report.get("failed_batch") or report.get("active_batch")
    outcomes = completed + ([other] if other else [])
    attempts = [a for b in outcomes for a in b.get("request_attempts", [])]
    return {"planned_batches": report["plan"]["planned_batches"],
            "completed_batches": len(completed),
            "downloaded_batches": sum(not b["cached"] for b in completed),
            "cached_batches": sum(b["cached"] for b in completed),
            "no_data_batches": sum(b["data_status"] == "no_data" for b in completed),
            "failed_batches": sum(b["status"] == "failed" for b in outcomes),
            "interrupted_batches": sum(b["status"] == "interrupted" for b in outcomes),
            "not_started_batches": report["plan"]["planned_batches"] - len(outcomes),
            "http_attempts": len(attempts), "retries": sum(b.get("retries", 0) for b in outcomes),
            "raw_rows_known_total": sum(b["raw_rows"] for b in outcomes if b.get("raw_rows") is not None),
            "raw_rows_unknown_batches": sum(b.get("raw_rows") is None for b in outcomes),
            "processed_rows": sum(b.get("processed_rows", 0) for b in outcomes),
            "quality_flagged_rows": sum(b.get("quality_flagged_rows") or 0 for b in completed),
            "response_body_bytes_known_total": sum(a["response_body_bytes"] for a in attempts
                                                   if a["response_body_bytes"] is not None),
            "response_body_bytes_unknown_attempts": sum(a["response_body_bytes"] is None for a in attempts),
            "request_duration_seconds": round(sum(a["request_duration_seconds"] or 0 for a in attempts), 6),
            "retry_wait_requested_seconds": sum(a["retry_wait_requested_seconds"] for a in attempts),
            "retry_wait_seconds": round(sum(a["retry_wait_seconds"] for a in attempts), 6)}


def make_plan(scope, batches):
    return {"scope_version": scope.scope_version, "scope_sha256": scope.sha256,
            "start_month": scope.start_month, "end_month": scope.end_month,
            "months": len(scope.months), "ports": len(scope.ports), "hs2_groups": len(scope.hs2_codes),
            "countries": len(scope.country_codes), "possible_flow_keys": scope.logical_combination_count,
            "full_mvp_batches": len(scope.months) * len(scope.ports), "planned_batches": len(batches),
            "planned_possible_flow_keys": sum(len(b.hs2_codes) * len(scope.country_codes) for b in batches),
            "maximum_rows_per_response": max(len(b.hs2_codes) * len(scope.country_codes) for b in batches),
            "monthly_measures": list(MEASURES), "first_request": request_params(scope, batches[0]),
            "last_request": request_params(scope, batches[-1]),
            "note": "Ceilings are possible keys, not observed rows. Retries can add HTTP attempts."}


def run(*, execute=False, month=None, port=None, hs2=None, limit=None,
        root=ROOT, scope=None, session=None, key=None):
    scope = scope if scope is not None else load_frozen_scope()
    batches = plan_batches(scope, month=month, port=port, hs2=hs2, limit=limit)
    plan = make_plan(scope, batches)
    atomic_write(Path(root) / "reports/mvp_extraction_plan.json", json_bytes(plan))
    print(f"Frozen {scope.scope_version}: {len(scope.months)} months, {len(scope.ports)} ports, "
          f"{len(scope.hs2_codes)} HS2 groups, {len(scope.country_codes)} countries.")
    print(f"Planned batches: {len(batches)}; at most {plan['maximum_rows_per_response']} rows per response.")
    if not execute:
        print("Preview only: no API or database access. Use --execute to download this plan.")
        return plan
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    run_id = uuid4().hex
    report_path = Path(root) / "reports/generated/mvp_extraction" / f"run_{stamp}_{run_id}.json"
    report = {"report_schema_version": 2, "extraction_run_id": run_id, "plan": plan,
              "started_at_utc": datetime.now(timezone.utc).isoformat(), "finished_at_utc": None,
              "status": "running", "full_mvp_complete": False, "failure_category": None,
              "execution_duration_seconds": None, "batches": [], "active_batch": None,
              "failed_batch": None}
    started = time.perf_counter()
    owned_session = session is None

    def checkpoint():
        report["totals"] = run_totals(report)
        atomic_write(report_path, json_bytes(report))

    checkpoint()
    stage = "authentication"
    try:
        # Secrets are needed only for a cache miss; cached runs need no key.
        needs_key = any(not cache_paths(root, scope, batch)[0].is_file() for batch in batches)
        if key is None and needs_key:
            from dotenv import load_dotenv
            load_dotenv(Path(root) / ".env", override=False)
            key = os.getenv("CENSUS_API_KEY", "").strip()
        if needs_key:
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Set your own CENSUS_API_KEY in the ignored .env before downloading.")
            key = key.strip()
        stage = "session_setup"
        if owned_session:
            import requests
            session = requests.Session()
        stage = "batch_error"
        for index, batch in enumerate(batches, 1):
            summary = {}
            report["active_batch"] = summary
            process_batch(root, scope, batch, session, key, outcome=summary, extraction_run_id=run_id)
            report["batches"].append(summary)
            report["active_batch"] = None
            checkpoint()
            print(f"[{index}/{len(batches)}] {batch.period} port {batch.port_code}: "
                  f"{summary['rows']} rows ({'cache' if summary['cached'] else 'download'}).")
        report["status"] = "complete"
        report["full_mvp_complete"] = (len(batches) == len(scope.months) * len(scope.ports)
                                        and all(b.hs2_codes == scope.hs2_codes for b in batches))
        return report
    except KeyboardInterrupt:
        report["status"] = "interrupted"
        report["failure_category"] = "interrupted"
        raise
    except Exception:
        report["status"] = "failed"
        report["failure_category"] = ((report["active_batch"] or {}).get("failure_category") or stage)
        raise
    finally:
        if report["active_batch"] is not None:
            active = report["active_batch"]
            if active.get("status") == "complete":
                if not any(batch is active for batch in report["batches"]):
                    report["batches"].append(active)
            else:
                active.update(status=report["status"], failure_category=report["failure_category"])
                report["failed_batch"] = active
            report["active_batch"] = None
        report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        report["execution_duration_seconds"] = round(time.perf_counter() - started, 6)
        try:
            checkpoint()
        finally:
            if owned_session and session is not None:
                session.close()
        print(f"Run evidence: {report_path.relative_to(root)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Download; otherwise preview offline.")
    parser.add_argument("--month", help="One frozen month, e.g. 2019-01.")
    parser.add_argument("--port", help="One frozen four-digit port.")
    parser.add_argument("--hs2", help="One frozen two-digit commodity group.")
    parser.add_argument("--limit", type=int, help="Positive cap on month-port batches.")
    args = parser.parse_args(argv)
    try:
        return run(**vars(args))
    except KeyboardInterrupt:
        print("INTERRUPTED: Extraction stopped; check the saved run report and verified caches before resuming.")
        raise SystemExit(130) from None
    except (ValueError, OSError):
        print("FAIL: Extraction stopped. Check scope, cache integrity, configuration, and network access; "
              "private error details omitted. No unvalidated batch was saved.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
