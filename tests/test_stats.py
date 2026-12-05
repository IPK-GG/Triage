import unittest

from evalharness.stats import paired_bootstrap, wilson_interval


class WilsonTest(unittest.TestCase):
    def test_baseline_interval(self):
        low, high = wilson_interval(48, 116)
        self.assertAlmostEqual(low, 0.328, places=3)
        self.assertAlmostEqual(high, 0.505, places=3)

    def test_bounds(self):
        self.assertEqual(wilson_interval(0, 0), (0.0, 0.0))
        low, high = wilson_interval(0, 10)
        self.assertEqual(low, 0.0)
        self.assertGreater(high, 0.0)
        low, high = wilson_interval(10, 10)
        self.assertLess(low, 1.0)
        self.assertEqual(high, 1.0)

    def test_interval_narrows_with_n(self):
        low_small, high_small = wilson_interval(5, 10)
        low_large, high_large = wilson_interval(50, 100)
        self.assertLess(high_large - low_large, high_small - low_small)


class BootstrapTest(unittest.TestCase):
    def test_identical_runs_center_zero(self):
        flags = [1, 0, 1, 0, 1, 0, 1, 1, 0, 0]
        low, high = paired_bootstrap(flags, flags)
        self.assertLessEqual(low, 0.0)
        self.assertGreaterEqual(high, 0.0)
        self.assertEqual(low, 0.0)
        self.assertEqual(high, 0.0)

    def test_deterministic_for_seed(self):
        base = [1] * 32 + [0] * 84
        head = [1] * 48 + [0] * 68
        first = paired_bootstrap(base, head, seed=13)
        second = paired_bootstrap(base, head, seed=13)
        self.assertEqual(first, second)
        self.assertGreater(first[0], 0.0)
        self.assertGreater(first[1], first[0])

    def test_length_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            paired_bootstrap([1], [1, 0])


if __name__ == "__main__":
    unittest.main()
