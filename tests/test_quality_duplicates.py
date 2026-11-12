"""Duplicate dispositions, conflict quarantine and observed key coverage."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_quality_values as fixture_module
from pipeline import extract_mvp as extractor
from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_values as values_audit
from pipeline import verify_quality_duplicates as verifier
from pipeline.verify_extraction_resume import offline_guard


class QualityDuplicateTests(unittest.TestCase):
    def fixture(self, directory, changes=({},), status=200):
        root, args, _ = fixture_module.QualityValueTests().fixture(directory, changes, status=status)
        scope, manifest, baseline, prior = args
        prior = {**prior, "phase6_2_results_sha256": "fixture"}
        value_args = (scope, manifest, baseline, prior)
        evidence = []
        saved = values_audit.audit(root, *value_args, evidence.append)
        self.assertEqual(saved["status"], "complete")
        content = b"".join(json.dumps(record, ensure_ascii=True).encode() + b"\n" for record in evidence)
        artifact = root / "reports/generated/fixture_values.jsonl"
        artifact.write_bytes(content)
        saved["evidence_artifact"] = {"path": "reports/generated/fixture_values.jsonl",
            "sha256": inputs.sha(content), "bytes": len(content), "records": len(evidence)}
        (root / values_audit.RESULTS).write_bytes(extractor.json_bytes(saved))
        self.value_args = value_args
        return root, (scope, manifest, baseline, {
            "value_batches": saved["batches"], "value_totals": saved["totals"],
            "dataset_fingerprint_sha256": prior["dataset_fingerprint_sha256"]})

    def check(self, root, args):
        records = []
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
        with offline_guard():
            result = verifier.audit(root, *args, records.append)
        for p, value in before.items():
            self.assertEqual(value, (p.read_bytes(), p.stat().st_mtime_ns))
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["checks"]["every_batch_reconciles"])
        self.assertFalse(result["final_row_acceptance_complete"])
        return result, records

    def test_unique_key_and_missing_combinations_are_not_zero(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            result, records = self.check(root, args)
            t = result["totals"]
            self.assertEqual(records, [])
            self.assertEqual((t["accepted_rows"], t["possible_keys"], t["unobserved_keys"]), (1, 300, 299))
            self.assertEqual(result["coverage"]["months_with_accepted_rows"], 1)
            self.assertEqual(result["coverage"]["accepted_keys_by_port"], {args[0].ports[0]: 1})

    def test_identical_duplicate_has_one_canonical_and_documented_extra(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {}))
            result, records = self.check(root, args)
            t = result["totals"]
            self.assertEqual((t["accepted_rows"], t["duplicate_keys"], t["identical_duplicates_excluded"],
                              t["conflicting_rows_rejected"]), (1, 1, 1, 0))
            self.assertEqual([(r["source_row_number"], r["outcome"], r["reason"]) for r in records],
                             [(2, "excluded", "identical_duplicate_key")])
            self.assertEqual(records[0]["business_key"]["period"], "2019-01")
            self.assertEqual(records[0]["raw_record"]["GEN_VAL_MO"], "1000")

    def test_conflicting_measures_quarantine_both_rows(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"GEN_VAL_MO": "2000"}))
            result, records = self.check(root, args)
            t = result["totals"]
            self.assertEqual((t["accepted_rows"], t["conflicting_keys"], t["conflicting_rows_rejected"]), (0, 1, 2))
            self.assertEqual([r["source_row_number"] for r in records], [1, 2])
            self.assertTrue(all(r["reason"] == "conflicting_duplicate_key" for r in records))
            self.assertEqual(result["quality_status"], "fail")

    def test_earlier_identical_copies_are_quarantined_when_later_value_conflicts(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {}, {"GEN_VAL_MO": "2000"}))
            result, records = self.check(root, args)
            self.assertEqual(result["totals"]["conflicting_rows_rejected"], 3)
            self.assertEqual(result["totals"]["identical_duplicates_excluded"], 0)
            self.assertEqual([r["source_row_number"] for r in records], [1, 2, 3])

    def test_label_conflict_is_not_silently_accepted(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"CTY_NAME": "Different label"}))
            result, _ = self.check(root, args)
            self.assertEqual(result["totals"]["conflicting_rows_rejected"], 2)

    def test_prior_exclusions_and_rejections_keep_one_outcome_per_row(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"CTY_CODE": "-"},
                {"COMM_LVL": "HS4"}, {"GEN_VAL_MO": "bad"}))
            with offline_guard(), patch.object(values_audit, "prepare", return_value=self.value_args):
                verifier.prepare(root)
            result, records = self.check(root, args)
            self.assertEqual([result["totals"][key] for key in (
                "raw_rows", "accepted_rows", "previously_excluded_rows", "previously_rejected_rows")],
                [4, 1, 1, 2])
            self.assertEqual(records, [])

    def test_different_country_is_a_distinct_key_and_no_data_creates_none(self):
        for status, changes, accepted in ((200, ({}, {"CTY_CODE": fixture_module.load_frozen_scope().country_codes[1]}), 2),
                                          (200, (), 0), (204, (), 0)):
            with self.subTest(status=status, changes=changes), TemporaryDirectory() as directory:
                root, args = self.fixture(directory, changes, status=status)
                result, records = self.check(root, args)
                self.assertEqual(result["totals"]["accepted_rows"], accepted)
                self.assertEqual(result["totals"]["unobserved_keys"], 300 - accepted)
                self.assertEqual(records, [])

    def test_preflight_rejects_changed_6_3_evidence(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            saved = root / values_audit.RESULTS
            before = saved.read_bytes()
            with offline_guard(), patch.object(values_audit, "prepare", return_value=self.value_args):
                verifier.prepare(root)
            self.assertEqual(saved.read_bytes(), before)
            broken = json.loads(before)
            broken["totals"]["value_passing_rows"] = 999
            saved.write_bytes(extractor.json_bytes(broken))
            with offline_guard(), patch.object(values_audit, "prepare", return_value=self.value_args), self.assertRaises(ValueError):
                verifier.prepare(root)

    def test_changed_source_stops_before_reports(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            raw = root / args[1]["batches"][0]["files"]["raw_json"]
            raw.write_bytes(raw.read_bytes() + b" ")
            with offline_guard(), patch.object(verifier, "prepare", return_value=args), self.assertRaises(ValueError):
                verifier.run(root=root)
            self.assertFalse((root / verifier.RESULTS).exists())
            self.assertFalse((root / "reports/generated/phase6/duplicates").exists())

    def test_run_retains_evidence_and_rejects_conflicts(self):
        for changes, expected, passes in ((({},), 0, True), (({}, {}), 1, True),
                                          (({}, {"GEN_VAL_MO": "2000"}), 2, False)):
            with self.subTest(changes=changes), TemporaryDirectory() as directory:
                root, args = self.fixture(directory, changes)
                with offline_guard(), patch.object(verifier, "prepare", return_value=args), redirect_stdout(io.StringIO()):
                    if passes:
                        verifier.run(root=root)
                    else:
                        with self.assertRaisesRegex(ValueError, "Conflicting duplicate"):
                            verifier.run(root=root)
                result = json.loads((root / verifier.RESULTS).read_bytes())
                artifact = result["duplicate_artifact"]
                content = (root / artifact["path"]).read_bytes()
                self.assertEqual(inputs.sha(content), artifact["sha256"])
                self.assertEqual(len(content.splitlines()), expected)
                self.assertEqual(artifact["records"], expected)
                self.assertTrue((root / verifier.REPORT).exists())


if __name__ == "__main__":
    unittest.main()
