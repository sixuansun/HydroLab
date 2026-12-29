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

    def test_exact_decimal_thresholds(self):
        # 前两例分别覆盖乘法向上、向下舍入，后两例覆盖非均匀容量。
        for pe, wm, b, f, expected in (
            (58, 100, 0, 0.42, 0),
            (45, 100, 0, 0.55, 0),
            (110, 100, 0.10, 0, 10),
            (100, 100, 1.0, 0.75, 75),
        ):
            with self.subTest(pe=pe, wm=wm, b=b, f=f):
                z = evaluate(pe, wm, b, f)
                self.assertEqual(z["saturated_fraction"], 1)
                self.assertEqual(z["final_storage"], wm)
                self.assertEqual(z["runoff"], expected)
                self.assertEqual(z["uniform_runoff"], expected)
                self.assertLess(float(evaluate(pe - 1e-8, wm, b, f)["saturated_fraction"]), 1)
                self.assertEqual(float(evaluate(pe + 1e-8, wm, b, f)["saturated_fraction"]), 1)

    def test_slider_boundary_sweep(self):
        # 用整数构造临界净雨量，避免期望值和浮点实现共享舍入误差。
        # 枚举 20–250 mm 的 WM、0–200 mm 的整毫米 PE，在两类情景中
        # 扫描滑块全部百分比或指数。加减真实扰动时不应被吸附到临界点。
        for uniform in (True, False):
            steps = np.arange(101) if uniform else np.arange(1, 151)
            wm, step = np.meshgrid(np.arange(20, 251), steps)
            scaled = wm * (100 - step if uniform else 100 + step)
            mask = (scaled % 100 == 0) & (scaled <= 20_000)
            wm, pe = wm[mask], scaled[mask] // 100
            self.assertEqual(pe.size, 1388 if uniform else 732)
            f = step[mask] / 100 if uniform else 0
            b = 0 if uniform else step[mask] / 100
            for offset in (-1e-8, -1e-12, 0.0, 1e-12, 1e-8):
                with self.subTest(uniform=uniform, offset=offset):
                    rain = np.maximum(0, pe + offset)
                    z = evaluate(rain, wm, b, f)
                    np.testing.assert_array_equal(z["saturated_fraction"] == 1, rain >= pe)
                    np.testing.assert_allclose(z["residual"], 0, atol=1e-12)
                    if uniform:
                        np.testing.assert_array_equal(z["runoff"], z["uniform_runoff"])
                        np.testing.assert_array_equal(z["runoff"] > 0, rain > pe)
                    if offset == 0:
                        np.testing.assert_array_equal(z["final_storage"], wm)
                        np.testing.assert_array_equal(z["runoff"], 0 if uniform else pe - wm)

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

    def test_trace_rain(self):
        # 干燥初始条件下，式 (13) 的首个非零项为 b·PE²/(2M)。
        pe = np.array([1e-12, 1e-15, 1e-18])
        dry = evaluate(pe, 110, 0.3, 0)
        np.testing.assert_allclose(dry["runoff"], 0.3 * pe**2 / (2 * 143), rtol=1e-13, atol=0)
        np.testing.assert_allclose(dry["saturated_fraction"], 0.3 * pe / 143, rtol=1e-13, atol=0)
        for b in (0.0, 0.3):
            full = evaluate(pe, 110, b, 1)
            np.testing.assert_array_equal(full["runoff"], pe)
            np.testing.assert_array_equal(full["gain"], 0)
            np.testing.assert_array_equal(full["coefficient"], 1)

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
