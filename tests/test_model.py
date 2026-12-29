"""Numerical and physical checks for the single-event runoff equations."""

import unittest

import numpy as np

from hydrolab.model import evaluate, runoff


def cell_reference(pe, wm, b, f):
    """独立数值积分：等面积网格，按分位数分配容量并二分求初始水位。"""
    n = 50_000
    q = (np.arange(n) + 0.5) / n
    capacity = wm * (1 + b) * (1 - (1 - q) ** (1 / b))
    lo, hi = 0.0, wm * (1 + b)
    for _ in range(52):
        mid = (lo + hi) / 2
        if np.minimum(capacity, mid).mean() < f * wm:
            lo = mid
        else:
            hi = mid
    cell_deficit = np.maximum(0.0, capacity - (lo + hi) / 2)
    return np.maximum(0.0, pe - cell_deficit).mean()


class ModelTests(unittest.TestCase):
    def test_teaching_scenarios(self):
        # 本项目演示用的假设情景，非实测资料。
        scenarios = [
            (80, 110, [13.3002341483, 30.5, 69.0]),
            (50, 120, [5.5104643073, 12.8157853511, 38.0]),
        ]
        for pe, wm, expected in scenarios:
            with self.subTest(pe=pe):
                values = evaluate(pe, wm, 0.3, [0.2, 0.55, 0.9])
                np.testing.assert_allclose(values["runoff"], expected, atol=1e-9, rtol=0)

    def test_spatial_integration(self):
        for b in (0.1, 0.3, 1.0, 2.0):
            for pe, f in ((1.0, 0.0), (32.0, 0.24), (80.0, 0.55), (160.0, 0.95)):
                with self.subTest(pe=pe, b=b, f=f):
                    reference = cell_reference(pe, 110, b, f)
                    self.assertAlmostEqual(float(runoff(pe, 110, b, f)), reference, delta=2e-5)

    def test_critical_boundary(self):
        threshold = float(evaluate(80, 110, 0.3, 0.2)["critical_fraction"])
        self.assertAlmostEqual(threshold, 0.5300191803010097)
        f = np.array([threshold - 1e-6, threshold, threshold + 1e-6])
        result = evaluate(80, 110, 0.3, f)
        self.assertAlmostEqual(result["critical_rain"][1], 80.0)
        self.assertLess(result["saturated_fraction"][0], 1.0)
        np.testing.assert_array_equal(result["saturated_fraction"][1:], [1.0, 1.0])
        np.testing.assert_allclose(result["final_storage"][1:], 110.0)
        self.assertAlmostEqual(float(evaluate(150, 110, 0.3, 0)["critical_fraction"]), 0)

    def test_round_trip_close_to_capacity(self):
        # 小雨使临界比例非常接近 1，反算时应仍能识别蓄满边界。
        pe = np.geomspace(0.01, 120, 1000)
        for b in (0.0, 0.3, 1.0, 2.0):
            boundary = evaluate(pe, 160, b, 0)["critical_fraction"]
            r = evaluate(pe, 160, b, boundary)
            np.testing.assert_array_equal(r["saturated_fraction"], np.ones_like(pe))
            np.testing.assert_allclose(r["final_storage"], 160, rtol=0, atol=1e-12)

    def test_uniform_step(self):
        r = evaluate([0, 1, 50, 60, 100], 100, 0, 0.5)
        np.testing.assert_array_equal(r["runoff"], [0, 0, 0, 10, 50])
        np.testing.assert_array_equal(r["runoff"], r["uniform_runoff"])
        np.testing.assert_array_equal(r["saturated_fraction"], [0, 0, 1, 1, 1])
        np.testing.assert_allclose(r["critical_fraction"], [1, 0.99, 0.5, 0.4, 0])

    def test_zero_rain_and_full_storage(self):
        for b in (0, 0.3, 1.5):
            with np.errstate(all="raise"):
                dry = evaluate(0, 120, b, [0, 0.5, 1])
                full = evaluate([0, 1, 200], 120, b, 1)
            np.testing.assert_array_equal(dry["runoff"], np.zeros(3))
            np.testing.assert_array_equal(dry["gain"], np.zeros(3))
            np.testing.assert_array_equal(dry["final_storage"], [0, 60, 120])
            np.testing.assert_array_equal(dry["saturated_fraction"], dry["initial_saturated_fraction"])
            self.assertTrue(np.isnan(dry["coefficient"]).all())
            np.testing.assert_array_equal(full["runoff"], [0, 1, 200])
            np.testing.assert_array_equal(full["gain"], np.zeros(3))
            np.testing.assert_array_equal(full["saturated_fraction"], np.ones(3))

    def test_random_budgets_and_bounds(self):
        rng = np.random.default_rng(408)
        pe = rng.uniform(0, 300, 10_000)
        wm = rng.uniform(10, 600, pe.shape)
        b = rng.uniform(0, 2, pe.shape)
        f = rng.random(pe.shape)
        r = evaluate(pe, wm, b, f)
        np.testing.assert_array_equal(runoff(pe, wm, b, f), r["runoff"])
        np.testing.assert_allclose(pe, r["runoff"] + r["gain"], atol=1e-12)
        np.testing.assert_allclose(r["residual"], 0, atol=1e-12)
        self.assertTrue(np.all(r["final_storage"] <= wm))
        self.assertTrue(np.all(r["runoff"] >= r["uniform_runoff"] - 1e-12))
        self.assertTrue(np.all(r["saturated_fraction"] >= r["initial_saturated_fraction"]))
        for name in ("coefficient", "critical_fraction", "saturated_fraction"):
            self.assertTrue(np.all((r[name] >= 0) & (r[name] <= 1)))

    def test_broadcasting_and_monotonicity(self):
        for value in evaluate(80, 110, 0.3, 0.9).values():
            self.assertIsInstance(value, np.ndarray)
            self.assertEqual(value.shape, ())
        pe = np.linspace(0, 180, 121)[:, None]
        f = np.linspace(0, 1, 101)
        r = evaluate(pe, 120, 0.3, f)
        for value in r.values():
            self.assertEqual(value.shape, (121, 101))
        for axis in (0, 1):
            self.assertGreaterEqual(np.diff(r["runoff"], axis=axis).min(), -1e-12)

    def test_small_rain_limit(self):
        # 极小净雨时 R/PE 逼近雨前已蓄满面积比例。
        result = evaluate(1e-12, 110, 0.3, 0.6)
        self.assertAlmostEqual(
            float(result["coefficient"]), float(result["initial_saturated_fraction"]), places=12
        )

    def test_invalid_parameters(self):
        for args in [
            (-1, 100, 0.3, 0.5),
            (10, 0, 0, 0.5),
            (10, -1, 0.3, 0.5),
            (10, 100, -0.1, 0.5),
            (10, 100, 0.3, 50),
            (10, 100, 0.3, -0.1),
            (np.inf, 100, 0.3, 0.5),
            (10, 100, [0.3, np.nan], 0.5),
            (10, 100, 0.3j, 0.5),
            ([10, 20], 100, 0.3, [0.1, 0.2, 0.3]),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                evaluate(*args)


if __name__ == "__main__":
    unittest.main()
