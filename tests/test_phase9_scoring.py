import json
from decimal import Decimal
import unittest

from analytics.anomaly_scoring import score_observation, classify_score
from pipeline.scope import ROOT


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / "config/phase9_anomaly_policy_v1.json").read_bytes())

    def test_signed_residual_and_dimensionless_scale(self):
        high = score_observation(130, "100.00", [10] * 12, self.policy)
        low = score_observation(70, "100.00", [10] * 12, self.policy)
        self.assertEqual(Decimal(high["residual"]), 30)
        self.assertEqual(Decimal(high["signed_score"]), 3)
        self.assertEqual(Decimal(low["signed_score"]), -3)
        scaled = score_observation(130000, "100000.00", [10000] * 12, self.policy)
        self.assertEqual(high["signed_score"], scaled["signed_score"])

    def test_floor_zero_actual_and_insufficient_calibration(self):
        score = score_observation(0, "10.00", [0] * 12, self.policy)
        self.assertEqual(Decimal(score["training_scale_usd"]), 1)
        self.assertEqual(Decimal(score["signed_score"]), -10)
        self.assertEqual(score_observation(0, "0.00", [0] * 11, self.policy)["score_status"], "insufficient_training_pairs")

    def test_thresholds_are_inclusive_and_normal_residual_can_be_nonzero(self):
        for value, direction in [("3", "high"), ("-3", "low"), ("2.999999999999", "normal"), ("-2.9", "normal"), ("0", "normal")]:
            result = classify_score(value, self.policy)
            self.assertEqual(result["direction"], direction)
            self.assertEqual(result["is_anomaly"], direction != "normal")


if __name__ == "__main__":
    unittest.main()
