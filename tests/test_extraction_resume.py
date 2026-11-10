"""Offline safeguards and real extractor recovery in disposable fixtures."""
from pathlib import Path
import json
import shutil
import socket
import tempfile
import unittest

import dotenv
import requests

from pipeline import verify_extraction_resume as verifier
from pipeline.scope import ROOT, SOURCE_FILES, load_frozen_scope


class ExtractionResumeTests(unittest.TestCase):
    def test_interruption_resume_and_all_six_cache_cases(self):
        result = verifier.temporary_checks(load_frozen_scope())
        self.assertTrue(result["simulated"])
        self.assertEqual((result["interrupted_status"], result["resumed_status"]), ("interrupted", "complete"))
        self.assertEqual((result["resumed_cached_batches"], result["resumed_mock_downloads"], result["unique_records"]), (1, 2, 3))
        self.assertEqual(len(result["resumed_mock_request_ids"]), 2)
        self.assertTrue(result["completed_files_and_source_provenance_unchanged"])
        self.assertEqual(len(result["cache_cases"]), 6)
        for name, case in result["cache_cases"].items():
            self.assertEqual(case["http_calls"], 0)
            self.assertTrue(case["existing_files_unchanged"])
            self.assertEqual(case["status"], "rebuilt_from_cache" if name == "missing_csv" else "stopped_safely")

    def test_guard_blocks_requests_sockets_and_environment_access(self):
        blocked = verifier.NoNetworkSession()
        with verifier.offline_guard():
            for function in (socket.socket, dotenv.load_dotenv, requests.Session):
                with self.assertRaises(ValueError):
                    function()
            with self.assertRaises(ValueError):
                blocked.get("https://example.invalid")
        self.assertEqual(blocked.calls, 1)

    def fixture(self, directory):
        root = Path(directory)
        for name in (*SOURCE_FILES, "config/frozen_scope_v1.json", "config/frozen_scope_v1.sha256",
                     str(verifier.MANIFEST), str(verifier.BASELINE)):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        return root

    def test_preflight_rejects_unsafe_inventory_path_before_reading_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.fixture(directory)
            path = root / verifier.BASELINE
            baseline = json.loads(path.read_bytes())
            baseline["batches"][0]["files"]["raw_json"]["path"] = ".env"
            path.write_text(json.dumps(baseline))
            with verifier.offline_guard(), self.assertRaisesRegex(ValueError, "Baseline path differs"):
                verifier.prepare(root)
            self.assertFalse((root / "data").exists())

    def test_missing_or_changed_production_cache_stops_without_a_session(self):
        for changed in (False, True):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as directory:
                root = self.fixture(directory)
                baseline = json.loads((root / verifier.BASELINE).read_bytes())
                if changed:
                    # One altered first file is sufficient; remaining paths are intentionally missing.
                    path = root / baseline["batches"][0]["files"]["raw_json"]["path"]
                    path.parent.mkdir(parents=True)
                    path.write_bytes(b"changed cache")
                message = "Cached files differ" if changed else "required cached file is missing"
                with verifier.offline_guard(), self.assertRaisesRegex(ValueError, message):
                    verifier.run(execute=True, root=root)
                self.assertFalse((root / "reports/phase5_resume_results.json").exists())
                self.assertFalse((root / "reports/generated").exists())


if __name__ == "__main__":
    unittest.main()
