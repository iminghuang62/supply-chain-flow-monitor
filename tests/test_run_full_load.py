"""Offline checks for the Phase 7.3 full-run coordinator."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline import run_full_load as full
from pipeline import verify_quality_inputs as inputs
from test_full_loader import fixture


class FullRunOfflineTests(unittest.TestCase):
    def test_quality_evidence_is_indexed_once_and_bound_to_source(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            _, approved, batch = fixture(root)
            indexed = full.quality_index(root, approved, {"batches": [batch]})
            self.assertEqual(len(indexed[batch["batch_id"]]), 11)
            ref = approved["local_rule_evidence"]
            path = root / ref["path"]
            lines = path.read_text().splitlines()
            rule = json.loads(lines[0])
            rule["source_sha256"] = "f" * 64
            lines[0] = json.dumps(rule)
            content = ("\n".join(lines) + "\n").encode()
            path.write_bytes(content)
            ref.update(sha256=inputs.sha(content), bytes=len(content))
            with self.assertRaisesRegex(ValueError, "wrong source"):
                full.quality_index(root, approved, {"batches": [batch]})

    def test_preview_has_no_database_or_secret_access(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scope, approved, batch = fixture(root)
            approved.update(approved_row_count=1)
            with patch.object(full, "load_frozen_scope", return_value=scope), \
                 patch.object(full.preflight, "prepare_inputs", return_value=(approved, {"batches": [batch]}, {})), \
                 patch.object(full, "connect_project_database", side_effect=AssertionError("DB opened")), \
                 patch("dotenv.load_dotenv", side_effect=AssertionError("Secrets read")):
                self.assertIsNone(full.run(root=root))


if __name__ == "__main__":
    unittest.main()
