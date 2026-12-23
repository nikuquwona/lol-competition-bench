"""Independent numeric examples for the published scoring rules."""
import math
import unittest

from forecasting.offline.scoring import grade, prediction


class ForecastScores(unittest.TestCase):
    def grade(self, values, answer="a", reference=None):
        opts = list("abc"[:len(values)])
        question = dict(id="test", options=opts, as_of="2026-01-01T00:00:00Z")
        outcome = dict(question_id="test", answer=answer) if answer else None
        prior = None if reference is None else dict(
            question_id="test", observed_at="2025-12-31T23:59:00Z",
            bucket_seconds=60, sources=["fixture"], p=dict(zip(opts, reference)))
        settlement = {"outcome": outcome, "reference": prior, "lambda": .5, "epsilon": 1e-6}
        return grade(question, {"probabilities": dict(zip(opts, values))}, settlement)

    def test_only_complete_finite_probability_distributions(self):
        for invalid in [
            {"probabilities": {"a": 1, "b": 0}},
            {"probabilities": {"a": .7, "b": .2, "c": .2}},
            {"probabilities": {"a": True, "b": 0, "c": 0}},
            {"probabilities": {"a": float("nan"), "b": .2, "c": .8}},
            {"probabilities": {"a": 1.1, "b": -.1, "c": 0}},
            {"answer": "a"},
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                prediction(invalid, ["a", "b", "c"])

    def test_multiclass_brier_and_tied_choices(self):
        self.assertAlmostEqual(self.grade([.7, .2, .1])["brier_reward"], .93)
        self.assertAlmostEqual(self.grade([.7, .2, .1], "b")["brier_reward"], .43)
        self.assertEqual(self.grade([.45, .45, .1])["accuracy"], .5)
        self.assertEqual(self.grade([.45, .45, .1], "c")["accuracy"], 0)

    def test_honest_forecast_maximizes_expected_brier_reward(self):
        def expected(p):
            return sum(weight * self.grade([p, 1-p], answer)["brier_reward"]
                       for weight, answer in [(.7, "a"), (.3, "b")])
        self.assertGreater(expected(.7), expected(.99))
        self.assertGreater(expected(.7), expected(.5))

    def test_reference_changes_only_hybrid_log(self):
        base = self.grade([.9, .1])
        for prior in [[.2, .8], [.7, .3]]:
            result = self.grade([.9, .1], reference=prior)
            expected = .5 * (math.log(.9) + prior[0]*math.log(.9) + prior[1]*math.log(.1))
            self.assertAlmostEqual(result.pop("hybrid_log"), expected)
            self.assertEqual(result, base)
        self.assertEqual(self.grade([.9,.1], None, [.2,.8]), {"valid": 1, "settled": 0})
