"""Completeness failures and confirmed empty outcomes in disposable snapshots."""

from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pipeline import extract_mvp as extractor
from pipeline import verify_extraction_completeness as verifier
from pipeline.plan_extraction import build_request_manifest
from pipeline.scope import ROOT, SOURCE_FILES, load_frozen_scope
from pipeline.verify_extraction_resume import SimulatedSession, offline_guard


class CompletenessTests(unittest.TestCase):
    def fixture(self, directory, *, empty=None, missing_weight=False):
        root = Path(directory).resolve()
        scope = replace(load_frozen_scope(), months=("2019-01",), ports=load_frozen_scope().ports[:2])
        class Session(SimulatedSession):
            def get(self, url, *, params, **kwargs):
                response = super().get(url, params=params, **kwargs)
                payload = response.json()
                if missing_weight:
                    payload[1][payload[0].index("VES_WGT_MO")] = None
                if empty == 204:
                    return SimpleNamespace(status_code=204, content=b"", headers={})
                if empty == 200:
                    payload = payload[:1]
                content = extractor.json_bytes(payload)
                return SimpleNamespace(status_code=200, content=content, text=content.decode(),
                                       headers={}, json=lambda: payload)
        with offline_guard(), redirect_stdout(io.StringIO()):
            execution = extractor.run(execute=True, root=root, scope=scope,
                                      session=Session(), key="offline-fixture-key")
        manifest = build_request_manifest(scope)
        entries, total_bytes = [], 0
        for batch in execution["batches"]:
            files = {}
            for kind, path in batch["files"].items():
                content = (root / path).read_bytes()
                total_bytes += len(content)
                files[kind] = {"path": path, "sha256": verifier.sha(content), "bytes": len(content)}
            entries.append({"batch_id": batch["batch_id"], "files": files, "rows": batch["rows"],
                            "data_status": batch["data_status"], "quality_flagged_rows": batch["quality_flagged_rows"],
                            "retrieved_at_utc": batch["source"]["retrieved_at_utc"],
                            "source_extraction_run_id": batch["source"]["extraction_run_id"]})
        baseline = {"batches": entries, "execution": {"totals": execution["totals"]},
                    "saved_files": {"combined_bytes": total_bytes}}
        return root, scope, manifest, baseline, execution, {}

    def test_valid_snapshot_matches_every_representation_without_input_writes(self):
        with TemporaryDirectory() as directory:
            args = self.fixture(directory, missing_weight=True)
            root = args[0]
            before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
            with offline_guard():
                result = verifier.audit(*args)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["totals"]["processed_rows"], 2)
            self.assertEqual(result["totals"]["quality_flagged_rows"], 2)
            self.assertEqual(result["monthly_coverage"][0]["validated_ports"], 2)
            self.assertEqual(result["global_issues"], [])
            self.assertTrue(all(value == (p.read_bytes(), p.stat().st_mtime_ns) for p, value in before.items()))
            # Missing vessel weight remains empty while the reported air zero is 0.
            csv_path = root / args[2]["batches"][0]["files"]["processed_csv"]
            text = csv_path.read_text()
            self.assertIn(",1000,,0,5,", text)

    def test_valid_204_and_header_only_200_are_confirmed_no_data(self):
        for status in (204, 200):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                args = self.fixture(directory, empty=status)
                with offline_guard():
                    result = verifier.audit(*args)
                self.assertEqual(result["status"], "complete")
                self.assertEqual(result["totals"]["confirmed_no_data_batches"], 2)
                self.assertEqual(result["totals"]["processed_rows"], 0)

    def test_missing_file_is_failure_and_never_confirmed_empty(self):
        with TemporaryDirectory() as directory:
            args = self.fixture(directory)
            (args[0] / args[2]["batches"][0]["files"]["raw_json"]).unlink()
            with offline_guard():
                result = verifier.audit(*args)
            self.assertEqual(result["status"], "failed")
            self.assertIn("missing_or_unsafe_raw_json", result["batches"][0]["issues"])
            self.assertEqual(result["totals"]["confirmed_no_data_batches"], 0)

    def test_mismatches_are_reported_without_repair(self):
        for case in ("csv_value", "csv_duplicate", "metadata_request", "metadata_count", "raw_scope", "false_no_data"):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                args = self.fixture(directory)
                root, _, manifest, _, _, _ = args
                files = manifest["batches"][0]["files"]
                kind = "processed_csv" if case.startswith("csv") else "raw_json" if case == "raw_scope" else "metadata_json"
                path = root / files[kind]
                if kind == "processed_csv":
                    content = path.read_bytes()
                    content = content.replace(b",1000,", b",9999,") if case == "csv_value" else content + content.splitlines(keepends=True)[1]
                else:
                    content = json.loads(path.read_bytes())
                    if case == "raw_scope":
                        content[1][content[0].index("YEAR")] = "2099"
                    elif case == "metadata_request":
                        content["request"]["PORT"] = "9999"
                    elif case == "metadata_count":
                        content["row_count"] = 123
                    else:
                        content["http_status"] = 204
                        content["data_status"] = "no_data"
                    content = extractor.json_bytes(content)
                path.write_bytes(content)
                with offline_guard():
                    result = verifier.audit(*args)
                self.assertEqual(result["status"], "failed")
                self.assertEqual(path.read_bytes(), content)
                self.assertTrue(result["batches"][0]["issues"])
                expected = {"csv_value": "raw_csv_content_mismatch", "csv_duplicate": "duplicate_csv_business_keys",
                            "metadata_request": "metadata_request_mismatch", "metadata_count": "row_count_mismatch",
                            "raw_scope": "invalid_raw_csv_or_metadata", "false_no_data": "invalid_raw_csv_or_metadata"}
                self.assertIn(expected[case], result["batches"][0]["issues"])
                self.assertEqual(result["totals"]["confirmed_no_data_batches"], 0)

    def test_original_execution_missing_duplicate_failed_and_wrong_counts(self):
        for case in ("missing", "duplicate", "failed", "counts"):
            with self.subTest(case=case), TemporaryDirectory() as directory:
                args = self.fixture(directory)
                execution = args[4]
                if case == "missing":
                    execution["batches"].pop()
                elif case == "duplicate":
                    execution["batches"].append(execution["batches"][0])
                elif case == "failed":
                    execution["batches"][0]["status"] = "failed"
                else:
                    execution["batches"][0]["processed_rows"] = 20
                with offline_guard():
                    result = verifier.audit(*args)
                self.assertEqual(result["status"], "failed")
                self.assertTrue(result["global_issues"] or result["totals"]["failed_batches"])

    def test_failed_audit_writes_actionable_reports_and_exits_with_error(self):
        with TemporaryDirectory() as directory:
            args = self.fixture(directory)
            root = args[0]
            (root / args[2]["batches"][0]["files"]["processed_csv"]).unlink()
            with offline_guard(), patch.object(verifier, "load_inputs", return_value=args[1:]), \
                    redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "audit failed"):
                verifier.run(root=root)
            result = json.loads((root / verifier.RESULTS).read_bytes())
            self.assertEqual(result["status"], "failed")
            self.assertIn("missing_or_unsafe_processed_csv", result["batches"][0]["issues"])
            self.assertIn("FAILED", (root / verifier.REPORT).read_text())

    def test_untrusted_inventory_cannot_redirect_reads_to_env(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for name in (*SOURCE_FILES, "config/frozen_scope_v1.json", "config/frozen_scope_v1.sha256",
                         str(verifier.MANIFEST_PATH), str(verifier.BASELINE)):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            path = root / verifier.BASELINE
            baseline = json.loads(path.read_bytes())
            baseline["batches"][0]["files"]["raw_json"]["path"] = ".env"
            path.write_bytes(extractor.json_bytes(baseline))
            with offline_guard(), self.assertRaisesRegex(ValueError, "inventory path"):
                verifier.load_inputs(root)


if __name__ == "__main__":
    unittest.main()
