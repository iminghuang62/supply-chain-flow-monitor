"""Whole-run chronological preparation: holdout invariance and missing actuals."""

import json
import unittest

from analytics.chronological_forecasts import prepare
from analytics.forecast_baseline import load_specification
from pipeline.scope import load_frozen_scope


class ChronologicalTests(unittest.TestCase):
    def setUp(self):
        self.scope = load_frozen_scope()
        self.policy, self.spec, _, _ = load_specification(self.scope)
        self.source = [{"port_code": self.scope.ports[0], "hs2_code": self.scope.hs2_codes[0],
                        "period": m, "summary_id": i + 1, "import_value_usd": i * 100}
                       for i, m in enumerate(self.scope.months)]

    def prepare(self, source):
        return prepare(self.scope, source, self.policy, self.spec, "a" * 64, "b" * 64)

    def test_heldout_revision_changes_actuals_but_not_predictions_or_training_version(self):
        first = self.prepare(self.source)
        changed = [dict(r, import_value_usd=10**15) if r["period"] >= "2025-01" else r for r in self.source]
        second = self.prepare(changed)
        self.assertEqual(first[1], second[1])
        for a, b in zip(first[2], second[2]):
            self.assertEqual(a["main"], b["main"])
            self.assertEqual(a["reference"], b["reference"])
            self.assertNotEqual(a["actual_value_snapshot"], b["actual_value_snapshot"])

    def test_missing_target_is_not_invented_as_zero_actual(self):
        source = [r for r in self.source if r["period"] != "2025-02"]
        _, _, pairs, _, _ = self.prepare(source)
        self.assertEqual(len(pairs), 11)
        self.assertNotIn("2025-02", [r["period"] for r in pairs])
        self.assertEqual(next(r for r in pairs if r["period"] == "2025-03")["main"]["reference_period"], "2024-03")

    def test_every_calibration_pair_and_anchor_precedes_origin(self):
        _, _, pairs, calibration, _ = self.prepare(self.source)
        for row in pairs:
            for name in ("main", "reference"):
                self.assertLessEqual(row[name]["reference_period"], "2024-12")
        for errors in calibration.values():
            for error in errors:
                self.assertLessEqual(error["target_period"], "2024-12")
                self.assertLessEqual(error["base_period"], "2024-12")


if __name__ == "__main__":
    unittest.main()
