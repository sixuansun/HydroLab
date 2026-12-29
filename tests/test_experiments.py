"""独立的解析基准、取值范围与可复现实验测试。"""

import unittest

import numpy as np
import pandas as pd

from hydrolab.experiments import (
    DEFAULT_BOUNDS,
    monte_carlo,
    response_grid,
    sobol_indices,
)
from hydrolab.model import runoff


class SamplingTests(unittest.TestCase):
    def test_bounds_and_sampling_arguments(self):
        for fn in (monte_carlo, sobol_indices):
            for invalid in (
                {"wm": (0, 100)}, {"pe": (-1, 1)}, {"f": (0, 2)},
                {"b": (0.3, 0.2)}, {"b": (-0.1, 1)}, {"pe": (5,)},
                {"wm": (0.1, np.inf)}, {"f": (np.nan, 0.2)}, {"invalid": (0, 1)},
            ):
                with self.subTest(fn=fn.__name__, bounds=invalid):
                    with self.assertRaises(ValueError):
                        fn({**DEFAULT_BOUNDS, **invalid})
            with self.assertRaises(ValueError):
                fn({"pe": (1, 2)})
            for n, seed in [(0, 1), (2.5, 3), (4, -1), (4, 0.5)]:
                with self.assertRaises(ValueError):
                    fn(DEFAULT_BOUNDS, n, seed)
        with self.assertRaises(ValueError):
            sobol_indices(DEFAULT_BOUNDS, n=500)

    def test_monte_carlo_replay_and_balance(self):
        df = monte_carlo(DEFAULT_BOUNDS, n=2048, seed=0)
        self.assertEqual(len(df), 2048)
        reverse = dict(reversed(list(DEFAULT_BOUNDS.items())))
        pd.testing.assert_frame_equal(df, monte_carlo(reverse, 2048, 0))
        self.assertFalse(df.equals(monte_carlo(DEFAULT_BOUNDS, 2048, 1)))
        for k, (lo, hi) in DEFAULT_BOUNDS.items():
            self.assertTrue(df[k].between(lo, hi).all())
        np.testing.assert_allclose(df.runoff + df.gain, df.pe)
        np.testing.assert_allclose(df.coefficient, df.runoff / df.pe)

    def test_fixed_no_rain(self):
        fixed = {"pe": (0, 0), "wm": (90, 90), "b": (0, 0), "f": (1, 1)}
        df = monte_carlo(fixed, 3)
        self.assertTrue(df.coefficient.isna().all())
        self.assertTrue((df.runoff == 0).all())
        with self.assertRaisesRegex(ValueError, "方差"):
            sobol_indices(fixed)


class ResponseTests(unittest.TestCase):
    def test_grid_order_and_threshold(self):
        # 在 b=0 且 wm=100 mm 时，两个情景分别最多还能蓄水 100、25 mm。
        params = {"pe": 1, "f": 0.5, "wm": 100, "b": 0}
        df = response_grid(params, "pe", "f", [10, 50, 110], [0, 0.75])
        np.testing.assert_array_equal(df.pe, [10, 50, 110, 10, 50, 110])
        np.testing.assert_array_equal(df.f, [0, 0, 0, 0.75, 0.75, 0.75])
        np.testing.assert_allclose(df.runoff, [0, 0, 10, 0, 25, 85])
        np.testing.assert_allclose(df.gain, [10, 50, 100, 10, 25, 25])
        np.testing.assert_allclose(df.residual, 0, atol=1e-12)
        self.assertEqual(params["pe"], 1)

    def test_grid_independent_axis_pair(self):
        params = {"pe": 80, "f": 0.2}
        grid = response_grid(params, "wm", "b", [110, 120], [0, 0.3])
        self.assertAlmostEqual(grid.runoff.iloc[2], 13.3002341483, places=8)
        for row in grid.itertuples():
            self.assertAlmostEqual(row.runoff, float(runoff(80, row.wm, row.b, 0.2)))

    def test_grid_errors(self):
        for x, y, u, v in (
            ("pe", "pe", [1], [1]), ("pe", "invalid", [1], [1]),
            ("pe", "f", [], [0.5]), ("pe", "f", [10], [70]),
            ("pe", "f", [[10, 20]], [0.5]),
        ):
            with self.assertRaises(ValueError):
                response_grid({"wm": 120, "b": 0.3}, x, y, u, v)


class SobolTests(unittest.TestCase):
    def test_default_experiment_against_quadrature(self):
        # 对默认 4 维均匀分布逐维做 14 点高斯–勒让德求积。
        # 使用课件式 (13) 直接计算，不调用模型、抽样器或敏感性算法。
        nodes, weights = np.polynomial.legendre.leggauss(14)
        weights = weights / 2
        axes = [
            (lo + hi) / 2 + (hi - lo) / 2 * nodes
            for lo, hi in DEFAULT_BOUNDS.values()
        ]
        pe, wm, b, f = np.ix_(*axes)
        remainder = (1 - f)**(1 / (1 + b)) - pe / ((1 + b) * wm)
        r = pe + wm * (np.maximum(0, remainder)**(1 + b) - (1 - f))

        def average(array):
            while array.ndim:
                array = array @ weights
            return array

        mean = average(r)
        centered = r - mean
        variance = average(centered**2)
        reference = []
        for i in range(4):
            # S1 = Var(E[R | Xi])/Var(R)，ST = 1 - Var(E[R | X_-i])/Var(R)。
            given_i = np.moveaxis(centered, i, 0) @ weights @ weights @ weights
            given_others = np.moveaxis(centered, i, -1) @ weights
            reference.append([
                average(given_i**2) / variance,
                1 - average(given_others**2) / variance,
            ])
        out = sobol_indices(DEFAULT_BOUNDS)
        np.testing.assert_allclose(out[["S1", "ST"]], reference, atol=0.02)
        mc = monte_carlo(DEFAULT_BOUNDS).runoff
        self.assertAlmostEqual(mc.mean(), mean, delta=4 * np.sqrt(variance / len(mc)))

    def test_linear_analytic_variance_shares(self):
        # 全部样本的容量均被填满，R = PE - WM/2。两项的方差比为 16:1。
        bounds = {"pe": (200, 300), "wm": (50, 100), "b": (0, 0), "f": (0.5, 0.5)}
        out = sobol_indices(bounds, n=1024, seed=0)
        self.assertEqual(out.parameter.tolist(), ["pe", "wm", "b", "f"])
        for field in ("S1", "ST"):
            np.testing.assert_allclose(out[field], [16/17, 1/17, 0, 0], atol=0.01)
        np.testing.assert_array_equal(out.iloc[2:, 1:].to_numpy(), 0)
        self.assertTrue((out[["S1_conf", "ST_conf"]] >= 0).all().all())
        pd.testing.assert_frame_equal(out, sobol_indices(bounds, n=1024, seed=0))

    def test_single_factor(self):
        bounds = {"pe": (0, 150), "wm": (100, 100), "b": (0, 0), "f": (1, 1)}
        out = sobol_indices(bounds, n=32)
        np.testing.assert_array_equal(out.S1, [1, 0, 0, 0])
        np.testing.assert_array_equal(out.ST, out.S1)
        np.testing.assert_array_equal(out[["S1_conf", "ST_conf"]].to_numpy(), 0)

    def test_constant_response_with_varying_parameters(self):
        # 即使有三个变化的输入，无净雨时 R 也不会变化。
        with self.assertRaisesRegex(ValueError, "方差"):
            sobol_indices({**DEFAULT_BOUNDS, "pe": (0, 0)}, n=32)
        # 超出全流域蓄满门槛后，产流量不再依赖参数 b。
        with self.assertRaisesRegex(ValueError, "方差"):
            sobol_indices(
                {"pe": (150, 150), "wm": (60, 60), "b": (0, 1), "f": (0, 0)},
                n=32,
            )

    def test_sparse_response_does_not_report_spurious_confidence(self):
        # 在 PE 刚刚可能超过 WM 的狭小区域才有产流，部分重抽样全为零。
        bounds = {"pe": (0, 105), "wm": (100, 200), "b": (0, 0), "f": (0, 0)}
        for upper in (104, 105, 106):
            with self.subTest(upper=upper), self.assertRaisesRegex(ValueError, "重抽样"):
                sobol_indices({**bounds, "pe": (0, upper)}, n=1024, seed=2026)
        # 增大 N 后不应再阻断有效的估计。
        recovered = sobol_indices(bounds, n=8192, seed=2026)
        self.assertTrue(np.isfinite(recovered["ST_conf"]).all())
        self.assertLess(recovered.ST_conf.max(), 2)


if __name__ == "__main__":
    unittest.main()
