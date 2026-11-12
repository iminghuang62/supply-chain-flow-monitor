"""Phase 6.5 source bindings, rule statuses and artifact provenance."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_quality_duplicates as duplicate_fixtures
from pipeline import extract_mvp as extractor
from pipeline import prepare_quality_handoff as handoff
from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_scope as scope_audit
from pipeline import verify_quality_values as values_audit
from pipeline import verify_quality_duplicates as duplicates
from pipeline.verify_extraction_resume import offline_guard


class QualityHandoffTests(unittest.TestCase):
    def fixture(self, directory, changes=({},), status=200):
        root, args = duplicate_fixtures.QualityDuplicateTests().fixture(directory, changes, status=status)
        records = []
        duplicate_result = duplicates.audit(root, *args, records.append)
        content = b"".join(json.dumps(record, ensure_ascii=True).encode() + b"\n" for record in records)
        artifact = root / "reports/generated/fixture_duplicates.jsonl"
        artifact.write_bytes(content)
        duplicate_result["duplicate_artifact"] = {"path": "reports/generated/fixture_duplicates.jsonl",
            "sha256": inputs.sha(content), "bytes": len(content), "records": len(records)}
        (root / duplicates.RESULTS).write_bytes(extractor.json_bytes(duplicate_result))
        source = json.loads((root / scope_audit.RESULTS).read_bytes())
        source["exception_artifact"]["records"] = source["totals"]["exception_records"]
        source_artifact = root / source["exception_artifact"]["path"]
        if source["exception_artifact"]["records"]:
            # The older test fixture used pretty JSON; normalize it to JSONL.
            source_rows = []
            raw = json.loads((root / args[1]["batches"][0]["files"]["raw_json"]).read_bytes())
            planned = args[1]["batches"][0]
            for i, values in enumerate(raw[1:], 1):
                row = dict(zip(raw[0], values))
                outcome, reasons = scope_audit.classify(row, args[0], planned)
                if outcome != "scope_pass":
                    source_rows.append({"batch_id": planned["batch_id"],
                        "source_path": planned["files"]["raw_json"],
                        "source_sha256": inputs.sha((root / planned["files"]["raw_json"]).read_bytes()),
                        "source_row_number": i, "outcome": outcome, "reasons": reasons, "raw_record": row})
            content = b"".join(json.dumps(r, ensure_ascii=True).encode() + b"\n" for r in source_rows)
            source_artifact.write_bytes(content)
            source["exception_artifact"].update(sha256=inputs.sha(content), bytes=len(content))
        (root / scope_audit.RESULTS).write_bytes(extractor.json_bytes(source))
        (root / inputs.RESULTS).write_bytes(extractor.json_bytes({"phase": "6.1", "status": "complete",
            "batches": [{"batch_id": args[1]["batches"][0]["batch_id"], "issues": [],
                         "raw_rows": duplicate_result["totals"]["raw_rows"]}]}))
        paths = {"6.1": inputs.RESULTS, "6.2": scope_audit.RESULTS,
                 "6.3": values_audit.RESULTS, "6.4": duplicates.RESULTS}
        evidence = {}
        for phase, path in paths.items():
            content = (root / path).read_bytes()
            report = json.loads(content)
            item = {"result_path": str(path), "result_sha256": inputs.sha(content), "result": report}
            field = {"6.2": "exception_artifact", "6.3": "evidence_artifact", "6.4": "duplicate_artifact"}.get(phase)
            if field:
                item["artifact"] = report[field]
            evidence[phase] = item
        return root, (args[0], args[1], args[2], evidence)

    def build(self, root, args):
        emitted = []
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
        with offline_guard():
            manifest, result = handoff.build(root, *args, emitted.append)
        for p, value in before.items():
            self.assertEqual(value, (p.read_bytes(), p.stat().st_mtime_ns))
        self.assertEqual(result["totals"]["quality_rule_records"], len(emitted))
        self.assertEqual(len(emitted), 11 * len(manifest["batches"]))
        return manifest, result, emitted

    def test_manifest_uses_verified_files_and_keeps_final_approval_pending(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            manifest, result, rules = self.build(root, args)
            self.assertFalse(manifest["ready_for_mysql"])
            self.assertEqual(manifest["candidate_rows"], 1)
            item = manifest["batches"][0]
            self.assertEqual(len(item["files"]), 3)
            for ref in item["files"].values():
                self.assertEqual(inputs.sha((root / ref["path"]).read_bytes()), ref["sha256"])
            self.assertTrue(all(r["status"] == "pass" and r["affected_rows"] == 0 for r in rules))
            self.assertEqual(result["totals"]["raw_rows"], 1)
            self.assertEqual(result["totals"]["candidate_rows"], 1)

    def test_missing_weight_rules_do_not_double_count_row_outcomes(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({"VES_WGT_MO": None, "AIR_WGT_MO": ""},))
            manifest, result, rules = self.build(root, args)
            by_name = {r["rule_name"]: r for r in rules}
            self.assertEqual(result["totals"]["warning_rows"], 1)
            self.assertEqual(manifest["candidate_rows"], 1)
            self.assertEqual(by_name["missing_VES_WGT_MO"]["status"], "warning")
            self.assertEqual(by_name["missing_AIR_WGT_MO"]["affected_rows"], 1)
            self.assertEqual(by_name["missing_CNT_WGT_MO"]["affected_rows"], 0)
            self.assertEqual(result["row_artifact_outcomes"]["6.3"], {"value_pass": 1})

    def test_scope_exclusion_and_invalid_value_reconcile(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {"CTY_CODE": "-"}, {"GEN_VAL_MO": "bad"}))
            manifest, result, rules = self.build(root, args)
            self.assertEqual((result["totals"]["raw_rows"], result["totals"]["candidate_rows"],
                result["totals"]["excluded_rows"], result["totals"]["rejected_rows"]), (3, 1, 1, 1))
            self.assertEqual(result["row_artifact_outcomes"]["6.2"], {"excluded": 1})
            self.assertEqual(result["row_artifact_outcomes"]["6.3"], {"rejected": 1})
            by_name = {r["rule_name"]: r for r in rules}
            self.assertEqual(by_name["aggregate_exclusion"]["affected_rows"], 1)
            self.assertEqual(by_name["numeric_and_sql_compatibility"]["status"], "fail")
            self.assertEqual(manifest["batches"][0]["candidate_rows"], 1)

    def test_duplicate_exclusions_and_conflicts_are_distinct(self):
        for changes, expected in ((({}, {}), (1, 1, 0)),
                                  (({}, {"GEN_VAL_MO": "2000"}), (0, 0, 2))):
            with self.subTest(changes=changes), TemporaryDirectory() as directory:
                root, args = self.fixture(directory, changes)
                manifest, result, rules = self.build(root, args)
                self.assertEqual((manifest["candidate_rows"], result["totals"]["excluded_rows"],
                                  result["totals"]["rejected_rows"]), expected)
                self.assertEqual(result["row_artifact_outcomes"]["6.4"].get("excluded", 0), expected[1])
                self.assertEqual(result["row_artifact_outcomes"]["6.4"].get("rejected", 0), expected[2])
                by_name = {r["rule_name"]: r for r in rules}
                self.assertEqual(by_name["conflicting_duplicate_key"]["status"], "fail" if expected[2] else "pass")

    def test_forged_row_reference_is_rejected(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, ({}, {}))
            artifact = root / args[3]["6.4"]["artifact"]["path"]
            row = json.loads(artifact.read_text().strip())
            row["source_row_number"] = 999
            artifact.write_text(json.dumps(row) + "\n")
            with offline_guard(), self.assertRaises(ValueError):
                handoff.build(root, *args, lambda _: None)

    def test_missing_input_stops_without_new_outputs(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            path = root / args[1]["batches"][0]["files"]["processed_csv"]
            path.unlink()
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), self.assertRaises((ValueError, OSError)):
                handoff.run(root=root)
            self.assertFalse((root / handoff.MANIFEST).exists())
            self.assertFalse((root / handoff.RESULTS).exists())

    def test_input_changed_after_initial_read_is_caught_by_final_hash_pass(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            relative = args[1]["batches"][0]["files"]["processed_csv"]
            original = inputs.read_local
            changed = False

            def read_then_change(root_arg, relative_arg):
                nonlocal changed
                content = original(root_arg, relative_arg)
                if relative_arg == relative and not changed:
                    changed = True
                    (root / relative).write_bytes(content + b" ")
                return content

            with offline_guard(), patch.object(handoff.inputs, "read_local", side_effect=read_then_change):
                with self.assertRaisesRegex(ValueError, "changed before handoff"):
                    handoff.build(root, *args, lambda _: None)
            self.assertTrue(changed)

    def test_run_writes_bound_manifest_rule_artifact_and_report(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory)
            with offline_guard(), patch.object(handoff, "prepare", return_value=args), redirect_stdout(io.StringIO()):
                handoff.run(root=root)
            result = json.loads((root / handoff.RESULTS).read_bytes())
            manifest_bytes = (root / handoff.MANIFEST).read_bytes()
            rules = result["quality_rule_artifact"]
            content = (root / rules["path"]).read_bytes()
            self.assertEqual(inputs.sha(content), rules["sha256"])
            self.assertEqual(len(content.splitlines()), rules["records"])
            self.assertEqual(inputs.sha(manifest_bytes), result["candidate_manifest"]["sha256"])
            self.assertTrue((root / handoff.REPORT).exists())
            self.assertFalse(result["ready_for_mysql"])

    def test_no_data_response_does_not_invent_candidate(self):
        with TemporaryDirectory() as directory:
            root, args = self.fixture(directory, (), status=204)
            manifest, result, _ = self.build(root, args)
            self.assertEqual(manifest["candidate_rows"], 0)
            self.assertEqual(result["totals"]["raw_rows"], 0)


if __name__ == "__main__":
    unittest.main()
