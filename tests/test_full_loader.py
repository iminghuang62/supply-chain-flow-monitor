"""Offline checks for Phase 7.2's one-batch loading boundary."""

import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline import load_full
from pipeline import verify_quality_inputs as inputs
from pipeline.extract_mvp import API_URL, Batch, OUTPUT_FIELDS, json_bytes, request_params
from test_full_load_preflight import FixtureScope, write


def fixture(root):
    scope = FixtureScope()
    batch = {"batch_id": "2019-01_2704_all_hs2", "period": "2019-01", "port_code": "2704",
             "raw_rows": 1, "candidate_rows": 1, "excluded_rows": 0, "rejected_rows": 0, "files": {}}
    raw = write(root, "data/raw/mvp_v1/2019-01/2704_all_hs2.json", b'[["PORT"],["2704"]]')
    batch["files"]["raw_json"] = raw
    metadata = {"scope_version": "v1", "scope_sha256": scope.sha256, "endpoint": API_URL,
                "request": request_params(scope, Batch(batch["period"], batch["port_code"], scope.hs2_codes)),
                "payload_sha256": raw["sha256"], "http_status": 200, "row_count": 1,
                "data_status": "observed_rows", "retrieved_at_utc": "2026-11-10T01:00:00-08:00",
                "retrieval_measurements": {"response_body_bytes": 18}}
    batch["files"]["metadata_json"] = write(root, "data/raw/mvp_v1/2019-01/2704_all_hs2.meta.json",
                                               json_bytes(metadata))
    row = {field: "" for field in OUTPUT_FIELDS}
    row.update(period="2019-01", port_code="2704", country_code="5700", hs2_code="84",
               general_import_value_usd="123", vessel_shipping_weight_kg="0",
               air_shipping_weight_kg="", containerized_vessel_shipping_weight_kg="0",
               port_name="Los Angeles", country_name="China", hs2_description="Machinery",
               source_last_update="0", scope_version="v1", scope_sha256=scope.sha256)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS)
    writer.writeheader()
    writer.writerow(row)
    batch["files"]["processed_csv"] = write(root, "data/processed/mvp_v1/2019-01/2704_all_hs2.csv",
                                                stream.getvalue().encode())
    rules = []
    for name in load_full.handoff.RULES:
        rules.append({"batch_id": batch["batch_id"], "source_path": raw["path"],
                      "source_sha256": raw["sha256"], "rule_name": name, "status": "pass",
                      "affected_rows": 0, "checked_at_utc": "2026-11-11T01:00:00+00:00"})
    content = b"".join(json.dumps(rule, sort_keys=True).encode() + b"\n" for rule in rules)
    rule_ref = write(root, "reports/generated/phase6/handoff/fixture/quality_rules.jsonl", content)
    rule_ref["records"] = len(rules)
    evidence = {}
    for phase in ("6.2", "6.3", "6.4"):
        ref = write(root, f"reports/generated/phase6/{phase}/fixture/evidence.jsonl", b"")
        ref["records"] = 0
        evidence[phase] = ref
    approved = {"row_outcomes": {"rejected_rows": 0}, "local_rule_evidence": rule_ref,
                "local_row_evidence": evidence}
    return scope, approved, batch


class FullLoaderOfflineTests(unittest.TestCase):
    def test_approved_batch_preserves_exact_values_null_and_source_metadata(self):
        with TemporaryDirectory() as directory:
            scope, approved, batch = fixture(Path(directory).resolve())
            item = load_full.prepare_batch(Path(directory).resolve(), scope, approved, batch)
            rules = load_full.rules_for_batch(Path(directory).resolve(), approved, batch)
            self.assertEqual(item["rows"][0]["values"], (123, 0, None, 0))
            self.assertEqual(item["rows"][0]["last_update"], "0")
            self.assertEqual(item["response_bytes"], 18)
            self.assertEqual(item["retrieved_at"], datetime(2026, 11, 10, 9))
            self.assertEqual(len(rules), 11)
            self.assertEqual(load_full.rejections_for_batch(Path(directory).resolve(), approved, batch), [])
            self.assertEqual(rules[0][3].tzinfo, None)

    def test_changed_csv_or_missing_rule_stops(self):
        for change in ("csv", "rule"):
            with self.subTest(change=change), TemporaryDirectory() as directory:
                root = Path(directory).resolve()
                scope, approved, batch = fixture(root)
                if change == "csv":
                    path = root / batch["files"]["processed_csv"]["path"]
                    path.write_bytes(path.read_bytes() + b"tampered")
                    with self.assertRaises(ValueError):
                        load_full.prepare_batch(root, scope, approved, batch)
                else:
                    path = root / approved["local_rule_evidence"]["path"]
                    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:-1]))
                    with self.assertRaises(ValueError):
                        load_full.rules_for_batch(root, approved, batch)

    def test_preview_never_opens_mysql_or_reads_secrets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, batch = fixture(root)
            with patch.object(load_full, "load_frozen_scope", return_value=scope), \
                 patch.object(load_full.preflight, "prepare_inputs", return_value=(approved, {"batches": [batch]}, {})), \
                 patch.object(load_full, "connect_project_database", side_effect=AssertionError("DB opened")), \
                 patch("dotenv.load_dotenv", side_effect=AssertionError("Secrets read")):
                self.assertIsNone(load_full.run(batch_id=batch["batch_id"], root=root))

    def test_wrong_scope_and_integer_precision_stop(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, batch = fixture(root)
            path = root / batch["files"]["processed_csv"]["path"]
            for replacement in (b"123456789012345678901", b"-1"):
                with self.subTest(replacement=replacement):
                    changed = path.read_bytes().replace(b",123,", b"," + replacement + b",")
                    path.write_bytes(changed)
                    batch["files"]["processed_csv"] = {"path": batch["files"]["processed_csv"]["path"],
                        "sha256": inputs.sha(changed), "bytes": len(changed)}
                    with self.assertRaises(ValueError):
                        load_full.prepare_batch(root, scope, approved, batch)
                    scope, approved, batch = fixture(root)

    def test_rejected_row_fixture_is_bound_to_raw_source_once(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, batch = fixture(root)
            raw = json_bytes([["PORT"], ["2704"], ["bad"]])
            path = root / batch["files"]["raw_json"]["path"]
            path.write_bytes(raw)
            batch["files"]["raw_json"] = {"path": batch["files"]["raw_json"]["path"],
                                           "sha256": inputs.sha(raw), "bytes": len(raw)}
            batch["raw_rows"] = 2
            batch["rejected_rows"] = 1
            evidence = {"batch_id": batch["batch_id"], "source_path": batch["files"]["raw_json"]["path"],
                        "source_sha256": inputs.sha(raw), "source_row_number": 2,
                        "outcome": "rejected", "reasons": ["invalid_port_code"], "raw_record": {"PORT": "bad"}}
            content = json.dumps(evidence).encode() + b"\n"
            ref = approved["local_row_evidence"]["6.2"]
            (root / ref["path"]).write_bytes(content)
            approved["local_row_evidence"]["6.2"] = {"path": ref["path"], "sha256": inputs.sha(content),
                                                       "bytes": len(content), "records": 1}
            rejected = load_full.rejections_for_batch(root, approved, batch)
            self.assertEqual(rejected[0][0], {"PORT": "bad"})
            self.assertEqual(json.loads(rejected[0][1])["source_row_number"], 2)
            with self.assertRaisesRegex(ValueError, "count differs"):
                batch["rejected_rows"] = 2
                load_full.rejections_for_batch(root, approved, batch)


if __name__ == "__main__":
    unittest.main()
