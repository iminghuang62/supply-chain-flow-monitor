"""Phase 7.1 file, scope and existing-fact preflight regressions."""

import csv
from decimal import Decimal
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline import approve_quality
from pipeline import preflight_full_load as preflight
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import OUTPUT_FIELDS, json_bytes


class FixtureScope:
    scope_version = "v1"
    sha256 = "a" * 64
    months = ("2019-01",)
    ports = ("2704",)
    hs2_codes = ("84",)
    country_codes = ("5700",)

    def validate_membership(self, *, period, port_code, hs2_code, country_code):
        if (period, port_code, hs2_code, country_code) != ("2019-01", "2704", "84", "5700"):
            raise ValueError("Outside fixture scope.")


def write(root, relative, content):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return {"path": relative, "sha256": inputs.sha(content), "bytes": len(content)}


def fixture(root):
    scope = FixtureScope()
    period, port = scope.months[0], scope.ports[0]
    paths = {"raw_json": f"data/raw/mvp_v1/{period}/{port}_all_hs2.json",
             "metadata_json": f"data/raw/mvp_v1/{period}/{port}_all_hs2.meta.json",
             "processed_csv": f"data/processed/mvp_v1/{period}/{port}_all_hs2.csv"}
    row = {field: "" for field in OUTPUT_FIELDS}
    row.update(period=period, port_code=port, country_code="5700", hs2_code="84",
               general_import_value_usd="100", vessel_shipping_weight_kg="0",
               air_shipping_weight_kg="", containerized_vessel_shipping_weight_kg="0",
               port_name="Los Angeles", country_name="China", hs2_description="Machinery",
               scope_version="v1", scope_sha256=scope.sha256)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=OUTPUT_FIELDS)
    writer.writeheader()
    writer.writerow(row)
    refs = {"raw_json": write(root, paths["raw_json"], b'[["PORT"],["2704"]]'),
            "metadata_json": write(root, paths["metadata_json"], b'{"http_status":200}'),
            "processed_csv": write(root, paths["processed_csv"], output.getvalue().encode())}
    files = {v["path"]: {"sha256": v["sha256"], "bytes": v["bytes"]} for v in refs.values()}
    fingerprint = inputs.sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
    candidate = {"status": "candidate_pending_phase6_6_and_6_7", "scope_sha256": scope.sha256,
                 "dataset_fingerprint_sha256": fingerprint, "batch_count": 1,
                 "files_per_batch": 3, "candidate_rows": 1,
                 "batches": [{"batch_id": f"{period}_{port}_all_hs2", "period": period,
                              "port_code": port, "raw_rows": 1, "candidate_rows": 1,
                              "excluded_rows": 0, "rejected_rows": 0, "files": refs}]}
    candidate_ref = write(root, "reports/phase6_candidate_input_manifest.json", json_bytes(candidate))
    reconciliation = {"status": "complete", "dataset_fingerprint_sha256": fingerprint,
                      "candidate_manifest_sha256": candidate_ref["sha256"],
                      "totals": {"accepted_rows": 1, "batches": 1}, "checks": {"all": True}}
    reconciliation_ref = write(root, "reports/phase6_reconciliation_results.json", json_bytes(reconciliation))
    prior = {}
    for phase, path in preflight.QUALITY_PATHS.items():
        ref = write(root, path, b'{"status":"complete"}')
        prior[phase] = {"results_path": path, "results_sha256": ref["sha256"]}
    rule = write(root, "reports/generated/phase6/handoff/fixture/quality_rules.jsonl", b"")
    rule["records"] = 0
    evidence = {}
    for phase, name in (("6.2", "scope"), ("6.3", "values"), ("6.4", "duplicates")):
        evidence[phase] = write(root, f"reports/generated/phase6/{name}/fixture/evidence.jsonl", b"")
        evidence[phase]["records"] = 0
    approved = {"status": "approved_for_phase7", "ready_for_mysql": True,
                "scope_sha256": scope.sha256, "dataset_fingerprint_sha256": fingerprint,
                "approved_batch_count": 1, "approved_row_count": 1,
                "row_outcomes": {"raw_rows": 1, "accepted_rows": 1, "rejected_rows": 0},
                "quality_summary": {"failed_rules": 0, "observed_business_keys": 1},
                "candidate_manifest": candidate_ref, "phase6_6_reconciliation": reconciliation_ref,
                "prior_quality_results": prior, "local_rule_evidence": rule,
                "local_row_evidence": evidence}
    write(root, str(approve_quality.APPROVED), json_bytes(approved))
    key = (period, port, "5700", "84")
    existing = {"version": "8.4.11", "database": "supplychain", "facts": {
        key: {"measures": (Decimal(100), Decimal(0), None, Decimal(0)),
              "labels": ("Los Angeles", "China", "Machinery")}}}
    return scope, approved, candidate, existing


class FullLoadPreflightTests(unittest.TestCase):
    def test_verified_files_and_exact_existing_fact_match(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, candidate, existing = fixture(root)
            saved, parsed, checks = preflight.prepare_inputs(root, scope)
            self.assertEqual(checks["files_checked"], 3)
            self.assertEqual(saved, approved)
            counts = preflight.compare_csv_to_facts(root, scope, saved, parsed, existing)
            self.assertEqual((counts["approved_csv_rows"], counts["matching_existing_facts"],
                              counts["candidate_new_facts"]), (1, 1, 0))

    def test_changed_or_missing_file_stops_before_database_access(self):
        for action in ("change", "remove"):
            with self.subTest(action=action), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                scope, _, candidate, _ = fixture(root)
                path = root / candidate["batches"][0]["files"]["raw_json"]["path"]
                if action == "change":
                    path.write_bytes(path.read_bytes() + b" ")
                else:
                    path.unlink()
                with patch.object(preflight, "read_existing_facts") as database:
                    with self.assertRaises((ValueError, OSError)):
                        preflight.audit(root, scope, object())
                    database.assert_not_called()
                self.assertFalse((root / preflight.RESULTS).exists())

    def test_changed_candidate_manifest_and_bad_approval_stop(self):
        for action in ("candidate", "approval"):
            with self.subTest(action=action), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                scope, _, _, _ = fixture(root)
                if action == "candidate":
                    path = root / "reports/phase6_candidate_input_manifest.json"
                    path.write_bytes(path.read_bytes() + b" ")
                else:
                    path = root / approve_quality.APPROVED
                    saved = json.loads(path.read_bytes())
                    saved["ready_for_mysql"] = False
                    path.write_bytes(json_bytes(saved))
                with self.assertRaises(ValueError):
                    preflight.prepare_inputs(root, scope)

    def test_null_zero_and_label_conflicts_stop(self):
        for kind in ("zero", "label"):
            with self.subTest(kind=kind), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                scope, approved, candidate, existing = fixture(root)
                key = next(iter(existing["facts"]))
                if kind == "zero":
                    existing["facts"][key]["measures"] = (Decimal(100), Decimal(0), Decimal(0), Decimal(0))
                else:
                    existing["facts"][key]["labels"] = ("Wrong label", "China", "Machinery")
                with self.assertRaises(ValueError):
                    preflight.compare_csv_to_facts(root, scope, approved, candidate, existing)

    def test_unexpected_existing_fact_stops(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, candidate, existing = fixture(root)
            existing["facts"][("2019-02", "2704", "5700", "84")] = next(iter(existing["facts"].values()))
            with self.assertRaisesRegex(ValueError, "outside the approved"):
                preflight.compare_csv_to_facts(root, scope, approved, candidate, existing)

    def test_duplicate_approved_csv_key_stops(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, candidate, existing = fixture(root)
            ref = candidate["batches"][0]["files"]["processed_csv"]
            path = root / ref["path"]
            lines = path.read_bytes().splitlines(keepends=True)
            path.write_bytes(b"".join(lines + lines[1:]))
            ref.update(sha256=inputs.sha(path.read_bytes()), bytes=path.stat().st_size)
            with self.assertRaisesRegex(ValueError, "duplicate business key"):
                preflight.compare_csv_to_facts(root, scope, approved, candidate, existing)

    def test_success_writes_only_local_reports(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, _, _, existing = fixture(root)
            with patch.object(preflight, "read_existing_facts", return_value=existing):
                result = preflight.run(root=root, scope=scope, connection=object())
            self.assertEqual(result["status"], "go")
            self.assertEqual(result["counts"]["matching_existing_facts"], 1)
            self.assertTrue((root / preflight.RESULTS).exists())
            self.assertTrue((root / preflight.REPORT).exists())


if __name__ == "__main__":
    unittest.main()
