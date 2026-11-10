"""Phase 5.5: preview cache checks, or --execute a strictly offline rerun and simulations."""

import argparse
from contextlib import contextmanager, redirect_stdout
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests  # Import transport dependencies before blocking Python sockets.

from pipeline import extract_mvp as extractor
from pipeline.freeze_scope import freeze_scope
from pipeline.plan_extraction import build_request_manifest
from pipeline.scope import ROOT

BASELINE = Path("reports/phase5_extraction_results.json")
MANIFEST = Path("reports/phase5_request_manifest.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class NoNetworkSession:
    def __init__(self):
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        raise ValueError("Offline verification blocked an HTTP request; review caches.")


@contextmanager
def offline_guard():
    with patch("socket.socket", side_effect=ValueError("Socket access blocked during verification")), \
            patch("dotenv.load_dotenv", side_effect=ValueError("Environment-file access blocked")), \
            patch("requests.Session", side_effect=ValueError("Network session creation blocked")):
        yield


def fingerprints(root, paths, *, expected=None):
    result = {}
    for relative in paths:
        path = Path(root) / relative
        require(path.is_file(), "A required cached file is missing; no rerun attempted.")
        content = path.read_bytes()
        result[relative] = {"sha256": sha(content), "bytes": len(content)}
        if expected is not None:
            require(result[relative] == expected[relative], "Cached files differ from the reviewed Phase 5.4 inventory.")
    return result


def fingerprint_set(files):
    return sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())


def prepare(root):
    root = Path(root)
    scope, _ = freeze_scope(root=root, check_only=True)
    manifest_bytes = (root / MANIFEST).read_bytes()
    manifest = build_request_manifest(scope)
    require(manifest_bytes == extractor.json_bytes(manifest), "Request manifest differs from frozen scope.")
    baseline_bytes = (root / BASELINE).read_bytes()
    baseline = json.loads(baseline_bytes)
    require(baseline["status"] == "complete" and baseline["scope_sha256"] == scope.sha256
            and baseline["request_manifest"]["sha256"] == sha(manifest_bytes), "Extraction baseline does not match scope.")
    planned = {b["batch_id"]: b for b in manifest["batches"]}
    require(len(baseline["batches"]) == len(planned)
            and {b["batch_id"] for b in baseline["batches"]} == set(planned), "Baseline batch coverage differs.")
    expected = {}
    for batch in baseline["batches"]:
        require(set(batch["files"]) == set(planned[batch["batch_id"]]["files"]), "Baseline file kinds differ.")
        for kind, info in batch["files"].items():
            relative = planned[batch["batch_id"]]["files"][kind]
            require(info["path"] == relative, "Baseline path differs from deterministic output path.")
            expected[relative] = {"sha256": info["sha256"], "bytes": info["bytes"]}
    before = fingerprints(root, expected, expected=expected)
    return scope, baseline, sha(baseline_bytes), before


class SimulatedSession:
    """Small deterministic responses for temporary fixtures only; never sends HTTP."""
    def __init__(self, interrupt_on=None):
        self.seen = []
        self.interrupt_on = interrupt_on

    def get(self, url, *, params, **kwargs):
        identity = f"{params['YEAR']}-{params['MONTH']}_{params['PORT']}_all_hs2"
        self.seen.append(identity)
        if len(self.seen) == self.interrupt_on:
            raise KeyboardInterrupt()
        header = [*extractor.FIELDS, "YEAR", "MONTH", "COMM_LVL", "SUMMARY_LVL"]
        values = {"PORT": params["PORT"], "PORT_NAME": "Simulated port",
                  "CTY_CODE": params["CTY_CODE"][0], "CTY_NAME": "Simulated country",
                  "I_COMMODITY": params["I_COMMODITY"][0], "I_COMMODITY_LDESC": "Simulated commodity",
                  "GEN_VAL_MO": "1000", "VES_WGT_MO": "10", "AIR_WGT_MO": "0", "CNT_WGT_MO": "5",
                  "LAST_UPDATE": "0", "YEAR": params["YEAR"], "MONTH": params["MONTH"],
                  "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"}
        payload = [header, [values[name] for name in header]]
        content = extractor.json_bytes(payload)
        return SimpleNamespace(status_code=200, headers={}, content=content,
                               text=content.decode(), json=lambda: payload)


def temporary_checks(scope):
    with TemporaryDirectory() as directory, offline_guard(), redirect_stdout(io.StringIO()):
        root = Path(directory)
        session = SimulatedSession(interrupt_on=2)
        try:
            extractor.run(execute=True, limit=3, root=root, scope=scope,
                          session=session, key="offline-fixture-key")
        except KeyboardInterrupt:
            pass
        else:
            raise ValueError("Expected temporary interruption did not occur.")
        interrupted = json.loads(next((root / "reports/generated/mvp_extraction").glob("run_*.json")).read_bytes())
        require(interrupted["status"] == "interrupted" and len(interrupted["batches"]) == 1,
                "Temporary interruption was not recorded.")
        first = extractor.plan_batches(scope, limit=1)[0]
        first_paths = [p.relative_to(root).as_posix() for p in extractor.cache_paths(root, scope, first)]
        first_before = fingerprints(root, first_paths)
        resumed_session = SimulatedSession()
        resumed = extractor.run(execute=True, limit=3, root=root, scope=scope,
                                session=resumed_session, key="offline-fixture-key")
        ids = [b["batch_id"] for b in resumed["batches"]]
        keys = []
        for b in resumed["batches"]:
            with (root / b["files"]["processed_csv"]).open(newline="") as stream:
                keys.extend(tuple(row[k] for k in ("period", "port_code", "country_code", "hs2_code"))
                            for row in csv.DictReader(stream))
        require(resumed["status"] == "complete" and resumed["totals"]["cached_batches"] == 1
                and resumed_session.seen == ids[1:] and len(keys) == len(set(keys)) == 3,
                "Temporary resumption did not reuse only completed work.")
        require(first_before == fingerprints(root, first_paths), "Temporary completed files changed.")
        require(resumed["batches"][0]["source"]["extraction_run_id"] == interrupted["extraction_run_id"],
                "Cached source provenance was replaced by the resume run.")

        cases = {}
        for case in ("missing_metadata", "missing_raw", "checksum_mismatch", "wrong_parameters", "wrong_scope", "missing_csv"):
            target = root / "cases" / case
            for relative in first_paths:
                destination = target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / relative, destination)
            raw, meta, csv_path = extractor.cache_paths(target, scope, first)
            if case == "missing_metadata":
                meta.unlink()
            elif case == "missing_raw":
                raw.unlink()
            elif case == "checksum_mismatch":
                raw.write_bytes(raw.read_bytes() + b" ")
            elif case in ("wrong_parameters", "wrong_scope"):
                metadata = json.loads(meta.read_bytes())
                if case == "wrong_parameters":
                    metadata["request"]["PORT"] = "9999"
                else:
                    metadata["scope_sha256"] = "0" * 64
                meta.write_bytes(extractor.json_bytes(metadata))
            else:
                csv_path.unlink()
            existing = [p for p in first_paths if (target / p).is_file()]
            previous = fingerprints(target, existing)
            blocked = NoNetworkSession()
            if case == "missing_csv":
                rebuilt = extractor.run(execute=True, limit=1, root=target, scope=scope,
                                        session=blocked, key="offline-fixture-key")
                require(rebuilt["status"] == "complete" and fingerprints(target, first_paths) == first_before,
                        "Missing processed CSV was not rebuilt exactly from valid raw cache.")
                status = "rebuilt_from_cache"
            else:
                try:
                    extractor.run(execute=True, limit=1, root=target, scope=scope,
                                  session=blocked, key="offline-fixture-key")
                except ValueError:
                    pass
                else:
                    raise ValueError("Questionable temporary cache was accepted.")
                failed = json.loads(next((target / "reports/generated/mvp_extraction").glob("run_*.json")).read_bytes())
                require(failed["status"] == "failed" and failed["failure_category"] == "cache_error",
                        "Temporary cache failure was not explained.")
                status = "stopped_safely"
            require(blocked.calls == 0 and previous == fingerprints(target, existing),
                    "A damaged-cache check attempted HTTP or rewrote existing input.")
            cases[case] = {"status": status, "http_calls": blocked.calls, "existing_files_unchanged": True}
        return {"simulated": True, "interrupted_completed_batches": 1,
                "interrupted_status": interrupted["status"], "resumed_status": resumed["status"],
                "resumed_cached_batches": resumed["totals"]["cached_batches"],
                "resumed_mock_downloads": resumed["totals"]["downloaded_batches"],
                "resumed_mock_request_ids": resumed_session.seen, "unique_records": len(set(keys)),
                "completed_files_and_source_provenance_unchanged": True, "cache_cases": cases}


def run(*, execute=False, root=ROOT):
    root = Path(root)
    scope, baseline, baseline_sha, before = prepare(root)
    if not execute:
        print(f"Verified {len(before):,} cached files; preview only, no rerun or network access.")
        return None
    blocked = NoNetworkSession()
    with offline_guard(), redirect_stdout(io.StringIO()):
        execution = extractor.run(execute=True, root=root, scope=scope, session=blocked)
    simulations = temporary_checks(scope)
    after = fingerprints(root, before)
    changed = [p for p in before if before[p] != after[p]]
    expected_batches = len(baseline["batches"])
    expected_rows = baseline["execution"]["totals"]["processed_rows"]
    totals = execution["totals"]
    checks = {"full_cached_rerun_complete": execution["status"] == "complete" and execution["full_mvp_complete"],
              "all_batches_cached": totals["completed_batches"] == totals["cached_batches"] == expected_batches,
              "no_http_or_downloads": blocked.calls == totals["http_attempts"] == totals["downloaded_batches"] == totals["retries"] == 0,
              "same_record_count": totals["processed_rows"] == expected_rows,
              "all_dataset_bytes_unchanged": not changed,
              "new_run_identity": execution["extraction_run_id"] != baseline["execution"]["run_id"],
              "temporary_recovery_and_cache_checks_passed": True}
    matches = list((root / "reports/generated/mvp_extraction").glob(f"run_*_{execution['extraction_run_id']}.json"))
    require(len(matches) == 1, "Cached rerun execution report is missing or ambiguous.")
    result = {"phase": "5.5", "status": "complete" if all(checks.values()) else "failed",
              "verified_at_utc": datetime.now(timezone.utc).isoformat(), "scope_sha256": scope.sha256,
              "baseline": {"path": BASELINE.as_posix(), "sha256": baseline_sha}, "checks": checks,
              "dataset_files_compared": len(before), "changed_files": changed,
              "dataset_sha256_before": fingerprint_set(before), "dataset_sha256_after": fingerprint_set(after),
              "cached_execution": {"run_id": execution["extraction_run_id"],
                  "report_path": matches[0].relative_to(root).as_posix(), "report_sha256": sha(matches[0].read_bytes()),
                  "execution_duration_seconds": execution["execution_duration_seconds"], "totals": totals},
              "temporary_checks": simulations, "phase5_6_and_5_7_pending": True, "mysql_accessed": False}
    extractor.atomic_write(root / "reports/phase5_resume_results.json", extractor.json_bytes(result))
    extractor.atomic_write(root / "reports/phase5_resume_verification.md", report_markdown(result).encode())
    require(result["status"] == "complete", "Resume verification failed; review saved results.")
    print(f"Resume verification complete: {expected_batches:,} cached batches, {expected_rows:,} records, zero HTTP calls.")
    return result


def report_markdown(result):
    date = datetime.fromisoformat(result["verified_at_utc"]).astimezone(ZoneInfo("America/Los_Angeles")).date()
    e = result["cached_execution"]
    return f"""# Phase 5.5 extraction resume verification

Result: **{result['status'].upper()}**. Verified {date} (America/Los_Angeles).
The full dataset was rerun with HTTP, Python sockets, environment-file loading
and new network session creation blocked. No Census requests or MySQL access
occurred. [Machine-readable results](phase5_resume_results.json) record every check.

## Full cached rerun

All **{e['totals']['completed_batches']:,} batches** were reused from verified caches,
with **{e['totals']['processed_rows']:,} records**, **0 downloads**, **0 HTTP attempts**
and **0 retries**. The rerun took **{e['execution_duration_seconds']:.3f} seconds**.
All **{result['dataset_files_compared']:,} raw JSON, metadata and CSV files** match
the Phase 5.4 inventory byte for byte. Existing CSVs were regenerated, so file
modification times may change. Raw files and metadata were not rewritten;
retrieval times, original source run IDs and unknown historical metrics survive.

Dataset fingerprint before: `{result['dataset_sha256_before']}`.

Dataset fingerprint after: `{result['dataset_sha256_after']}`.

The new extraction run is `{e['run_id']}`. Its local ignored report is
`{e['report_path']}`, SHA-256 `{e['report_sha256']}`.
Earlier execution reports and extraction evidence remain unchanged.

## Temporary interruption and cache checks

Three one-record mock batches were created in a temporary folder. The first
completed, the second was interrupted, and the third had not started. Restarting
reused the first cache and requested only the two unfinished mock batches.
The result was three unique records with no duplication. The first batch's
files and source run reference remained unchanged. These are simulated HTTP
responses, not new Census downloads, and all temporary files were removed.

Five damaged-cache cases stopped with cache_error and no HTTP attempt: missing
raw file, missing metadata, changed raw checksum, wrong request parameters and
wrong scope. Existing test inputs were not overwritten. A missing processed
CSV was separately rebuilt exactly from its valid raw/metadata cache with no
HTTP call. No production file was removed or corrupted for these checks.

## Reproduction and handoff

Preview validates the complete inventory without rerunning extraction:

```bash
python -m pipeline.verify_extraction_resume
```

To repeat the strictly offline cached rerun and temporary scenarios:

```bash
python -m pipeline.verify_extraction_resume --execute
```

Missing or changed production inputs stop during preflight; the verifier never
downloads replacements or reads credentials. Execute regenerates processed CSVs
and creates a new ignored execution report, then updates these two small reports.
This requires the local snapshot matching the reviewed Phase 5.4 inventory;
a Git clone alone does not include the ignored caches. A separate fresh download
has different retrieval metadata and needs its own reviewed baseline.
Comparison failures produce a nonzero exit status; earlier data are not silently
repaired. Ctrl+C is tested; a hard kill or disk failure can still leave only the
last completed checkpoint. Phase 5.6 completeness verification, Phase 5.7's
handoff and later full-dataset quality auditing/loading remain pending.
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Run offline rerun and temporary scenarios.")
    args = parser.parse_args()
    try:
        run(**vars(args))
    except (ValueError, OSError, KeyError, TypeError):
        raise SystemExit("FAIL: Review frozen scope, cache inventory and saved verification evidence; no network fallback.") from None
