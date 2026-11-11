"""Phase 6.7 approval gates and SHA-bound Phase 7 handoff."""

from contextlib import redirect_stdout
import io
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_quality_handoff as handoff_fixtures
from pipeline import approve_quality as approval
from pipeline import prepare_quality_handoff as handoff
from pipeline import reconcile_quality as reconciliation
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import json_bytes
from pipeline.verify_extraction_resume import offline_guard


class QualityApprovalTests(unittest.TestCase):
    def fixture(self, directory, changes=({},), status=200):
        root, prepared = handoff_fixtures.QualityHandoffTests().fixture(directory, changes, status)
        with offline_guard(), patch.object(handoff, "prepare", return_value=prepared), redirect_stdout(io.StringIO()):
            handoff.run(root=root)
        with offline_guard():
            current = reconciliation.audit(root, prepared=prepared)

        # The compact handoff fixture omits some Phase 6.1 summary fields.
        input_path = root / inputs.RESULTS
        source = json.loads(input_path.read_bytes())
        source.update(scope_sha256=prepared[0].sha256,
                      dataset_fingerprint_sha256=current["dataset_fingerprint_sha256"],
                      totals={"verified_batches": 1, "failed_batches": 0,
                              "files_read": 3, "raw_rows": current["totals"]["raw_rows"]},
                      inputs_unchanged_during_check=True, global_issues=[])
        input_path.write_bytes(json_bytes(source))
        handoff_path = root / handoff.RESULTS
        saved = json.loads(handoff_path.read_bytes())
        saved["prior_evidence"]["6.1"]["results_sha256"] = inputs.sha(input_path.read_bytes())
        handoff_path.write_bytes(json_bytes(saved))
        current["phase6_5_results_sha256"] = inputs.sha(handoff_path.read_bytes())
        (root / reconciliation.RESULTS).write_bytes(json_bytes(current))
        return root, prepared, current

    def evaluate(self, root, prepared, current):
        with offline_guard():
            return approval.evaluate(root, prepared, current)

    def test_approved_manifest_binds_prior_evidence_without_copying_csv(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory)
            result = self.evaluate(root, prepared, current)
            self.assertTrue(result["ready_for_mysql"])
            self.assertEqual(result["status"], "approved_for_phase7")
            self.assertEqual((result["approved_batch_count"], result["approved_row_count"]), (1, 1))
            self.assertEqual(result["candidate_manifest"]["path"], str(handoff.MANIFEST))
            self.assertEqual(result["quality_summary"]["failed_rules"], 0)
            self.assertEqual(result["row_outcomes"]["raw_rows"], 1)

    def test_warning_is_reported_but_does_not_block_accepted_row(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory, ({"VES_WGT_MO": None},))
            result = self.evaluate(root, prepared, current)
            self.assertEqual(result["row_outcomes"]["accepted_rows"], 1)
            self.assertEqual(result["quality_summary"]["warning_rules"], 1)
            self.assertEqual(result["quality_summary"]["measure_profiles"]["VES_WGT_MO"]["missing"], 1)

    def test_rejected_source_row_blocks_approval(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory, ({"GEN_VAL_MO": "bad"},))
            with self.assertRaises(ValueError):
                self.evaluate(root, prepared, current)
            self.assertFalse((root / approval.APPROVED).exists())

    def test_changed_reconciliation_count_blocks_approval(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory)
            path = root / reconciliation.RESULTS
            saved = json.loads(path.read_bytes())
            saved["totals"]["accepted_rows"] += 1
            path.write_bytes(json_bytes(saved))
            with self.assertRaisesRegex(ValueError, "differs"):
                self.evaluate(root, prepared, current)

    def test_changed_rule_evidence_blocks_approval(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory)
            saved = json.loads((root / handoff.RESULTS).read_bytes())
            path = root / saved["quality_rule_artifact"]["path"]
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                self.evaluate(root, prepared, current)

    def test_changed_source_fails_before_publication(self):
        with TemporaryDirectory() as directory:
            root, prepared, _ = self.fixture(directory)
            path = root / prepared[1]["batches"][0]["files"]["raw_json"]
            path.write_bytes(path.read_bytes() + b" ")
            with offline_guard(), patch.object(handoff, "prepare", return_value=prepared), self.assertRaises(ValueError):
                approval.run(root=root)
            self.assertFalse((root / approval.APPROVED).exists())

    def test_all_no_data_batches_do_not_receive_loading_approval(self):
        with TemporaryDirectory() as directory:
            root, prepared, current = self.fixture(directory, (), status=204)
            with self.assertRaisesRegex(ValueError, "missing observations"):
                self.evaluate(root, prepared, current)


if __name__ == "__main__":
    unittest.main()
