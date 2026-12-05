import unittest

from aps.core.randomizer import enabled, weighted_choice


class RandomizerTests(unittest.TestCase):
    def test_weighted_distribution_and_zero(self):
        pool = [{"id": "a", "enabled": True, "weight": 1}, {"id": "b", "enabled": True, "weight": 9},
                {"id": "c", "enabled": True, "weight": 0}]
        results = [weighted_choice(pool, seed, "test", 0, {})["id"] for seed in range(3000)]
        self.assertNotIn("c", results)
        self.assertTrue(0.87 < results.count("b") / len(results) < 0.93)

    def test_probability_gate_uses_both_layers(self):
        rate = sum(enabled(seed, "test", 0, 0.5, 0.4) for seed in range(3000)) / 3000
        self.assertTrue(0.17 < rate < 0.23)
        self.assertFalse(enabled(1, "test", 0, 0, 1))
        self.assertFalse(enabled(1, "test", 0, 1, 0))
        self.assertTrue(enabled(1, "test", 0, 1, 1))

    def test_candidate_order_does_not_change_selection(self):
        pool = [{"id": "a", "enabled": True}, {"id": "b", "enabled": True}]
        for seed in range(30):
            self.assertEqual(weighted_choice(pool, seed, "x", 0, {}), weighted_choice(pool[::-1], seed, "x", 0, {}))

    def test_extreme_factors_are_finite_and_balanced(self):
        pool = [{"id": "a", "enabled": True, "weight": 1e300}, {"id": "b", "enabled": True, "weight": 1e-300}]
        weights = {"a": 1e-300, "b": 1e300}
        counts = [weighted_choice(pool, seed, "x", 0, weights)["id"] for seed in range(1000)]
        self.assertTrue(400 < counts.count("a") < 600)

    def test_empty_disabled_and_zero_pool(self):
        self.assertIsNone(weighted_choice([], 1, "x", 0, {}))
        self.assertIsNone(weighted_choice([{"id": "a", "enabled": False}], 1, "x", 0, {}))
