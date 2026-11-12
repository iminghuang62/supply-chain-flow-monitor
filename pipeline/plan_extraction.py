"""Save or check Phase 5's full request manifest without secrets, API or SQL access.

Generate: python -m pipeline.plan_extraction
Verify existing bytes: python -m pipeline.plan_extraction --check
"""

import argparse
from pathlib import Path

from pipeline.extract_mvp import API_URL, atomic_write, cache_paths, json_bytes, plan_batches, request_params
from pipeline.freeze_scope import freeze_scope
from pipeline.scope import ROOT


MANIFEST_PATH = Path("reports/phase5_request_manifest.json")


def build_request_manifest(scope):
    """One shared parameter set plus every exact month-port request and file path."""
    batches = plan_batches(scope)
    varying = ("YEAR", "MONTH", "PORT")
    shared = {key: value for key, value in request_params(scope, batches[0]).items()
              if key not in varying}
    entries = []
    identifiers, paths = set(), set()
    for batch in batches:
        params = request_params(scope, batch)
        if {key: value for key, value in params.items() if key not in varying} != shared:
            raise ValueError("Full extraction batches must use the same frozen filters.")
        batch_id = f"{batch.period}_{batch.port_code}_all_hs2"
        files = dict(zip(("raw_json", "metadata_json", "processed_csv"),
                         (path.as_posix() for path in cache_paths(Path(), scope, batch))))
        if batch_id in identifiers or any(path in paths for path in files.values()):
            raise ValueError("Manifest contains a repeated batch ID or output path.")
        identifiers.add(batch_id)
        paths.update(files.values())
        entries.append({"batch_id": batch_id, "period": batch.period,
                        "request_parameters": {key: params[key] for key in varying},
                        "files": files})
    return {
        "schema_version": 1,
        "scope_version": scope.scope_version,
        "scope_sha256": scope.sha256,
        "start_month": scope.start_month,
        "end_month": scope.end_month,
        "counts": {"months": len(scope.months), "ports": len(scope.ports),
                   "hs2_groups": len(scope.hs2_codes), "countries": len(scope.country_codes),
                   "batches": len(entries),
                   "maximum_rows_per_batch": len(scope.hs2_codes) * len(scope.country_codes),
                   "possible_flow_keys": scope.logical_combination_count},
        "endpoint": API_URL,
        "shared_request_parameters": shared,
        "request_rule": "Merge shared_request_parameters with each batch's request_parameters.",
        "batch_order": "Chronological month, then port order from the frozen scope.",
        "note": "This is a request checklist, not download evidence. Missing observations are not zeros.",
        "batches": entries,
    }


def run(*, root=ROOT, check=False):
    root = Path(root)
    # Verify source selections as well as the saved snapshot before planning.
    scope, _ = freeze_scope(root=root, check_only=True)
    manifest = build_request_manifest(scope)
    path = root / MANIFEST_PATH
    content = json_bytes(manifest)
    if check:
        if not path.is_file() or path.read_bytes() != content:
            raise ValueError("Request manifest is missing or differs from the current frozen plan.")
    else:
        atomic_write(path, content)
    print(f"{'Verified' if check else 'Saved'} {len(manifest['batches']):,} batches: {MANIFEST_PATH}")
    print("Offline planning only; no credentials, downloads or database access.")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check existing manifest without writing.")
    args = parser.parse_args(argv)
    try:
        return run(**vars(args))
    except (ValueError, OSError, TypeError, KeyError) as error:
        raise SystemExit(f"Manifest planning stopped: {error}") from None


if __name__ == "__main__":
    main()
