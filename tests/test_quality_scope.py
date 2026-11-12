"""Scope outcomes, exclusion precedence and immutable source fixtures."""

from contextlib import redirect_stdout
from dataclasses import replace
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline import extract_mvp as extractor
from pipeline import verify_quality_inputs as inputs
from pipeline import verify_quality_scope as verifier
from pipeline.plan_extraction import build_request_manifest
from pipeline.scope import load_frozen_scope
from pipeline.verify_extraction_resume import offline_guard


class QualityScopeTests(unittest.TestCase):
    def scope_and_plan(self):
        scope = load_frozen_scope()
        scope = replace(scope, months=("2019-01",), ports=scope.ports[:1])
        return scope, build_request_manifest(scope)

    def row(self, scope):
        return {"PORT": scope.ports[0], "PORT_NAME": "Fixture port", "CTY_CODE": scope.country_codes[0],
                "CTY_NAME": "Fixture country", "I_COMMODITY": scope.hs2_codes[0],
                "I_COMMODITY_LDESC": "Fixture commodity", "GEN_VAL_MO": "1000", "VES_WGT_MO": "10",
                "AIR_WGT_MO": "0", "CNT_WGT_MO": "5", "LAST_UPDATE": "0", "YEAR": "2019",
                "MONTH": "01", "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"}

    def fixture(self, directory, changes=({},), status=200):
        root = Path(directory).resolve()
        scope, manifest = self.scope_and_plan()
        planned = manifest["batches"][0]
        rows = [{**self.row(scope), **change} for change in changes]
        header = list(rows[0]) if rows else list(self.row(scope))
        raw = extractor.json_bytes(None if status == 204 else [header, *[[row[k] for k in header] for row in rows]])
        params = {**manifest["shared_request_parameters"], **planned["request_parameters"]}
        metadata = {"scope_version": scope.scope_version, "scope_sha256": scope.sha256,
            "endpoint": manifest["endpoint"], "request": params, "http_status": status,
            "retrieved_at_utc": "2026-11-10T00:00:00+00:00", "payload_sha256": inputs.sha(raw),
            "row_count": len(rows), "data_status": "observed_rows" if rows else "no_data"}
        # CSV values are deliberately opaque to 6.1/6.2; only structure is required.
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(extractor.OUTPUT_FIELDS)
        writer.writerows([[""] * len(extractor.OUTPUT_FIELDS) for _ in rows])
        content = {"raw_json": raw, "metadata_json": extractor.json_bytes(metadata),
                   "processed_csv": stream.getvalue().encode()}
        hashes, files = {}, {}
        for kind, relative in planned["files"].items():
            p = root / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content[kind])
            hashes[relative] = {"sha256": inputs.sha(content[kind]), "bytes": len(content[kind])}
            files[kind] = {"path": relative, **hashes[relative]}
        fingerprint = inputs.sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())
        baseline = {"batches": [{"batch_id": planned["batch_id"], "files": files, "rows": len(rows),
            "data_status": metadata["data_status"], "retrieved_at_utc": metadata["retrieved_at_utc"],
            "source_extraction_run_id": None}]}
        execution = {"status": "complete", "full_mvp_complete": True, "batches": [{
            "batch_id": planned["batch_id"], "files": planned["files"], "status": "complete",
            "request_parameters": params, "raw_rows": len(rows), "processed_rows": len(rows)}]}
        prepared = (scope, manifest, baseline, execution, {}, fingerprint)
        fresh = inputs.audit(root, *prepared)
        self.assertEqual(fresh["status"], "complete")
        evidence = extractor.json_bytes(fresh)
        path = root / inputs.RESULTS
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(evidence)
        preflight = {"expected_raw_rows": len(rows), "dataset_fingerprint_sha256": fingerprint}
        return root, (scope, manifest, baseline, preflight), prepared

    def test_valid_row_passes_without_numeric_or_duplicate_approval(self):
        scope, manifest = self.scope_and_plan()
        row = self.row(scope)
        row["GEN_VAL_MO"] = "invalid numeric value for 6.3"
        self.assertEqual(verifier.classify(row, scope, manifest["batches"][0]), ("scope_pass", []))
        self.assertEqual(row["GEN_VAL_MO"], "invalid numeric value for 6.3")

    def test_total_is_excluded_only_in_correct_partition_and_levels(self):
        scope, manifest = self.scope_and_plan()
        planned = manifest["batches"][0]
        row = {**self.row(scope), "CTY_CODE": "-"}
        self.assertEqual(verifier.classify(row, scope, planned), ("excluded", ["confirmed_all_country_total"]))
        for changes in ({"MONTH": "02"}, {"PORT": "9999"}, {"SUMMARY_LVL": "CGP"}, {"COMM_LVL": "HS4"}):
            with self.subTest(changes=changes):
                outcome, reasons = verifier.classify({**row, **changes}, scope, planned)
                self.assertEqual(outcome, "rejected")
                self.assertNotIn("confirmed_all_country_total", reasons)

    def test_scope_and_reporting_failures_have_specific_reasons(self):
        scope, manifest = self.scope_and_plan()
        cases = (({"YEAR": "2026"}, "outside_frozen_months"), ({"MONTH": "02"}, "wrong_batch_month"),
                 ({"time": "2019-02"}, "conflicting_time"), ({"PORT": "9999"}, "wrong_batch_port"),
                 ({"I_COMMODITY": "01"}, "outside_frozen_hs2"), ({"CTY_CODE": "9999"}, "outside_frozen_countries"),
                 ({"COMM_LVL": "HS4"}, "wrong_commodity_level"), ({"SUMMARY_LVL": "CGP"}, "wrong_summary_level"))
        for changes, expected in cases:
            with self.subTest(changes=changes):
                outcome, reasons = verifier.classify({**self.row(scope), **changes}, scope, manifest["batches"][0])
                self.assertEqual(outcome, "rejected")
                self.assertIn(expected, reasons)

    def test_another_selected_port_still_must_match_batch(self):
        full = load_frozen_scope()
        scope, manifest = self.scope_and_plan()
        scope = replace(scope, ports=full.ports[:2])
        outcome, reasons = verifier.classify({**self.row(scope), "PORT": full.ports[1]}, scope, manifest["batches"][0])
        self.assertEqual(outcome, "rejected")
        self.assertEqual(reasons, ["wrong_batch_port"])

    def test_bad_formats_are_not_trimmed_padded_or_coerced(self):
        scope, manifest = self.scope_and_plan()
        cases = (("YEAR", 2019), ("MONTH", "1"), ("MONTH", "13"), ("PORT", "2704 "),
                 ("PORT", "２７０４"), ("I_COMMODITY", "084"), ("CTY_CODE", None), ("CTY_CODE", ["5700"]))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                row = {**self.row(scope), key: value}
                outcome, _ = verifier.classify(row, scope, manifest["batches"][0])
                self.assertEqual(outcome, "rejected")
                self.assertEqual(row[key], value)

    def test_leading_zero_codes_are_retained_and_unknown_groups_not_guessed(self):
        scope, _ = self.scope_and_plan()
        scope = replace(scope, ports=("0100",), country_codes=("0010",), hs2_codes=("01",))
        planned = build_request_manifest(scope)["batches"][0]
        row = self.row(scope)
        self.assertEqual(verifier.classify(row, scope, planned), ("scope_pass", []))
        self.assertEqual((row["PORT"], row["CTY_CODE"], row["I_COMMODITY"]), ("0100", "0010", "01"))
        outcome, reasons = verifier.classify({**row, "CTY_CODE": "9999", "CTY_NAME": "Country group"}, scope, planned)
        self.assertEqual((outcome, reasons), ("rejected", ["outside_frozen_countries"]))

    def test_mixed_rows_reconcile_once_and_retain_raw_exceptions(self):
        changes = ({}, {"CTY_CODE": "-"}, {"CTY_CODE": "9999", "COMM_LVL": "HS4"})
        with TemporaryDirectory() as directory:
            root, args, _ = self.fixture(directory, changes)
            before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
            exceptions = []
            with offline_guard():
                result = verifier.audit(root, *args, exceptions.append)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["quality_status"], "fail")
            self.assertEqual([result["totals"][k] for k in ("raw_rows", "scope_passing_rows", "excluded_rows", "rejected_rows")], [3, 1, 1, 1])
            self.assertEqual(len(exceptions), 2)
            self.assertEqual([r["source_row_number"] for r in exceptions], [2, 3])
            self.assertEqual(exceptions[1]["raw_record"]["CTY_CODE"], "9999")
            self.assertEqual(len(exceptions[1]["reasons"]), 2)
            self.assertFalse(result["final_row_acceptance_complete"])
            for p, value in before.items():
                self.assertEqual(value, (p.read_bytes(), p.stat().st_mtime_ns))

    def test_empty_table_has_no_fabricated_scope_rows(self):
        for status in (200, 204):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                root, args, _ = self.fixture(directory, (), status=status)
                exceptions = []
                with offline_guard():
                    result = verifier.audit(root, *args, exceptions.append)
                self.assertEqual(result["totals"]["raw_rows"], 0)
                self.assertEqual(exceptions, [])
                self.assertEqual(result["quality_status"], "pass")

    def test_prepare_rechecks_6_1_without_replacing_its_reports(self):
        with TemporaryDirectory() as directory:
            root, _, prepared = self.fixture(directory)
            path = root / inputs.RESULTS
            before = path.read_bytes()
            with offline_guard(), patch.object(inputs, "prepare", return_value=prepared):
                verifier.prepare(root)
            self.assertEqual(path.read_bytes(), before)
            saved = json.loads(before)
            saved["status"] = "failed"
            path.write_bytes(extractor.json_bytes(saved))
            with offline_guard(), patch.object(inputs, "prepare", return_value=prepared), self.assertRaisesRegex(ValueError, "6.1 evidence"):
                verifier.prepare(root)

    def test_changed_input_stops_without_new_scope_evidence(self):
        with TemporaryDirectory() as directory:
            root, args, prepared = self.fixture(directory)
            raw = root / args[1]["batches"][0]["files"]["raw_json"]
            raw.write_bytes(raw.read_bytes() + b" ")
            with offline_guard(), patch.object(inputs, "prepare", return_value=prepared), self.assertRaises(ValueError):
                verifier.run(root=root)
            self.assertFalse((root / verifier.RESULTS).exists())
            self.assertFalse((root / "reports/generated/phase6/scope").exists())

    def test_run_publishes_empty_artifact_or_retains_rejections_before_error(self):
        for changes in (({},), ({"CTY_CODE": "9999"},)):
            with self.subTest(changes=changes), TemporaryDirectory() as directory:
                root, args, _ = self.fixture(directory, changes)
                with offline_guard(), patch.object(verifier, "prepare", return_value=args), redirect_stdout(io.StringIO()):
                    if changes == ({},):
                        verifier.run(root=root)
                    else:
                        with self.assertRaisesRegex(ValueError, "Scope rejections"):
                            verifier.run(root=root)
                result = json.loads((root / verifier.RESULTS).read_bytes())
                artifact = result["exception_artifact"]
                content = (root / artifact["path"]).read_bytes()
                self.assertEqual(inputs.sha(content), artifact["sha256"])
                self.assertEqual(len(content.splitlines()), artifact["records"])
                self.assertEqual(artifact["records"], 0 if changes == ({},) else 1)
                self.assertTrue((root / verifier.REPORT).exists())


if __name__ == "__main__":
    unittest.main()
