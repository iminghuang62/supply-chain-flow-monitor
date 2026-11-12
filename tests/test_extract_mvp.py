"""Offline checks for bounded requests, reject-before-save, and safe resume."""

import copy
import csv
import hashlib
import io
import json
import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import Mock, call, patch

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

    def response(self, payload=None, status=200, headers=None):
        response = Mock(status_code=status, headers=headers or {})
        response.text = json.dumps(payload)
        response.content = b"" if status == 204 else response.text.encode("utf-8")
        response.json.return_value = payload
        return response

    def quiet_run(self, **kwargs):
        with redirect_stdout(io.StringIO()):
            return extractor.run(root=self.root, scope=self.scope, **kwargs)

    def saved_run(self, run_id=None):
        pattern = f"run_*_{run_id}.json" if run_id else "run_*.json"
        paths = list((self.root / "reports/generated/mvp_extraction").glob(pattern))
        self.assertEqual(len(paths), 1)
        return json.loads(paths[0].read_bytes())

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

    def test_missing_key_stops_fresh_download_before_session_creation(self):
        for value in ("", "   "):
            with self.subTest(value=value), patch.dict(os.environ, {"CENSUS_API_KEY": value}, clear=True), \
                    patch("dotenv.load_dotenv") as load, \
                    patch("requests.Session", side_effect=AssertionError("network session")), \
                    self.assertRaises(ValueError):
                self.quiet_run(execute=True, limit=1)
            load.assert_called_once_with(self.root / ".env", override=False)
        self.assertFalse((self.root / "data").exists())
        session = Mock()
        for value in (None, "", "   "):
            with self.assertRaises(ValueError):
                extractor.fetch_payload(session, {}, value)
        session.get.assert_not_called()

    def test_environment_key_is_private_and_frozen_parameters_reach_transport(self):
        session = Mock()
        session.get.return_value = self.response(self.payload())
        output = io.StringIO()
        with patch.dict(os.environ, {"CENSUS_API_KEY": "  fake-secret  "}, clear=True), \
                patch("dotenv.load_dotenv") as load, redirect_stdout(output):
            extractor.run(root=self.root, scope=self.scope, execute=True, limit=1, session=session)
        load.assert_called_once_with(self.root / ".env", override=False)
        session.get.assert_called_once_with(extractor.API_URL,
            params={**extractor.request_params(self.scope, self.batch), "key": "fake-secret"},
            timeout=60, allow_redirects=False)
        self.assertNotIn("fake-secret", output.getvalue())
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn("fake-secret", file.read_text())

    def test_authentication_client_errors_and_redirects_stop_without_retry_or_save(self):
        for status in (400, 401, 403, 302):
            session = Mock()
            response = self.response({"error": "private fake-secret"}, status=status)
            session.get.return_value = response
            with self.subTest(status=status), patch("pipeline.extract_mvp.time.sleep") as sleep, \
                    self.assertRaises(ValueError) as error:
                self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
            self.assertEqual(session.get.call_count, 1)
            sleep.assert_not_called()
            response.json.assert_not_called()
            self.assertNotIn("fake-secret", str(error.exception))
        self.assertFalse((self.root / "data").exists())
        for file in self.root.rglob("*.json"):
            self.assertNotIn("fake-secret", file.read_text())

    def test_timeouts_and_retryable_statuses_have_exact_attempt_and_wait_limits(self):
        for failure in (requests.Timeout("private fake-secret"), 429, 500, 502, 503, 504):
            session = Mock()
            if isinstance(failure, Exception):
                session.get.side_effect = failure
            else:
                session.get.return_value = self.response(status=failure)
            with self.subTest(failure=type(failure).__name__ if isinstance(failure, Exception) else failure), \
                    patch("pipeline.extract_mvp.time.sleep") as sleep, self.assertRaises(ValueError) as error:
                extractor.process_batch(self.root, self.scope, self.batch, session, "fake-secret")
            self.assertEqual(session.get.call_count, 3)
            self.assertEqual(sleep.call_args_list, [call(1), call(2)])
            self.assertTrue(all(c.kwargs["timeout"] == 60 for c in session.get.call_args_list))
            self.assertNotIn("fake-secret", str(error.exception))
        self.assertFalse((self.root / "data").exists())

    def test_retry_after_seconds_and_http_date_are_honored_before_recovery(self):
        now = datetime(2030, 1, 1, 0, 0, 0, 500000, tzinfo=timezone.utc)
        http_date = format_datetime(now + timedelta(seconds=7.5), usegmt=True)
        for status, header, wait in ((429, "7", 7), (503, "0", 1),
                                     (503, "00060", 60), (429, http_date, 8)):
            session = Mock()
            session.get.side_effect = [self.response(status=status, headers={"Retry-After": header}),
                                       self.response(self.payload())]
            with self.subTest(header=header), patch("pipeline.extract_mvp.datetime") as clock, \
                    patch("pipeline.extract_mvp.time.sleep") as sleep:
                clock.now.return_value = now
                payload, returned_status = extractor.fetch_payload(session, {}, "fake-secret")
            self.assertEqual((payload, returned_status), (self.payload(), 200))
            self.assertEqual(session.get.call_count, 2)
            sleep.assert_called_once_with(wait)

    def test_bad_retry_after_uses_backoff_and_long_wait_stops_without_early_retry(self):
        for header in ("", "-1", "1.5", "not-a-date", "private fake-secret"):
            session = Mock()
            session.get.side_effect = [self.response(status=429, headers={"Retry-After": header}),
                                       self.response(self.payload())]
            with self.subTest(header=header), patch("pipeline.extract_mvp.time.sleep") as sleep:
                extractor.fetch_payload(session, {}, "fake-secret")
            sleep.assert_called_once_with(1)
        future = format_datetime(datetime(2099, 1, 1, tzinfo=timezone.utc), usegmt=True)
        for header in ("61", "000120", "9" * 5000, future):
            session = Mock()
            session.get.return_value = self.response(status=429, headers={"Retry-After": header})
            with self.subTest(header=header[:40]), patch("pipeline.extract_mvp.time.sleep") as sleep, \
                    self.assertRaises(ValueError) as error:
                extractor.process_batch(self.root, self.scope, self.batch, session, "fake-secret")
            self.assertEqual(session.get.call_count, 1)
            sleep.assert_not_called()
            self.assertIn("stopped without an early retry", str(error.exception))
        self.assertFalse((self.root / "data").exists())

    def test_invalid_json_html_and_json_error_objects_are_not_saved(self):
        responses = [self.response(), self.response({"error": "API rejected this request"})]
        responses[0].text = "<html>API error page</html>"
        responses[0].json.side_effect = ValueError("private fake-secret")
        for response in responses:
            session = Mock()
            session.get.return_value = response
            with patch("pipeline.extract_mvp.time.sleep") as sleep, self.assertRaises(ValueError) as error:
                self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
            self.assertNotIn("fake-secret", str(error.exception))
            self.assertEqual(session.get.call_count, 1)
            sleep.assert_not_called()
        self.assertFalse((self.root / "data").exists())
        for path in (self.root / "reports/generated/mvp_extraction").glob("run_*.json"):
            report = json.loads(path.read_bytes())
            self.assertEqual((report["status"], report["full_mvp_complete"], report["batches"]),
                             ("failed", False, []))

    def test_json_escaped_key_echo_is_rejected_before_any_data_is_saved(self):
        response = self.response(self.payload(PORT_NAME="fake-secret"))
        response.text = response.text.replace("fake-secret", "\\u0066ake-secret")
        self.assertNotIn("fake-secret", response.text)
        session = Mock()
        session.get.return_value = response
        with self.assertRaises(ValueError) as error:
            extractor.process_batch(self.root, self.scope, self.batch, session, "fake-secret")
        self.assertNotIn("fake-secret", str(error.exception))
        self.assertFalse((self.root / "data").exists())

    def test_success_metrics_have_real_byte_counts_monotonic_timing_and_run_lineage(self):
        session = Mock()
        response = self.response(self.payload())
        session.get.return_value = response
        with patch("pipeline.extract_mvp.time.perf_counter", side_effect=[0, 1, 3, 10]):
            report = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        batch = report["batches"][0]
        self.assertEqual((report["report_schema_version"], len(report["extraction_run_id"])), (2, 32))
        self.assertEqual(report, self.saved_run(report["extraction_run_id"]))
        self.assertIsNotNone(report["finished_at_utc"])
        self.assertEqual(report["execution_duration_seconds"], 10)
        self.assertEqual((batch["http_attempts"], batch["retries"], batch["request_duration_seconds"]), (1, 0, 2))
        attempt = batch["request_attempts"][0]
        self.assertEqual((attempt["http_status"], attempt["response_body_bytes"], attempt["failure_category"]),
                         (200, len(response.content), None))
        self.assertEqual((batch["raw_rows"], batch["processed_rows"]), (1, 1))
        self.assertEqual(batch["raw_file_bytes"], (self.root / batch["files"]["raw_json"]).stat().st_size)
        metadata = json.loads((self.root / batch["files"]["metadata_json"]).read_bytes())
        self.assertEqual(metadata["extraction_run_id"], report["extraction_run_id"])
        self.assertEqual(metadata["retrieval_measurements"]["response_body_bytes"], len(response.content))
        self.assertEqual(batch["source"]["source_last_update_values"], ["2026-10-01"])
        self.assertNotIn("fake-secret", json.dumps(report))

    def test_cached_legacy_input_keeps_unknown_history_and_original_files_unchanged(self):
        session = Mock()
        session.get.return_value = self.response(self.payload())
        first = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        raw, meta, processed = extractor.cache_paths(self.root, self.scope, self.batch)
        legacy = json.loads(meta.read_bytes())
        legacy.pop("extraction_run_id")
        legacy.pop("retrieval_measurements")
        meta.write_bytes(extractor.json_bytes(legacy))
        originals = {p: p.read_bytes() for p in (raw, meta, processed)}
        session.reset_mock()
        with patch("dotenv.load_dotenv", side_effect=AssertionError("secret access")):
            report = self.quiet_run(execute=True, limit=1, session=session)
        session.get.assert_not_called()
        self.assertNotEqual(first["extraction_run_id"], report["extraction_run_id"])
        batch = report["batches"][0]
        self.assertEqual((batch["http_attempts"], batch["retries"], batch["request_attempts"]), (0, 0, []))
        self.assertIsNone(batch["request_duration_seconds"])
        self.assertIsNone(batch["source"]["retrieval_measurements"])
        self.assertIsNone(batch["source"]["extraction_run_id"])
        self.assertEqual(batch["source"]["retrieved_at_utc"], legacy["retrieved_at_utc"])
        self.assertEqual((report["totals"]["cached_batches"], report["totals"]["http_attempts"]), (1, 0))
        self.assertTrue(all(p.read_bytes() == content for p, content in originals.items()))

    def test_retry_metrics_separate_attempt_time_wait_time_and_all_response_bytes(self):
        session = Mock()
        responses = [self.response(status=503), self.response(self.payload())]
        session.get.side_effect = responses
        with patch("pipeline.extract_mvp.time.perf_counter", side_effect=[0, 1, 3, 4, 5, 6, 9, 12]), \
                patch("pipeline.extract_mvp.time.sleep"):
            report = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        totals = report["totals"]
        self.assertEqual((totals["http_attempts"], totals["retries"], totals["completed_batches"]), (2, 1, 1))
        self.assertEqual((totals["request_duration_seconds"], totals["retry_wait_seconds"],
                          report["execution_duration_seconds"]), (5, 1, 12))
        self.assertEqual(totals["response_body_bytes_known_total"], sum(len(r.content) for r in responses))
        self.assertEqual(totals["response_body_bytes_unknown_attempts"], 0)
        self.assertEqual([a["http_status"] for a in report["batches"][0]["request_attempts"]], [503, 200])

    def test_timeout_exhaustion_is_recorded_with_unknown_status_and_body_sizes(self):
        session = Mock()
        session.get.side_effect = requests.Timeout("https://private/?key=fake-secret")
        with patch("pipeline.extract_mvp.time.perf_counter", side_effect=range(100)), \
                patch("pipeline.extract_mvp.time.sleep"), self.assertRaises(ValueError):
            self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        report = self.saved_run()
        failed = report["failed_batch"]
        self.assertEqual((report["status"], report["failure_category"], report["batches"]), ("failed", "timeout", []))
        self.assertEqual((failed["http_attempts"], failed["retries"], failed["processed_rows"]), (3, 2, 0))
        self.assertTrue(all(a["http_status"] is None and a["response_body_bytes"] is None
                            for a in failed["request_attempts"]))
        self.assertEqual(report["totals"]["response_body_bytes_unknown_attempts"], 3)
        self.assertEqual(report["totals"]["request_duration_seconds"], 3)
        self.assertEqual(report["totals"]["retry_wait_requested_seconds"], 3)
        self.assertNotIn("fake-secret", json.dumps(report))
        self.assertFalse((self.root / "data").exists())

    def test_missing_key_still_produces_a_failed_execution_report_without_requests(self):
        with patch.dict(os.environ, {}, clear=True), patch("dotenv.load_dotenv"), \
                patch("requests.Session", side_effect=AssertionError("network session")), \
                self.assertRaises(ValueError):
            self.quiet_run(execute=True, limit=1)
        report = self.saved_run()
        self.assertEqual((report["status"], report["failure_category"]), ("failed", "authentication"))
        self.assertEqual((report["totals"]["http_attempts"], report["totals"]["not_started_batches"]), (0, 1))
        self.assertIsNone(report["failed_batch"])
        self.assertIsNotNone(report["finished_at_utc"])

    def test_no_data_metrics_do_not_confuse_empty_http_body_with_saved_null_json(self):
        session = Mock()
        session.get.return_value = self.response(status=204)
        report = self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        batch = report["batches"][0]
        self.assertEqual((batch["raw_rows"], batch["processed_rows"], batch["data_status"]), (0, 0, "no_data"))
        self.assertEqual(batch["request_attempts"][0]["response_body_bytes"], 0)
        self.assertEqual(batch["raw_file_bytes"], len(b"null\n"))
        self.assertEqual((report["totals"]["no_data_batches"], report["totals"]["downloaded_batches"]), (1, 1))

    def test_invalid_json_metrics_keep_bytes_but_no_raw_row_claim_or_private_body(self):
        session = Mock()
        response = self.response()
        response.text = "<html>API error</html>"
        response.content = response.text.encode()
        response.json.side_effect = ValueError("private fake-secret")
        session.get.return_value = response
        with self.assertRaises(ValueError):
            self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        report = self.saved_run()
        self.assertEqual(report["failure_category"], "invalid_json")
        self.assertIsNone(report["failed_batch"]["raw_rows"])
        self.assertEqual(report["totals"]["response_body_bytes_known_total"], len(response.content))
        self.assertNotIn("fake-secret", json.dumps(report))

    def test_completed_batch_is_checkpointed_before_a_later_batch_fails(self):
        session = Mock()
        observed_checkpoints = []
        def respond(*args, **kwargs):
            if session.get.call_count == 1:
                return self.response(self.payload())
            observed_checkpoints.append(self.saved_run())
            raise requests.Timeout("private fake-secret")
        session.get.side_effect = respond
        with patch("pipeline.extract_mvp.time.sleep"), self.assertRaises(ValueError):
            self.quiet_run(execute=True, limit=2, session=session, key="fake-secret")
        self.assertTrue(observed_checkpoints)
        self.assertTrue(all(r["status"] == "running" and len(r["batches"]) == 1
                            and r["totals"]["completed_batches"] == 1 for r in observed_checkpoints))
        report = self.saved_run()
        self.assertEqual((report["totals"]["completed_batches"], report["totals"]["failed_batches"]), (1, 1))
        self.assertEqual((report["totals"]["http_attempts"], report["totals"]["retries"]), (4, 2))
        self.assertEqual(report["totals"]["processed_rows"], 1)
        self.assertFalse(report["full_mvp_complete"])

    def test_interruption_saves_attempt_and_run_status_and_closes_owned_session(self):
        session = Mock()
        session.get.side_effect = KeyboardInterrupt()
        with patch("requests.Session", return_value=session), self.assertRaises(KeyboardInterrupt):
            self.quiet_run(execute=True, limit=1, key="fake-secret")
        report = self.saved_run()
        self.assertEqual((report["status"], report["failed_batch"]["status"]), ("interrupted", "interrupted"))
        self.assertEqual((report["totals"]["interrupted_batches"], report["totals"]["http_attempts"]), (1, 1))
        self.assertFalse(report["full_mvp_complete"])
        session.close.assert_called_once()
        with patch("pipeline.extract_mvp.run", side_effect=KeyboardInterrupt()), \
                redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as error:
            extractor.main(["--execute", "--limit", "1"])
        self.assertEqual(error.exception.code, 130)

    def test_interrupted_retry_wait_records_actual_wait_without_claiming_a_retry(self):
        session = Mock()
        session.get.return_value = self.response(status=429, headers={"Retry-After": "7"})
        with patch("pipeline.extract_mvp.time.perf_counter", side_effect=[0, 1, 2, 3, 3.25, 4]), \
                patch("pipeline.extract_mvp.time.sleep", side_effect=KeyboardInterrupt()), \
                self.assertRaises(KeyboardInterrupt):
            self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        report = self.saved_run()
        self.assertEqual(report["status"], "interrupted")
        self.assertEqual((report["totals"]["http_attempts"], report["totals"]["retries"]), (1, 0))
        self.assertEqual((report["totals"]["retry_wait_requested_seconds"],
                          report["totals"]["retry_wait_seconds"]), (7, 0.25))

    def test_csv_write_failure_is_not_counted_as_a_completed_batch(self):
        session = Mock()
        session.get.return_value = self.response(self.payload())
        original_write = extractor.atomic_write
        def fail_csv(path, content):
            if path.suffix == ".csv":
                raise OSError("private fake-secret")
            return original_write(path, content)
        with patch("pipeline.extract_mvp.atomic_write", side_effect=fail_csv), self.assertRaises(OSError):
            self.quiet_run(execute=True, limit=1, session=session, key="fake-secret")
        report = self.saved_run()
        self.assertEqual(report["failure_category"], "file_error")
        self.assertEqual((report["totals"]["completed_batches"], report["totals"]["processed_rows"]), (0, 0))
        self.assertEqual(report["totals"]["raw_rows_known_total"], 1)
        self.assertNotIn("fake-secret", json.dumps(report))

    def test_legacy_entrypoint_uses_the_bounded_production_runner(self):
        with patch("pipeline.extract_mvp.main") as main:
            runpy.run_path(str(ROOT / "census_sample_test.py"), run_name="__main__")
        main.assert_called_once_with(["--execute", "--month", "2025-01", "--port", "2704",
                                      "--hs2", "84", "--limit", "1"])


if __name__ == "__main__":
    unittest.main()
