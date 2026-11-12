"""Offline contract checks for the complete Phase 5 request checklist."""

from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pipeline import plan_extraction as planner
from pipeline.extract_mvp import json_bytes
from pipeline.scope import ROOT, SOURCE_FILES


class RequestManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in (*SOURCE_FILES, "config/frozen_scope_v1.json", "config/frozen_scope_v1.sha256"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / name).read_bytes())

    def run_plan(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            return planner.run(root=self.root, **kwargs)

    def test_full_request_contract_and_distinct_relative_outputs(self):
        manifest = self.run_plan()
        snapshot = json.loads((self.root / "config/frozen_scope_v1.json").read_bytes())
        batches = manifest["batches"]
        self.assertEqual(len(batches), 1260)
        self.assertEqual(len({batch["batch_id"] for batch in batches}), 1260)
        self.assertEqual(Counter(batch["period"] for batch in batches),
                         {f"{year}-{month:02}": 15 for year in range(2019, 2026) for month in range(1, 13)})
        paths = []
        for month in {batch["period"] for batch in batches}:
            self.assertEqual({b["request_parameters"]["PORT"] for b in batches if b["period"] == month},
                             set(snapshot["ports"]))
        for batch in batches:
            params = {**manifest["shared_request_parameters"], **batch["request_parameters"]}
            self.assertEqual(f"{params['YEAR']}-{params['MONTH']}", batch["period"])
            self.assertEqual(params["I_COMMODITY"], snapshot["hs2_codes"])
            self.assertEqual(params["CTY_CODE"], snapshot["country_codes"])
            self.assertEqual((params["COMM_LVL"], params["SUMMARY_LVL"]), ("HS2", "DET"))
            self.assertNotIn("key", params)
            stem = f"mvp_v1/{batch['period']}/{params['PORT']}_all_hs2"
            self.assertEqual(batch["files"], {"raw_json": f"data/raw/{stem}.json",
                             "metadata_json": f"data/raw/{stem}.meta.json",
                             "processed_csv": f"data/processed/{stem}.csv"})
            paths.extend(batch["files"].values())
        self.assertEqual(len(set(paths)), 3780)
        self.assertTrue(all(not Path(p).is_absolute() and ".." not in Path(p).parts for p in paths))
        self.assertEqual(batches[0]["batch_id"], "2019-01_2704_all_hs2")
        self.assertEqual(batches[-1]["batch_id"], "2025-12_1303_all_hs2")

    def test_generation_is_deterministic_and_needs_no_credentials_or_connections(self):
        with patch("dotenv.load_dotenv", side_effect=AssertionError("secret access")), \
                patch("socket.socket", side_effect=AssertionError("network/database access")):
            self.run_plan()
            path = self.root / planner.MANIFEST_PATH
            before = path.read_bytes()
            self.run_plan()
            self.assertEqual(path.read_bytes(), before)
            stamp = path.stat().st_mtime_ns
            self.run_plan(check=True)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertFalse((self.root / "data").exists())
        self.assertFalse((self.root / "reports/generated").exists())

    def test_check_rejects_missing_or_edited_manifest_without_replacing_it(self):
        with self.assertRaises(ValueError):
            self.run_plan(check=True)
        self.run_plan()
        path = self.root / planner.MANIFEST_PATH
        edited = json.loads(path.read_bytes())
        edited["batches"].pop()
        path.write_bytes(json_bytes(edited))
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            self.run_plan(check=True)
        self.assertEqual(path.read_bytes(), before)

    def test_source_selection_drift_stops_before_manifest_is_written(self):
        path = self.root / "config/selected_ports.json"
        selected = json.loads(path.read_bytes())
        selected["ports"] = list(reversed(selected["ports"]))
        path.write_bytes(json_bytes(selected))
        with self.assertRaises(ValueError):
            self.run_plan()
        self.assertFalse((self.root / planner.MANIFEST_PATH).exists())


if __name__ == "__main__":
    unittest.main()
