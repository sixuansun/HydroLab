"""独立的解析基准、取值范围与可复现实验测试。"""

from itertools import combinations
import unittest

import numpy as np
import pandas as pd

from hydrolab.experiments import (
    DEFAULT_BOUNDS,
    DRY_BOUNDS,
    WET_BOUNDS,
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
    def test_boundary_endpoints_between_grid_samples(self):
        from hydrolab.plots import grid

        # 粗网格中，两条曲线与 f=0 的交点都落在采样点之间。
        frame = response_grid({"wm": 110, "b": .3}, "pe", "f", [0, 80, 160], [0, .5, 1])
        for surface in (False, True):
            _, uniform, full = grid(frame, "pe", "f", "delta_runoff", surface).data
            np.testing.assert_allclose([uniform.x[-1], full.x[-1]], [110, 143])
            np.testing.assert_allclose([uniform.y[-1], full.y[-1]], 0, atol=1e-12)
            if surface:
                np.testing.assert_allclose(full.z, 0, atol=1e-12)

        # 只有最后一个 b 采样点在范围内，仍应画出从 b=0.2 开始的短线。
        frame = response_grid({"pe": 120, "wm": 100}, "b", "f", [0, .1, .3], [0, 1])
        _, full = grid(frame, "b", "f", "runoff").data
        np.testing.assert_allclose(full.x, [.2, .3])
        self.assertAlmostEqual(full.y[0], 0)

    def test_runoff_difference_and_saturation_lines(self):
        from hydrolab.plots import grid

        for axis, fixed, values in (
            ("pe", {"wm": 110, "b": .3}, [40, 80, 110, 160]),
            ("b", {"wm": 110, "pe": 80}, [0, .3, .6, .9]),
        ):
            df = response_grid(fixed, axis, "f", values, [0, .2, .55, 1])
            np.testing.assert_allclose(df.delta_runoff, df.runoff - df.uniform_runoff)
            np.testing.assert_array_equal(df.delta_runoff[df.saturated_fraction == 1], 0)
            for surface in (False, True):
                with self.subTest(axis=axis, surface=surface):
                    fig = grid(df, axis, "f", "delta_runoff", surface)
                    _, uniform, full = fig.data
                    self.assertAlmostEqual(uniform.y[1], (1-80/110)*100)
                    self.assertAlmostEqual(full.y[1], 53.00191803)
                    if surface:
                        self.assertAlmostEqual(uniform.z[1], 15.664891295)
                        np.testing.assert_allclose(full.z, 0, atol=1e-10)
        same = response_grid({"wm": 110, "b": 0}, "pe", "f", [0, 50, 80], [0, 1])
        self.assertEqual(len(grid(same, "pe", "f", "runoff").data), 2)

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

        samples = monte_carlo(DEFAULT_BOUNDS)
        for metric, response in (("runoff", r), ("coefficient", r / pe)):
            with self.subTest(metric=metric):
                mean = average(response)
                centered = response - mean
                variance = average(centered**2)

                def share(*dims):
                    # 对其余维度积分，得 Var(E[Y | X_dims])/Var(Y)。
                    conditional = np.moveaxis(centered, dims, range(len(dims)))
                    while conditional.ndim > len(dims):
                        conditional = conditional @ weights
                    return average(conditional**2) / variance

                first = [share(i) for i in range(4)]
                total = [1 - share(*sorted(set(range(4)) - {i})) for i in range(4)]
                second = [share(i, j) - first[i] - first[j] for i, j in combinations(range(4), 2)]
                out, pairs = sobol_indices(DEFAULT_BOUNDS, metric=metric, second_order=True)
                np.testing.assert_allclose(out.S1, first, atol=.02)
                np.testing.assert_allclose(out.ST, total, atol=.02)
                np.testing.assert_allclose(pairs.S2, second, atol=.02)
                self.assertEqual(list(zip(pairs.parameter1, pairs.parameter2)),
                                 list(combinations(DEFAULT_BOUNDS, 2)))
                self.assertTrue((pairs.S2_conf > 0).all())
                self.assertAlmostEqual(samples[metric].mean(), mean,
                                       delta=4 * np.sqrt(variance / len(samples)))

    def test_interactions_exclude_fixed_inputs(self):
        # R = 200 − WM(1−f)，WM、f、二者交互的方差比为 3:27:1。
        bounds = {"pe": (200, 200), "wm": (10, 20), "b": (0, 0), "f": (0, 1)}
        depth, pairs = sobol_indices(bounds, second_order=True)
        self.assertEqual(list(zip(pairs.parameter1, pairs.parameter2)), [("wm", "f")])
        self.assertAlmostEqual(pairs.S2.iloc[0], 1/31, delta=.005)
        np.testing.assert_allclose(depth.S1, [0, 3/31, 0, 27/31], atol=.005)
        # 固定正净雨时，R/PE 仅改变尺度，指数与置信半宽不变。
        coef, coef_pairs = sobol_indices(bounds, metric="coefficient", second_order=True)
        pd.testing.assert_frame_equal(coef, depth)
        pd.testing.assert_frame_equal(coef_pairs, pairs)

    def test_dry_and_wet_designs(self):
        self.assertEqual(DRY_BOUNDS, {**DEFAULT_BOUNDS, "f": (.1, .4)})
        self.assertEqual(WET_BOUNDS, {**DEFAULT_BOUNDS, "f": (.6, .9)})
        dry, wet = [sobol_indices(bounds).set_index("parameter") for bounds in (DRY_BOUNDS, WET_BOUNDS)]
        self.assertGreater(dry.loc["b", "ST"], wet.loc["b", "ST"])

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
        main, pairs = sobol_indices(bounds, n=32, second_order=True)
        pd.testing.assert_frame_equal(out, main)
        self.assertTrue(pairs.empty)
        self.assertEqual(pairs.columns.tolist(), ["parameter1", "parameter2", "S2", "S2_conf"])

    def test_undefined_coefficient_and_invalid_options(self):
        with self.assertRaisesRegex(ValueError, "未定义"):
            sobol_indices({**DEFAULT_BOUNDS, "pe": (0, 0)}, metric="coefficient")
        with self.assertRaisesRegex(ValueError, "方差"):
            sobol_indices({**DEFAULT_BOUNDS, "f": (1, 1)}, metric="coefficient")
        with self.assertRaises(ValueError):
            sobol_indices(DEFAULT_BOUNDS, metric="invalid")
        with self.assertRaises(ValueError):
            sobol_indices(DEFAULT_BOUNDS, second_order="false")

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
        with self.assertRaisesRegex(ValueError, "5 次未检测"):
            sobol_indices(bounds, second_order=True)
        # 增大 N 后不应再阻断有效的估计。
        recovered = sobol_indices(bounds, n=8192, seed=2026)
        self.assertTrue(np.isfinite(recovered["ST_conf"]).all())
        self.assertLess(recovered.ST_conf.max(), 2)


if __name__ == "__main__":
    unittest.main()
