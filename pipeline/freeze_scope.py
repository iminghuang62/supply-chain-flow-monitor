"""Create or verify a versioned scope snapshot without replacing existing files.

Default: python -m pipeline.freeze_scope
Read-only check: python -m pipeline.freeze_scope --check
An agreed scope change: python -m pipeline.freeze_scope --version v2
"""

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pipeline.scope import ROOT, SCOPE_FIELDS, SOURCE_FILES, FrozenScope, load_frozen_scope, validate_manifest


def build_manifest(root: Path, version: str) -> dict:
    if not re.fullmatch(r"v[1-9][0-9]*", version):
        raise ValueError("Use a positive scope version such as v1 or v2.")
    contents = {name: (root / name).read_bytes() for name in SOURCE_FILES}
    source = {name: json.loads(content) for name, content in contents.items()}
    if not all(isinstance(data, dict) for data in source.values()):
        raise ValueError("Scope source files must contain JSON objects.")
    project, ports, hs2, countries = (source[name] for name in SOURCE_FILES)
    if ports.get("ports") != hs2.get("ports") or ports.get("ports") != countries.get("ports"):
        raise ValueError("Selected port lists disagree across the source files.")
    if hs2.get("hs2_codes") != countries.get("hs2_codes"):
        raise ValueError("Selected HS2 lists disagree across the source files.")
    for field in ("start_month", "end_month"):
        if any(data.get(field) != ports.get(field) for data in (hs2, countries)):
            raise ValueError("Selection periods disagree across the source files.")
    manifest = {
        "schema_version": 1, "scope_version": version, "frozen": True,
        "start_month": project.get("start_month"), "end_month": project.get("end_month"),
        "selection_start_month": ports.get("start_month"), "selection_end_month": ports.get("end_month"),
        "ports": ports.get("ports"), "hs2_codes": hs2.get("hs2_codes"), "country_codes": countries.get("country_codes"),
        "source_files": {name: hashlib.sha256(content).hexdigest() for name, content in contents.items()},
    }
    validate_manifest(manifest)
    return manifest


def freeze_scope(root: Path = ROOT, version: str = "v1", check_only: bool = False) -> tuple[FrozenScope, bool]:
    """Return (verified scope, newly created); repeated runs preserve saved bytes."""
    root = Path(root)
    candidate = build_manifest(root, version)
    target = root / "config" / f"frozen_scope_{version}.json"
    checksum = target.with_suffix(".sha256")
    if target.exists() or checksum.exists():
        scope = load_frozen_scope(target, checksum)
        existing = json.loads(target.read_bytes())
        if any(existing.get(field) != candidate[field] for field in SCOPE_FIELDS):
            raise ValueError("Current dates or selections differ from the frozen scope. Preserve the existing version and review a new version.")
        return scope, False
    if check_only:
        raise ValueError("No frozen snapshot exists for this version. Create the freeze first.")
    candidate["frozen_at_utc"] = datetime.now(timezone.utc).isoformat()
    content = (json.dumps(candidate, indent=2) + "\n").encode("utf-8")
    # Exclusive creation prevents an existing version from being overwritten.
    with target.open("xb") as handle:
        handle.write(content)
    with checksum.open("x", encoding="utf-8") as handle:
        handle.write(hashlib.sha256(content).hexdigest() + "\n")
    return load_frozen_scope(target, checksum), True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify checksum and current source selections without writing files.")
    parser.add_argument("--version", default="v1", help="Version to create or check (default: v1); existing versions are never replaced.")
    args = parser.parse_args()
    try:
        scope, created = freeze_scope(version=args.version, check_only=args.check)
    except (ValueError, OSError, TypeError, KeyError) as error:
        raise SystemExit(f"Scope freeze stopped: {error}") from None
    print(f"{'Created' if created else 'Verified'} frozen scope {scope.scope_version}.")
    print(f"MVP: {scope.start_month} through {scope.end_month} ({len(scope.months)} months)")
    print(f"Selection: {scope.selection_start_month} through {scope.selection_end_month}")
    print(f"Members: {len(scope.ports)} ports, {len(scope.hs2_codes)} HS2 groups, {len(scope.country_codes)} countries")
    print(f"SHA-256: {scope.sha256}")
    print(f"Logical scope combinations: {scope.logical_combination_count:,} (not an observed row count)")


if __name__ == "__main__":
    main()
