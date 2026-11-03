"""Offline invariants for immutable, versioned scope snapshots."""

import copy
import hashlib
import json
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

from pipeline.freeze_scope import freeze_scope
from pipeline.scope import SOURCE_FILES, load_frozen_scope


class FrozenScopeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "config").mkdir()
        self.ports = [f"{100+i:04d}" for i in range(1, 16)]
        self.hs2 = [f"{i:02d}" for i in range(1, 21)]
        self.countries = [str(2000+i) for i in range(1, 16)]
        dates = {"start_month": "2019-01", "end_month": "2023-12"}
        self.write("config/project.json", {"start_month": "2019-01", "end_month": "2025-12"})
        self.write("config/selected_ports.json", {**dates, "ports": self.ports})
        self.write("config/selected_hs2.json", {**dates, "ports": self.ports, "hs2_codes": self.hs2})
        self.write("config/selected_countries.json", {**dates, "ports": self.ports, "hs2_codes": self.hs2, "country_codes": self.countries})
        self.snapshot = self.root / "config/frozen_scope_v1.json"
        self.checksum = self.snapshot.with_suffix(".sha256")

    def write(self, name, data):
        (self.root / name).write_text(json.dumps(data), encoding="utf-8")

    def rehash_snapshot(self, data):
        content = (json.dumps(data, indent=2) + "\n").encode()
        self.snapshot.write_bytes(content)
        self.checksum.write_text(hashlib.sha256(content).hexdigest() + "\n")

    def test_creation_preserves_codes_all_months_and_public_provenance(self):
        scope, created = freeze_scope(self.root)
        self.assertTrue(created)
        self.assertEqual(scope.ports, tuple(self.ports))
        self.assertEqual(scope.hs2_codes, tuple(self.hs2))
        self.assertEqual(scope.country_codes, tuple(self.countries))
        self.assertEqual(len(scope.months), 84)
        self.assertEqual((scope.months[0], scope.months[-1]), ("2019-01", "2025-12"))
        self.assertEqual((scope.selection_start_month, scope.selection_end_month), ("2019-01", "2023-12"))
        self.assertEqual(scope.logical_combination_count, 378000)
        data = json.loads(self.snapshot.read_bytes())
        self.assertEqual(set(data["source_files"]), set(SOURCE_FILES))
        for name, digest in data["source_files"].items():
            self.assertEqual(hashlib.sha256((self.root / name).read_bytes()).hexdigest(), digest)

    def test_repeat_creation_and_check_do_not_replace_saved_bytes(self):
        first, _ = freeze_scope(self.root)
        original = (self.snapshot.read_bytes(), self.checksum.read_bytes(), self.snapshot.stat().st_mtime_ns)
        for check_only in (False, True):
            scope, created = freeze_scope(self.root, check_only=check_only)
            self.assertFalse(created)
            self.assertEqual(scope.sha256, first.sha256)
        self.assertEqual(original, (self.snapshot.read_bytes(), self.checksum.read_bytes(), self.snapshot.stat().st_mtime_ns))
        source = self.root / "config/selected_ports.json"
        data = json.loads(source.read_text())
        data["selected_at_utc"] = "2026-10-26T00:00:00+00:00"
        source.write_text(json.dumps(data))
        scope, created = freeze_scope(self.root)
        self.assertFalse(created)
        self.assertEqual(scope.sha256, first.sha256)
        self.assertEqual(original[0], self.snapshot.read_bytes())

    def test_snapshot_edit_is_detected_and_not_repaired_automatically(self):
        freeze_scope(self.root)
        data = json.loads(self.snapshot.read_bytes())
        data["ports"][0] = "9999"
        self.snapshot.write_text(json.dumps(data))
        altered = self.snapshot.read_bytes()
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            load_frozen_scope(self.snapshot)
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            freeze_scope(self.root)
        self.assertEqual(altered, self.snapshot.read_bytes())

    def test_schema_and_members_are_checked_even_with_a_matching_checksum(self):
        freeze_scope(self.root)
        original = json.loads(self.snapshot.read_bytes())
        changes = [
            ("ports", [101, *self.ports[1:]]),
            ("ports", [self.ports[0], *self.ports[:-1]]),
            ("hs2_codes", ["1", *self.hs2[1:]]),
            ("country_codes", self.countries[:-1]),
            ("selection_end_month", "2026-01"),
            ("start_month", "2026-01"),
            ("frozen", False),
            ("schema_version", True),
        ]
        for field, value in changes:
            data = copy.deepcopy(original)
            data[field] = value
            self.rehash_snapshot(data)
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                load_frozen_scope(self.snapshot)

    def test_source_drift_is_rejected_but_reviewed_v2_preserves_v1(self):
        scope, _ = freeze_scope(self.root)
        original = self.snapshot.read_bytes()
        for name in SOURCE_FILES[1:]:
            data = json.loads((self.root / name).read_text())
            data["ports"][0] = "9999"
            self.write(name, data)
        with self.assertRaisesRegex(ValueError, "differ from the frozen scope"):
            freeze_scope(self.root, check_only=True)
        v2, created = freeze_scope(self.root, version="v2")
        self.assertTrue(created)
        self.assertEqual(v2.scope_version, "v2")
        self.assertEqual(v2.ports[0], "9999")
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.assertEqual(load_frozen_scope(self.snapshot).sha256, scope.sha256)

    def test_mvp_date_drift_and_inconsistent_selection_dates_are_rejected(self):
        freeze_scope(self.root)
        self.write("config/project.json", {"start_month": "2019-01", "end_month": "2026-12"})
        with self.assertRaisesRegex(ValueError, "differ from the frozen scope"):
            freeze_scope(self.root, check_only=True)
        source = self.root / "config/selected_hs2.json"
        data = json.loads(source.read_text())
        data["end_month"] = "2024-12"
        source.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "Selection periods disagree"):
            freeze_scope(self.root)

    def test_standalone_loader_and_in_memory_members_cannot_drift(self):
        freeze_scope(self.root)
        for name in SOURCE_FILES:
            (self.root / name).unlink()
        scope = load_frozen_scope(self.snapshot)
        with self.assertRaises(FrozenInstanceError):
            scope.ports += ("9999",)
        with self.assertRaises(TypeError):
            scope.hs2_codes[0] = "99"
        for month in scope.months:
            scope.validate_membership(period=month, port_code=self.ports[0], hs2_code=self.hs2[0], country_code=self.countries[0])
        for fields in [
            {"period": "2026-01"}, {"port_code": "9999"},
            {"hs2_code": "99"}, {"country_code": "9999"},
        ]:
            values = {"period": "2019-01", "port_code": self.ports[0], "hs2_code": self.hs2[0], "country_code": self.countries[0], **fields}
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "outside"):
                scope.validate_membership(**values)

    def test_incomplete_pair_and_check_before_creation_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "No frozen snapshot"):
            freeze_scope(self.root, check_only=True)
        freeze_scope(self.root)
        original = self.snapshot.read_bytes()
        self.checksum.unlink()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            freeze_scope(self.root)
        self.assertEqual(self.snapshot.read_bytes(), original)
        self.assertFalse(self.checksum.exists())

    def test_expected_model_scope_hash_is_enforced(self):
        scope, _ = freeze_scope(self.root)
        self.assertEqual(load_frozen_scope(self.snapshot, expected_sha256=scope.sha256), scope)
        with self.assertRaisesRegex(ValueError, "recorded for this run or model"):
            load_frozen_scope(self.snapshot, expected_sha256="0" * 64)


if __name__ == "__main__":
    unittest.main()
