"""Evidence and immutable-input helpers for Phase 9.6-9.13."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT


def digest(content):
    return hashlib.sha256(content).hexdigest()


def serializable(value):
    return json.loads(json.dumps(value, default=str))


def immutable(path, content):
    path = Path(path)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"Immutable evidence differs: {path.name}")
    else:
        atomic_write(path, content)


def complete(step, slug, title, body, details, *, folder=None):
    result = {"phase": f"9.{step}", "status": "complete",
              "checked_at_utc": datetime.now(timezone.utc).isoformat(), **serializable(details)}
    if folder is not None:
        receipt = Path(folder) / "receipts" / f"step{step}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.json"
        immutable(receipt, json_bytes(result))
        result["receipt_path"] = receipt.relative_to(ROOT).as_posix()
    atomic_write(ROOT / f"reports/phase9_{step}_{slug}_results.json", json_bytes(result))
    atomic_write(ROOT / f"reports/phase9_{step}_{slug}_report.md", (f"# Phase 9.{step}: {title}\n\n" + body + "\n").encode())
    return result


def load_run():
    latest = json.loads((ROOT / "reports/phase9_6_chronological_results.json").read_bytes())
    folder = (ROOT / latest["run_directory"]).resolve()
    if not folder.is_relative_to((ROOT / "reports/generated/phase9/runs").resolve()):
        raise ValueError("Analysis run path is outside the evidence directory.")
    manifest_bytes = (folder / "manifest.json").read_bytes()
    if digest(manifest_bytes) != latest["manifest_sha256"]:
        raise ValueError("Analysis manifest checksum differs from the recorded run.")
    manifest = json.loads(manifest_bytes)
    for name, expected in manifest["artifact_sha256"].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or digest(path.read_bytes()) != expected:
            raise ValueError(f"Analysis artifact checksum differs: {name}")
    return folder, manifest, json.loads((folder / "forecast_pairs.json").read_bytes())
