"""Exact numeric boundaries, SQL strings, dispositions and immutable audit fixtures."""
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
from pipeline import verify_quality_scope as scope_audit
from pipeline import verify_quality_values as verifier
from pipeline.plan_extraction import build_request_manifest
from pipeline.scope import load_frozen_scope
from pipeline.verify_extraction_resume import offline_guard


class QualityValueTests(unittest.TestCase):
    def row(self):
        scope = load_frozen_scope()
        return {"PORT": scope.ports[0], "PORT_NAME": "Port", "CTY_CODE": scope.country_codes[0],
            "CTY_NAME": "Country", "I_COMMODITY": scope.hs2_codes[0], "I_COMMODITY_LDESC": "Commodity",
            "GEN_VAL_MO": "1000", "VES_WGT_MO": "10", "AIR_WGT_MO": "0", "CNT_WGT_MO": "5",
            "LAST_UPDATE": "0", "YEAR": "2019", "MONTH": "01", "COMM_LVL": "HS2", "SUMMARY_LVL": "DET"}

    def fixture(self, directory, changes=({},), csv_changes=None, status=200):
        root = Path(directory).resolve()
        scope = load_frozen_scope()
        scope = replace(scope, months=("2019-01",), ports=scope.ports[:1])
        manifest = build_request_manifest(scope)
        planned = manifest["batches"][0]
        rows = [{**self.row(), **change} for change in changes]
        header = list(self.row())
        raw = extractor.json_bytes(None if status == 204 else [header, *[[r[k] for k in header] for r in rows]])
        metadata = extractor.json_bytes({"http_status": status, "payload_sha256": inputs.sha(raw)})
        # Independent known fixture output, rather than using the validator to generate expected values.
        csv_records = []
        for row in rows:
            if scope_audit.classify(row, scope, planned)[0] != "scope_pass":
                continue
            record = {"period": "2019-01", "port_code": row["PORT"], "country_code": row["CTY_CODE"],
                "hs2_code": row["I_COMMODITY"], "port_name": row["PORT_NAME"], "country_name": row["CTY_NAME"],
                "hs2_description": row["I_COMMODITY_LDESC"], "source_last_update": row["LAST_UPDATE"],
                "quality_flags": "", "scope_version": scope.scope_version, "scope_sha256": scope.sha256}
            flags = []
            for source, target in extractor.MEASURES.items():
                record[target] = row[source]
                if source != "GEN_VAL_MO" and row[source] in (None, ""):
                    flags.append("missing_" + source)
            record["quality_flags"] = ";".join(flags)
            csv_records.append(record)
        if csv_changes:
            csv_changes(csv_records)
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=extractor.OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(csv_records)
        contents = {"raw_json": raw, "metadata_json": metadata, "processed_csv": stream.getvalue().encode()}
        hashes, refs = {}, {}
        for kind, relative in planned["files"].items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents[kind])
            hashes[relative] = {"sha256": inputs.sha(contents[kind]), "bytes": len(contents[kind])}
            refs[kind] = {"path": relative, **hashes[relative]}
        baseline = {"batches": [{"batch_id": planned["batch_id"], "files": refs}]}
        fingerprint = inputs.sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())
        scope_preflight = {"expected_raw_rows": len(rows), "dataset_fingerprint_sha256": fingerprint,
                          "phase6_1_results_sha256": "fixture"}
        exceptions = []
        scoped = scope_audit.audit(root, scope, manifest, baseline, scope_preflight, exceptions.append)
        evidence = b"".join(extractor.json_bytes(r) for r in exceptions)
        artifact = root / "reports/generated/fixture.jsonl"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(evidence)
        scoped["exception_artifact"] = {"path": "reports/generated/fixture.jsonl", "sha256": inputs.sha(evidence), "bytes": len(evidence)}
        (root / scope_audit.RESULTS).write_bytes(extractor.json_bytes(scoped))
        prior = {"scope_batches": scoped["batches"], "scope_totals": scoped["totals"],
                 "dataset_fingerprint_sha256": fingerprint}
        return root, (scope, manifest, baseline, prior), (scope, manifest, baseline, scope_preflight)

    def test_exact_integers_and_decimal_boundaries(self):
        for value in ("0", "0005", "9007199254740993", "9" * 20, "0" * 5000 + "1"):
            with self.subTest(value=value[:30]):
                clean, reasons, _ = verifier.validate_values({**self.row(), "GEN_VAL_MO": value})
                self.assertEqual(reasons, [])
                self.assertEqual(clean["general_import_value_usd"], int(value.lstrip("0") or "0"))
                self.assertIs(type(clean["general_import_value_usd"]), int)
        for value in (str(10**20), "9" * 5000):
            self.assertIn("decimal_overflow_GEN_VAL_MO", verifier.validate_values({**self.row(), "GEN_VAL_MO": value})[1])

    def test_malformed_values_are_not_coerced(self):
        for field in extractor.MEASURES:
            for value in ("-1", "1.0", "1e3", "1,000", " 1", "1 ", " ", "N/A", "NaN", "１２", 1, 1.5, True, [], {}):
                with self.subTest(field=field, value=value):
                    self.assertIn("invalid_integer_" + field, verifier.validate_values({**self.row(), field: value})[1])

    def test_missing_required_and_optional_values_differ_from_zero(self):
        for missing in (None, ""):
            clean, reasons, warnings = verifier.validate_values({**self.row(), "GEN_VAL_MO": missing, "VES_WGT_MO": missing})
            self.assertEqual(reasons, ["missing_GEN_VAL_MO"])
            self.assertIsNone(clean["vessel_shipping_weight_kg"])
            self.assertEqual(clean["air_shipping_weight_kg"], 0)
            self.assertEqual(warnings, ["missing_VES_WGT_MO"])

    def test_character_and_utf8_byte_limits(self):
        for field in ("PORT_NAME", "CTY_NAME"):
            self.assertFalse(verifier.validate_values({**self.row(), field: "界" * 255})[1])
            self.assertIn("field_too_long_" + field, verifier.validate_values({**self.row(), field: "界" * 256})[1])
        for value, valid in (("x" * 65535, True), ("x" * 65536, False), ("界" * 21845, True), ("界" * 21846, False)):
            self.assertEqual(not verifier.validate_values({**self.row(), "I_COMMODITY_LDESC": value})[1], valid)
        for field in ("PORT_NAME", "CTY_NAME", "I_COMMODITY_LDESC"):
            for value in (None, "", "  ", 3, "\ud800"):
                self.assertTrue(verifier.validate_values({**self.row(), field: value})[1])

    def test_source_update_is_text_not_a_date(self):
        for value in (None, "", "0", "x" * 64):
            row = {**self.row(), "LAST_UPDATE": value}
            self.assertEqual(verifier.validate_values(row)[1], [])
            self.assertEqual(row["LAST_UPDATE"], value)
        for value in ("x" * 65, 0, "\ud800"):
            self.assertTrue(verifier.validate_values({**self.row(), "LAST_UPDATE": value})[1])

    def test_container_excess_is_warning_and_values_unchanged(self):
        clean, reasons, warnings = verifier.validate_values({**self.row(), "CNT_WGT_MO": "20"})
        self.assertEqual(reasons, [])
        self.assertEqual(warnings, ["container_weight_exceeds_vessel_weight"])
        self.assertEqual(clean["containerized_vessel_shipping_weight_kg"], 20)
        self.assertEqual(clean["vessel_shipping_weight_kg"], 10)

    def test_audit_preserves_files_and_profiles_missing_vs_zero(self):
        with TemporaryDirectory() as directory:
            root, args, _ = self.fixture(directory, ({}, {"VES_WGT_MO": None}))
            before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}
            records = []
            with offline_guard():
                result = verifier.audit(root, *args, records.append)
            self.assertEqual(result["quality_status"], "pass")
            self.assertEqual(result["totals"]["value_passing_rows"], 2)
            self.assertEqual(result["totals"]["passing_warning_rows"], 1)
            self.assertEqual(result["measure_profiles"]["VES_WGT_MO"]["missing"], 1)
            self.assertEqual(result["measure_profiles"]["AIR_WGT_MO"]["zero"], 2)
            self.assertEqual(records[0]["source_row_number"], 2)
            self.assertFalse(result["final_row_acceptance_complete"])
            for p, value in before.items():
                self.assertEqual(value, (p.read_bytes(), p.stat().st_mtime_ns))

    def test_prior_outcomes_and_multiple_failures_count_once(self):
        with TemporaryDirectory() as directory:
            changes = ({}, {"CTY_CODE": "-", "GEN_VAL_MO": "bad"}, {"COMM_LVL": "HS4"},
                       {"GEN_VAL_MO": "-1", "PORT_NAME": "", "VES_WGT_MO": None})
            root, args, _ = self.fixture(directory, changes)
            records = []
            with offline_guard():
                result = verifier.audit(root, *args, records.append)
            self.assertEqual([result["totals"][k] for k in ("raw_rows", "value_passing_rows", "prior_excluded_rows", "prior_rejected_rows", "newly_rejected_rows")], [4, 1, 1, 1, 1])
            self.assertTrue(result["checks"]["each_batch_reconciles"])
            self.assertEqual(len(records), 1)
            self.assertEqual(len(records[0]["reasons"]), 2)
            self.assertEqual(records[0]["warnings"], ["missing_VES_WGT_MO"])
            self.assertEqual(result["quality_status"], "fail")

    def test_csv_value_and_count_discrepancies_block_approval(self):
        for mutate in (lambda rows: rows[0].update(air_shipping_weight_kg=""), lambda rows: rows.clear(), lambda rows: rows.append(dict(rows[0]))):
            with TemporaryDirectory() as directory:
                root, args, _ = self.fixture(directory, csv_changes=mutate)
                with offline_guard():
                    result = verifier.audit(root, *args, lambda r: None)
                self.assertFalse(result["csv_matches"])
                self.assertEqual(result["quality_status"], "fail")
                self.assertEqual(result["totals"]["newly_rejected_rows"], 0)

    def test_no_data_responses_do_not_create_observations(self):
        for status in (200, 204):
            with TemporaryDirectory() as directory:
                root, args, _ = self.fixture(directory, (), status=status)
                with offline_guard():
                    result = verifier.audit(root, *args, lambda r: None)
                self.assertEqual(result["quality_status"], "pass")
                self.assertEqual(result["totals"]["value_passing_rows"], 0)
                self.assertIsNone(result["measure_profiles"]["GEN_VAL_MO"]["min"])

    def test_preflight_rechecks_scope_and_preserves_prior_evidence(self):
        with TemporaryDirectory() as directory:
            root, _, prepared = self.fixture(directory)
            path = root / scope_audit.RESULTS
            before = path.read_bytes()
            with offline_guard(), patch.object(scope_audit, "prepare", return_value=prepared):
                verifier.prepare(root)
            self.assertEqual(path.read_bytes(), before)
            saved = json.loads(before)
            saved["totals"]["scope_passing_rows"] = 999
            path.write_bytes(extractor.json_bytes(saved))
            with offline_guard(), patch.object(scope_audit, "prepare", return_value=prepared), self.assertRaises(ValueError):
                verifier.prepare(root)

    def test_changed_inputs_stop_before_publishing(self):
        with TemporaryDirectory() as directory:
            root, args, _ = self.fixture(directory)
            raw = root / args[1]["batches"][0]["files"]["raw_json"]
            raw.write_bytes(raw.read_bytes() + b" ")
            with offline_guard(), patch.object(verifier, "prepare", return_value=args), self.assertRaises(ValueError):
                verifier.run(root=root)
            self.assertFalse((root / verifier.RESULTS).exists())
            self.assertFalse((root / "reports/generated/phase6/values").exists())

    def test_run_retains_warning_or_rejection_evidence(self):
        for changes, passes in ((({},), True), (({"VES_WGT_MO": None},), True), (({"GEN_VAL_MO": ""},), False)):
            with TemporaryDirectory() as directory:
                root, args, _ = self.fixture(directory, changes)
                with offline_guard(), patch.object(verifier, "prepare", return_value=args), redirect_stdout(io.StringIO()):
                    if passes:
                        verifier.run(root=root)
                    else:
                        with self.assertRaisesRegex(ValueError, "quality failures"):
                            verifier.run(root=root)
                result = json.loads((root / verifier.RESULTS).read_bytes())
                a = result["evidence_artifact"]
                content = (root / a["path"]).read_bytes()
                self.assertEqual(inputs.sha(content), a["sha256"])
                self.assertEqual(len(content.splitlines()), a["records"])
                self.assertEqual(a["records"], 0 if changes == ({},) else 1)
                self.assertTrue((root / verifier.REPORT).exists())


if __name__ == "__main__":
    unittest.main()
