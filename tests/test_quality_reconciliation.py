"""Phase 6.6 checks source-row outcomes and refuses changed handoff evidence."""

from contextlib import redirect_stdout
import io
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_quality_handoff as handoff_fixtures
from pipeline import prepare_quality_handoff as handoff
from pipeline import reconcile_quality as reconcile
from pipeline import verify_quality_inputs as inputs
from pipeline.verify_extraction_resume import offline_guard


class ReconciliationTests(unittest.TestCase):
    def fixture(self, directory, changes=({},), status=200):
        root, args = handoff_fixtures.QualityHandoffTests().fixture(directory, changes, status)
        with offline_guard(), patch.object(handoff, "prepare", return_value=args), redirect_stdout(io.StringIO()):
            handoff.run(root=root)
        return root, args

    def audit(self, root, args):
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
        with offline_guard():
            result = reconcile.audit(root, prepared=args)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in root.rglob("*") if p.is_file()})
        return result

    def test_each_source_row_has_one_outcome(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"CTY_CODE": "-"}, {"GEN_VAL_MO": "bad"}))
            result = self.audit(root, args)
            self.assertEqual(tuple(result["totals"][k] for k in
                ("raw_rows", "accepted_rows", "excluded_rows", "rejected_rows")), (3, 1, 1, 1))
            self.assertFalse(result["ready_for_mysql"])

    def test_warning_does_not_become_a_fourth_outcome(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({"VES_WGT_MO": None},))
            result = self.audit(root, args)
            self.assertEqual((result["totals"]["raw_rows"], result["totals"]["accepted_rows"],
                              result["totals"]["warning_rows"]), (1, 1, 1))

    def test_no_data_source_has_zero_outcomes(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, (), status=204)
            result = self.audit(root, args)
            self.assertEqual(result["totals"]["raw_rows"], 0)
            self.assertEqual(result["totals"]["accepted_rows"], 0)

    def test_wrong_candidate_count_fails_without_publishing(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            path = root / handoff.MANIFEST
            candidate = json.loads(path.read_bytes())
            candidate["batches"][0]["candidate_rows"] = 2
            path.write_text(json.dumps(candidate))
            result_path = root / handoff.RESULTS
            result = json.loads(result_path.read_bytes())
            result["candidate_manifest"].update(sha256=inputs.sha(path.read_bytes()), bytes=path.stat().st_size)
            result_path.write_text(json.dumps(result))
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), self.assertRaises(ValueError):
                reconcile.run(root=root)
            self.assertFalse((root / reconcile.RESULTS).exists())

    def test_changed_source_fails_without_publishing(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            source = root / args[1]["batches"][0]["files"]["raw_json"]
            source.write_bytes(source.read_bytes() + b" ")
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), self.assertRaises(ValueError):
                reconcile.run(root=root)
            self.assertFalse((root / reconcile.RESULTS).exists())

    def test_repeated_terminal_row_is_rejected(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({"CTY_CODE": "-"},))
            saved = json.loads((root / handoff.RESULTS).read_bytes())
            ref = saved["prior_evidence"]["6.2"]["row_artifact"]
            content = (root / ref["path"]).read_bytes()
            (root / ref["path"]).write_bytes(content + content)
            ref.update(sha256=inputs.sha(content + content), bytes=len(content + content), records=2)
            with self.assertRaisesRegex(ValueError, "Repeated outcome"):
                reconcile.terminal_rows(root, saved["prior_evidence"])

    def test_missing_terminal_evidence_fails_without_publishing(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"CTY_CODE": "-"}))
            saved = json.loads((root / handoff.RESULTS).read_bytes())
            ref = saved["prior_evidence"]["6.2"]["row_artifact"]
            (root / ref["path"]).write_bytes(b"")
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), self.assertRaises(ValueError):
                reconcile.run(root=root)
            self.assertFalse((root / reconcile.RESULTS).exists())

    def test_run_writes_report_and_preserves_candidate_status(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), redirect_stdout(io.StringIO()):
                reconcile.run(root=root)
            result = json.loads((root / reconcile.RESULTS).read_bytes())
            self.assertTrue((root / reconcile.REPORT).exists())
            self.assertEqual(result["input_approval"], "pending_phase6_7_review")
            self.assertEqual(result["totals"]["accepted_rows"], 1)


if __name__ == "__main__":
    unittest.main()
