"""Structural input verification, without real data changes, API or SQL."""

from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline import extract_mvp as extractor
from pipeline import verify_quality_inputs as verifier
from pipeline.plan_extraction import build_request_manifest
from pipeline.scope import ROOT, SOURCE_FILES, load_frozen_scope
from pipeline.verify_extraction_resume import SimulatedSession, offline_guard


class QualityInputTests(unittest.TestCase):
    def fixture(self, directory):
        root = Path(directory).resolve()
        scope = load_frozen_scope()
        scope = replace(scope, months=("2019-01",), ports=scope.ports[:1])
        with offline_guard(), redirect_stdout(io.StringIO()):
            execution = extractor.run(execute=True, root=root, scope=scope,
                                      session=SimulatedSession(), key="offline-fixture-key")
        manifest = build_request_manifest(scope)
        batch = execution["batches"][0]
        files = {}
        hashes = {}
        for kind, path in batch["files"].items():
            content = (root / path).read_bytes()
            hashes[path] = {"sha256": verifier.sha(content), "bytes": len(content)}
            files[kind] = {"path": path, **hashes[path]}
        baseline = {"batches": [{"batch_id": batch["batch_id"], "files": files,
                    "rows": batch["rows"], "data_status": batch["data_status"],
                    "retrieved_at_utc": batch["source"]["retrieved_at_utc"],
                    "source_extraction_run_id": batch["source"]["extraction_run_id"]}]}
        fingerprint = verifier.sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())
        return root, scope, manifest, baseline, execution, {}, fingerprint

    def payload(self):
        header = sorted(verifier.REQUIRED_RAW_FIELDS)
        return [header, ["1"] * len(header)]

    def test_valid_snapshot_is_read_only_and_not_final_row_approval(self):
        with TemporaryDirectory() as directory:
            args = self.fixture(directory)
            before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in args[0].rglob("*") if p.is_file()}
            with offline_guard():
                result = verifier.audit(*args)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["totals"]["files_read"], 3)
            self.assertEqual(result["totals"]["verified_batches"], 1)
            self.assertFalse(result["row_level_quality_audit_complete"])
            self.assertTrue(result["phase6_2_through_6_7_pending"])
            for p, value in before.items():
                self.assertEqual(value, (p.read_bytes(), p.stat().st_mtime_ns))

    def test_agreeing_repeated_and_optional_columns_are_accepted(self):
        payload = self.payload()
        payload[0] += ["PORT", "optional_column"]
        payload[1] += ["1", "anything"]
        self.assertEqual(verifier.raw_structure(payload, 200), (1, ["PORT"]))
        payload[1][-2] = "conflict"
        with self.assertRaisesRegex(verifier.StructureError, "conflicting_repeated"):
            verifier.raw_structure(payload, 200)

    def test_missing_field_invalid_header_table_and_row_width_fail(self):
        for case in ("missing_field", "short_row", "long_row", "bad_header", "not_table"):
            with self.subTest(case=case):
                payload = self.payload()
                if case == "missing_field":
                    payload[0].pop(); payload[1].pop()
                elif case == "short_row":
                    payload[1].pop()
                elif case == "long_row":
                    payload[1].append("extra")
                elif case == "bad_header":
                    payload[0][0] = 123
                else:
                    payload = {"error": "not a table"}
                with self.assertRaises(verifier.StructureError):
                    verifier.raw_structure(payload, 200)

    def test_no_data_requires_valid_saved_representation(self):
        self.assertEqual(verifier.raw_structure(None, 204), (0, []))
        self.assertEqual(verifier.raw_structure(self.payload()[:1], 200), (0, []))
        for payload, status in (([], 200), (self.payload(), 204), (None, 403), (None, True)):
            with self.subTest(status=status), self.assertRaises(verifier.StructureError):
                verifier.raw_structure(payload, status)

    def test_structural_check_does_not_convert_or_validate_numeric_cells(self):
        payload = self.payload()
        payload[1][payload[0].index("GEN_VAL_MO")] = "invalid-numeric-6.3-must-reject"
        self.assertEqual(verifier.raw_structure(payload, 200), (1, []))
        self.assertEqual(payload[1][payload[0].index("GEN_VAL_MO")], "invalid-numeric-6.3-must-reject")

    def test_csv_header_width_and_encoding_checks(self):
        header = ",".join(extractor.OUTPUT_FIELDS)
        self.assertEqual(verifier.csv_structure((header + "\r\n").encode()), 0)
        for content in (b"wrong,header\n", (header + "\nx,y\n").encode()):
            with self.assertRaises(verifier.StructureError):
                verifier.csv_structure(content)
        with self.assertRaises(UnicodeError):
            verifier.csv_structure(b"\xff")

    def test_missing_and_changed_files_fail_without_repair(self):
        for kind in ("raw_json", "metadata_json", "processed_csv"):
            for missing in (True, False):
                with self.subTest(kind=kind, missing=missing), TemporaryDirectory() as directory:
                    args = self.fixture(directory)
                    path = args[0] / args[2]["batches"][0]["files"][kind]
                    if missing:
                        path.unlink()
                    else:
                        path.write_bytes(b"damaged fixture")
                    with offline_guard():
                        result = verifier.audit(*args)
                    self.assertEqual(result["status"], "failed")
                    self.assertEqual(result["totals"]["confirmed_no_data_batches"], 0)
                    self.assertIn("incomplete_input_file_set" if missing else "snapshot_fingerprint_mismatch", result["global_issues"])
                    self.assertFalse(path.exists()) if missing else self.assertEqual(path.read_bytes(), b"damaged fixture")

    def test_metadata_request_and_raw_schema_failures_are_diagnosed(self):
        for case in ("request", "schema"):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                args = self.fixture(directory)
                path = args[0] / args[2]["batches"][0]["files"]["metadata_json" if case == "request" else "raw_json"]
                data = json.loads(path.read_bytes())
                if case == "request":
                    data["request"]["PORT"] = "9999"
                else:
                    i = data[0].index("GEN_VAL_MO")
                    for row in data: row.pop(i)
                path.write_bytes(extractor.json_bytes(data))
                with offline_guard():
                    result = verifier.audit(*args)
                self.assertIn("metadata_request_mismatch" if case == "request" else "missing_raw_fields", result["batches"][0]["issues"])

    def test_failed_audit_writes_reports_and_returns_error(self):
        with TemporaryDirectory() as directory:
            args = self.fixture(directory)
            path = args[0] / args[2]["batches"][0]["files"]["processed_csv"]
            path.unlink()
            with offline_guard(), patch.object(verifier, "prepare", return_value=args[1:]), \
                    redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "verification failed"):
                verifier.run(root=args[0])
            result = json.loads((args[0] / verifier.RESULTS).read_bytes())
            self.assertEqual(result["status"], "failed")
            self.assertIn("missing_unreadable_or_unsafe_processed_csv", result["batches"][0]["issues"])
            self.assertIn("FAILED", (args[0] / verifier.REPORT).read_text())

    def test_reference_path_tampering_stops_before_credential_access(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in (*SOURCE_FILES, "config/frozen_scope_v1.json", "config/frozen_scope_v1.sha256",
                         "reports/phase5_request_manifest.json", "reports/phase5_extraction_results.json"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            path = root / "reports/phase5_extraction_results.json"
            baseline = json.loads(path.read_bytes())
            baseline["batches"][0]["files"]["raw_json"]["path"] = ".env"
            path.write_bytes(extractor.json_bytes(baseline))
            with offline_guard(), self.assertRaisesRegex(ValueError, "inventory path"):
                verifier.run(root=root)
            self.assertFalse((root / verifier.RESULTS).exists())


if __name__ == "__main__":
    unittest.main()
