"""Offline checks for bounded requests, reject-before-save, and safe resume."""

import copy
import csv
import hashlib
import io
import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from pipeline import extract_mvp as extractor
from pipeline.scope import ROOT, load_frozen_scope


class ExtractMVPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scope = load_frozen_scope()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.batch = extractor.plan_batches(self.scope, limit=1)[0]
        self.header = [*extractor.FIELDS, "YEAR", "MONTH", "COMM_LVL", "SUMMARY_LVL"]
        self.row = {
            "PORT": self.batch.port_code, "PORT_NAME": "Test port",
            "CTY_CODE": self.scope.country_codes[0], "CTY_NAME": "Test country",
            "I_COMMODITY": self.batch.hs2_codes[0], "I_COMMODITY_LDESC": "Test commodity",
            "GEN_VAL_MO": "12345678901234567890", "VES_WGT_MO": "20",
            "AIR_WGT_MO": "0", "CNT_WGT_MO": "15", "LAST_UPDATE": "2026-10-01",
            "YEAR": "2019", "MONTH": "01", "COMM_LVL": "HS2", "SUMMARY_LVL": "DET",
        }

    def payload(self, **changes):
        row = {**self.row, **changes}
        return [self.header, [row[name] for name in self.header]]

    def response(self, payload=None, status=200):
        response = Mock(status_code=status)
        response.text = json.dumps(payload)
        response.json.return_value = payload
        return response

    def quiet_run(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            return extractor.run(root=self.root, scope=self.scope, **kwargs)

    def test_complete_plan_has_only_explicit_frozen_filters(self):
        batches = extractor.plan_batches(self.scope)
        self.assertEqual(len(batches), 1260)
        self.assertEqual({b.period for b in batches}, set(self.scope.months))
        self.assertEqual({b.port_code for b in batches}, set(self.scope.ports))
        for batch in batches:
            params = extractor.request_params(self.scope, batch)
            self.assertEqual(params["I_COMMODITY"], list(self.scope.hs2_codes))
            self.assertEqual(params["CTY_CODE"], list(self.scope.country_codes))
            self.assertEqual(params["COMM_LVL"], "HS2")
            self.assertEqual(params["SUMMARY_LVL"], "DET")
            self.assertNotIn("key", params)
            self.assertNotIn("*", json.dumps(params))
        plan = extractor.make_plan(self.scope, batches)
        self.assertEqual(plan["planned_possible_flow_keys"], 378000)
        self.assertEqual(plan["maximum_rows_per_response"], 300)

    def test_preview_does_not_load_secrets_or_create_network_session(self):
        with patch("dotenv.load_dotenv", side_effect=AssertionError("secret read")), patch(
            "requests.Session", side_effect=AssertionError("network session")
        ):
            plan = self.quiet_run()
        self.assertEqual(plan["planned_batches"], 1260)
        self.assertTrue((self.root / "reports/mvp_extraction_plan.json").is_file())
        self.assertFalse((self.root / "data").exists())

    def test_bad_selectors_and_direct_batches_fail_before_access(self):
        for options in ({"month": "2026-01"}, {"port": "9999"}, {"hs2": "00"},
                        {"limit": 0}, {"limit": -1}, {"limit": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.quiet_run(execute=True, **options)
        self.assertFalse(list(self.root.iterdir()))
        for batch in (extractor.Batch("2018-12", "2704", ("84",)),
                      extractor.Batch("2019-01", "9999", ("84",)),
                      extractor.Batch("2019-01", "2704", ("00",))):
            with self.assertRaises(ValueError):
                extractor.request_params(self.scope, batch)

    def test_subset_only_narrows_the_frozen_plan(self):
        batches = extractor.plan_batches(self.scope, month="2025-01", port="2704", hs2="84", limit=1)
        self.assertEqual(batches, [extractor.Batch("2025-01", "2704", ("84",))])
        params = extractor.request_params(self.scope, batches[0])
        self.assertEqual(params["I_COMMODITY"], ["84"])
        self.assertEqual(len(params["CTY_CODE"]), 15)

    def test_numeric_precision_null_weights_and_quality_flag(self):
        records = extractor.parse_payload(self.payload(AIR_WGT_MO=None, CNT_WGT_MO="25"), self.scope, self.batch)
        row = records[0]
        self.assertEqual(row["general_import_value_usd"], 12345678901234567890)
        self.assertIsNone(row["air_shipping_weight_kg"])
        self.assertEqual(row["containerized_vessel_shipping_weight_kg"], 25)
        self.assertIn("missing_AIR_WGT_MO", row["quality_flags"])
        self.assertIn("container_weight_exceeds_vessel_weight", row["quality_flags"])
        row = extractor.parse_payload(self.payload(), self.scope, self.batch)[0]
        self.assertEqual(row["air_shipping_weight_kg"], 0)
        self.assertEqual(row["scope_sha256"], self.scope.sha256)

    def test_wrong_keys_levels_and_invalid_measures_are_not_saved(self):
        changes = ({"CTY_CODE": "0000"}, {"CTY_CODE": "9999"}, {"PORT": "9999"},
                   {"YEAR": "2020"}, {"MONTH": "02"}, {"I_COMMODITY": "00"},
                   {"COMM_LVL": "HS6"}, {"SUMMARY_LVL": "TOTAL"},
                   {"GEN_VAL_MO": ""}, {"GEN_VAL_MO": "-1"}, {"VES_WGT_MO": "1.5"})
        session = Mock()
        for change in changes:
            session.get.return_value = self.response(self.payload(**change))
            with self.subTest(change=change), self.assertRaises(ValueError):
                extractor.process_batch(self.root, self.scope, self.batch, session, "fake-secret")
            self.assertFalse((self.root / "data").exists())
        narrow = extractor.Batch(self.batch.period, self.batch.port_code, ("85",))
        with self.assertRaises(ValueError):
            extractor.parse_payload(self.payload(), self.scope, narrow)

    def test_repeated_headers_must_agree_and_flow_keys_must_be_unique(self):
        payload = self.payload()
        payload[0] = [*payload[0], "PORT"]
        payload[1] = [*payload[1], self.batch.port_code]
        self.assertEqual(len(extractor.parse_payload(payload, self.scope, self.batch)), 1)
        payload[1][-1] = "9999"
        with self.assertRaises(ValueError):
            extractor.parse_payload(payload, self.scope, self.batch)
        payload = self.payload()
        payload.append(copy.copy(payload[1]))
        with self.assertRaises(ValueError):
            extractor.parse_payload(payload, self.scope, self.batch)

    def test_header_contract_row_shape_and_ceiling(self):
        payloads = ([], {}, [["PORT"], ["2704"]], [self.header, ["2704"]],
                    [self.header, *([self.payload()[1]] * 301)])
        for payload in payloads:
            with self.subTest(payload_type=type(payload).__name__), self.assertRaises(ValueError):
                extractor.parse_payload(payload, self.scope, self.batch)

    def test_partial_run_saves_validated_batch_without_secret_and_resumes(self):
        session = Mock()
        session.get.return_value = self.response(self.payload())
        report = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        self.assertEqual(report["status"], "complete")
        self.assertFalse(report["full_mvp_complete"])
        self.assertEqual(report["batches"][0]["rows"], 1)
        params = session.get.call_args.kwargs["params"]
        self.assertEqual(params["key"], "fake-secret")
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
        raw, meta, processed = extractor.cache_paths(self.root, self.scope, self.batch)
        self.assertEqual(json.loads(raw.read_text()), self.payload())
        with processed.open(newline="") as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), 1)
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn("fake-secret", file.read_text())
        session.reset_mock()
        with patch("dotenv.load_dotenv", side_effect=AssertionError("secret read")):
            report = self.quiet_run(execute=True, limit=1, session=session)
        session.get.assert_not_called()
        self.assertTrue(report["batches"][0]["cached"])

    def test_cache_checksum_request_scope_and_rows_are_revalidated(self):
        session = Mock()
        session.get.return_value = self.response(self.payload())
        extractor.process_batch(self.root, self.scope, self.batch, session, "fake-secret")
        raw, meta, processed = extractor.cache_paths(self.root, self.scope, self.batch)
        original = meta.read_bytes()
        for change in ({"scope_sha256": "0" * 64}, {"request": {}}, {"payload_sha256": "0" * 64}):
            metadata = {**json.loads(original), **change}
            meta.write_bytes(extractor.json_bytes(metadata))
            with self.assertRaises(ValueError):
                extractor.process_batch(self.root, self.scope, self.batch, session, None)
        meta.write_bytes(original)
        raw.write_bytes(extractor.json_bytes(self.payload(CTY_CODE="0000")))
        metadata = json.loads(original)
        metadata["payload_sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
        meta.write_bytes(extractor.json_bytes(metadata))
        with self.assertRaises(ValueError):
            extractor.process_batch(self.root, self.scope, self.batch, session, None)
        meta.unlink()
        with self.assertRaises(ValueError):
            extractor.process_batch(self.root, self.scope, self.batch, session, None)

    def test_no_data_is_explicit_without_fabricated_zero_rows(self):
        session = Mock()
        session.get.return_value = self.response(status=204)
        report = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        self.assertEqual(report["batches"][0]["data_status"], "no_data")
        self.assertEqual(report["batches"][0]["rows"], 0)
        raw, meta, processed = extractor.cache_paths(self.root, self.scope, self.batch)
        self.assertIsNone(json.loads(raw.read_text()))
        with processed.open(newline="") as handle:
            self.assertEqual(list(csv.DictReader(handle)), [])

    def test_failure_report_does_not_claim_completion_or_save_invalid_batch(self):
        session = Mock()
        session.get.return_value = self.response(self.payload(CTY_CODE="0000"))
        with self.assertRaises(ValueError):
            self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        report_path = next((self.root / "reports/generated/mvp_extraction").glob("run_*.json"))
        report = json.loads(report_path.read_text())
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["full_mvp_complete"])
        self.assertEqual(report["batches"], [])
        self.assertFalse((self.root / "data").exists())

    def test_network_errors_retry_safely_and_key_echo_is_rejected(self):
        session = Mock()
        session.get.side_effect = requests.ConnectionError("https://private/?key=fake-secret")
        with patch("pipeline.extract_mvp.time.sleep"), self.assertRaises(ValueError) as error:
            extractor.fetch_payload(session, {}, "fake-secret")
        self.assertEqual(session.get.call_count, 3)
        self.assertNotIn("fake-secret", str(error.exception))
        session.get.side_effect = None
        session.get.return_value = self.response([["fake-secret"]])
        with self.assertRaises(ValueError):
            extractor.fetch_payload(session, {}, "fake-secret")
        session.get.side_effect = [self.response(status=503), self.response(self.payload())]
        with patch("pipeline.extract_mvp.time.sleep"):
            payload, status = extractor.fetch_payload(session, {}, "fake-secret")
        self.assertEqual(status, 200)
        self.assertEqual(payload, self.payload())

    def test_legacy_entrypoint_uses_the_bounded_production_runner(self):
        with patch("pipeline.extract_mvp.main") as main:
            runpy.run_path(str(ROOT / "census_sample_test.py"), run_name="__main__")
        main.assert_called_once_with(["--execute", "--month", "2025-01", "--port", "2704",
                                      "--hs2", "84", "--limit", "1"])


if __name__ == "__main__":
    unittest.main()
