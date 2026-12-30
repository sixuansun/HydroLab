"""统计页的阈值、精度、排序及实验状态回归。"""
from base64 import b64decode
from io import BytesIO
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from hydrolab.experiments import PRESETS, monte_carlo, sobol_indices
from hydrolab.plots import SHORT, distribution
from hydrolab.stat_pages import THRESHOLD_TOLERANCE_MM, count_exceedances


def _html(app):
    return " ".join(item.proto.body for item in app.get("html"))


def _values(array):
    # 缓存命中时，Plotly 已将数值数组编码为二进制。
    if isinstance(array, dict):
        return np.frombuffer(b64decode(array["bdata"]), dtype=array["dtype"])
    return array


def _ranges(app, key, pe, wm, b, f):
    for label, values in zip(("pe", "wm", "b", "f"), (pe, wm, b, f)):
        app.slider(key=f"{key}_{label}").set_range(*values)


class StatisticsTests(unittest.TestCase):
    def exports(self, app):
        with patch("streamlit.download_button") as download:
            app.run()
        self.assertFalse(app.exception)
        files = {}
        for call in download.call_args_list:
            key, data = call.kwargs["key"], call.args[1]()
            files[key] = json.loads(data) if key.startswith("json_") else pd.read_csv(BytesIO(data))
        return files

    def custom(self, *keys):
        funcs = {"sa": "sensitivity", "mc": "uncertainty"}
        code = "from hydrolab import stat_pages\n" + "\n".join(
            f"stat_pages.{funcs[k]}()" for k in keys
        )
        app = AppTest.from_string(code, default_timeout=35).run()
        self.assertFalse(app.exception)
        for key in keys:
            app.radio(key=key + "_design").set_value("自定义范围")
        app.run()
        self.assertFalse(app.exception)
        return app

    def test_strict_exceedance_with_roundoff(self):
        values = [49., 50., np.nextafter(50., 51.), 50. + 1e-9, 51.]
        self.assertEqual(count_exceedances(values, 50.), 2)
        self.assertEqual(count_exceedances([0., THRESHOLD_TOLERANCE_MM, 1e-8], 0.), 1)

    def test_threshold_round_trip_and_export(self):
        app = self.custom("mc")
        _ranges(app, "mc", (120, 120), (160, 160), (.6, .6), (90, 90))
        for label, count in [("104", 0), ("103.9999999", 5000), ("104", 0),
                             ("103.99999999999899", 5000)]:
            with self.subTest(threshold=label):
                app.number_input(key="mc_threshold").set_value(float(label))
                config = self.exports(app)["json_monte_carlo"]
                field = app.number_input(key="mc_threshold")
                self.assertEqual(float(field.proto.format % field.value), float(label))
                self.assertIn(f"<b>{count:,}</b> 次产流深大于 {label} mm", _html(app))
                self.assertEqual(config["threshold_mm"], float(label))
                self.assertEqual(config["exceedance_count"], count)

    def test_histogram_label_matches_threshold(self):
        app = self.custom("mc")
        app.radio(key="mc_design").set_value("四项均变化")
        app.number_input(key="mc_threshold").set_value(50.123456).run()
        self.assertFalse(app.exception)
        layout = json.loads(app.get("plotly_chart")[0].proto.spec)["layout"]
        self.assertEqual(layout["shapes"][0]["x0"], 50.123456)
        self.assertEqual(layout["annotations"][0]["text"], "阈值 50.123456 mm")
        self.assertIn("<b>922</b> 次产流深大于 50.123456 mm", _html(app))
        self.assertIn("<b>18.44%</b>", _html(app))

    def test_saturated_constant_and_threshold_config(self):
        app = self.custom("mc")
        # 对任意 b，R = 82 - 160 × (1 - 0.8) = 50，浮点结果略大于 50。
        _ranges(app, "mc", (82, 82), (160, 160), (0.1, 0.3), (80, 80))
        config = self.exports(app)["json_monte_carlo"]
        self.assertFalse(app.get("plotly_chart"))
        self.assertIn("50.00 mm", app.info[0].value)
        self.assertIn("<b>0.00%</b>", _html(app))
        self.assertEqual(config["exceedance_count"], 0)
        self.assertEqual(config["threshold_tolerance_mm"], THRESHOLD_TOLERANCE_MM)
        self.assertIn("threshold_tolerance_mm", config["exceedance"])
        app.number_input(key="mc_threshold").set_value(49.9).run()
        self.assertIn("<b>100.00%</b>", _html(app))
        app.slider(key="mc_pe").set_range(0, 0).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("plotly_chart"))
        self.assertIn("0.00 mm", app.info[0].value)

    def test_dry_wet_comparison_and_reset(self):
        app = self.custom("mc")
        app.radio(key="mc_design").set_value("雨前偏干").run()
        app.selectbox(key="mc_compare").select("雨前偏湿")
        with patch("streamlit.plotly_chart") as chart:
            files = self.exports(app)
        first, second = chart.call_args.args[0].data
        np.testing.assert_array_equal(_values(first.customdata), _values(second.customdata))
        np.testing.assert_allclose([sum(_values(first.y)), sum(_values(second.y))], [100, 100])
        config = files["json_monte_carlo"]
        ref = config["comparison"]
        dry, wet = files["csv_monte_carlo"], files["csv_monte_carlo_reference"]
        self.assertEqual(ref["name"], "雨前偏湿")
        self.assertEqual(app.dataframe[0].value["全域蓄满"].tolist(), ["7.94%", "63.26%"])
        pd.testing.assert_frame_equal(dry[["pe", "wm", "b"]], wet[["pe", "wm", "b"]])
        for data, meta, limits, full in [(dry, config, [.1, .4], 397), (wet, ref, [.6, .9], 3163)]:
            self.assertEqual(len(data), config["n"])
            self.assertEqual(meta["bounds"]["f"], limits)
            self.assertTrue(data.f.between(*limits).all())
            self.assertEqual(meta["full_saturation_count"], full)
            self.assertAlmostEqual(meta["runoff_mean_mm"], data.runoff.mean())
            self.assertEqual(meta["exceedance_count"], count_exceedances(data.runoff, config["threshold_mm"]))
        app.radio(key="mc_design").set_value("雨前偏湿")
        files = self.exports(app)
        self.assertEqual(app.selectbox(key="mc_compare").value, "不对比")
        self.assertNotIn("csv_monte_carlo_reference", files)
        self.assertNotIn("comparison", files["json_monte_carlo"])

    def test_zero_rain_and_initially_full(self):
        app = self.custom("mc")
        _ranges(app, "mc", (0, 0), (80, 160), (.1, .6), (100, 100))
        files = self.exports(app)
        config = files["json_monte_carlo"]
        self.assertTrue(files["csv_monte_carlo"].coefficient.isna().all())
        self.assertEqual(config["full_saturation_count"], config["n"])
        self.assertEqual(config["zero_runoff_count"], config["n"])
        self.assertIn("全域蓄满 5,000 次（100.00%），不产流 5,000 次（100.00%）", _html(app))

    def test_threshold_reuses_samples_quantiles_and_bins(self):
        app = self.custom("mc")
        app.radio(key="mc_design").set_value("雨前偏干").run()
        app.selectbox(key="mc_compare").select("雨前偏湿")
        app.number_input(key="mc_n").set_value(1234)
        before = self.exports(app)
        with (patch("hydrolab.stat_pages.monte_carlo", side_effect=AssertionError),
              patch("hydrolab.stat_pages.summarize_samples", side_effect=AssertionError),
              patch("hydrolab.stat_pages.distribution", side_effect=AssertionError)):
            app.number_input(key="mc_threshold").set_value(10.)
            after = self.exports(app)
        layout = json.loads(app.get("plotly_chart")[0].proto.spec)["layout"]
        self.assertEqual([shape["x0"] for shape in layout["shapes"]], [10.])
        config = after["json_monte_carlo"]
        for key, meta in [("csv_monte_carlo", config), ("csv_monte_carlo_reference", config["comparison"])]:
            pd.testing.assert_frame_equal(before[key], after[key])
            self.assertEqual(meta["exceedance_count"], count_exceedances(after[key].runoff, 10.))

    def test_cumulative_frequencies_and_monte_carlo_convergence(self):
        line = distribution(np.array([0., 0., 1., 3.]), cumulative=True).data[0]
        self.assertEqual(line.line.shape, "hv")
        np.testing.assert_array_equal(line.x[1:-1], [0., 1., 3.])
        np.testing.assert_array_equal(line.y, [0., 50., 75., 100., 100.])
        app = self.custom("mc")
        app.radio(key="mc_design").set_value("雨前偏干").run()
        app.selectbox(key="mc_compare").select("雨前偏湿")
        app.number_input(key="mc_n").set_value(100)
        app.radio(key="mc_plot").set_value("经验累积分布")
        with patch("streamlit.plotly_chart") as chart:
            files = self.exports(app)
        self.assertNotIn("csv_monte_carlo_convergence", files)
        traces = chart.call_args.args[0].data
        for trace, key in zip(traces, ("csv_monte_carlo", "csv_monte_carlo_reference"), strict=True):
            np.testing.assert_allclose(_values(trace.x)[1:-1], np.sort(files[key].runoff))
            np.testing.assert_allclose(_values(trace.y)[1:-1], np.arange(1, 101))
        app.button(key="mc_convergence").click()
        checks = self.exports(app)["csv_monte_carlo_convergence"]
        self.assertEqual(len(checks), 12)
        self.assertEqual(set(checks.seed), {2026, 2027, 2028})
        self.assertEqual(set(checks.n), {100, 200})
        for row in checks.itertuples():
            data = monte_carlo(PRESETS[row.scenario], row.n, row.seed)
            np.testing.assert_allclose([row.P05, row.P50, row.P95], np.quantile(data.runoff, [.05, .5, .95]))
            self.assertAlmostEqual(row.exceedance_rate, count_exceedances(data.runoff, 50.) / row.n)
        app.number_input(key="mc_threshold").set_value(20.)
        self.assertNotIn("csv_monte_carlo_convergence", self.exports(app))

    def test_sobol_dry_wet_heatmap_and_convergence(self):
        app = self.custom("sa")
        app.radio(key="sa_design").set_value("固定净雨 80 mm")
        app.selectbox(key="sa_n").select(256)
        app.selectbox(key="sa_metric").select("coefficient")
        app.checkbox(key="sa_second").check()
        app.toggle(key="sa_compare").set_value(True)
        app.number_input(key="sa_seed").set_value(2147483647)
        app.button(key="sa_convergence").click()
        with patch("streamlit.plotly_chart") as chart:
            files = self.exports(app)
        figures = {call.kwargs["key"]: call.args[0] for call in chart.call_args_list}
        heat = figures["sobol_pairs"].data[0]
        self.assertNotIn(SHORT["pe"], heat.x)
        self.assertTrue(np.isnan(heat.z.diagonal()).all())
        for row in files["csv_sobol_pairs"].itertuples():
            i, j = heat.y.index(SHORT[row.parameter1]), heat.x.index(SHORT[row.parameter2])
            self.assertAlmostEqual(heat.z[i, j], row.S2)
            self.assertAlmostEqual(heat.customdata[j, i], row.S2_conf)
            self.assertEqual("*" in heat.text[i, j], abs(row.S2) <= row.S2_conf)
        self.assertEqual(figures["sobol_dry"].layout.xaxis.range, figures["sobol_wet"].layout.xaxis.range)
        comparison = files["csv_sobol_dry_wet"]
        for key, name in (("sobol_dry", "雨前偏干"), ("sobol_wet", "雨前偏湿")):
            frame, _ = sobol_indices(PRESETS[name], 256, 2147483647, "coefficient", True)
            for trace, effect in zip(figures[key].data, ("S1", "ST"), strict=True):
                np.testing.assert_allclose(trace.x, frame[effect])
                np.testing.assert_allclose(trace.error_x.array, frame[effect + "_conf"])
                np.testing.assert_allclose(comparison.loc[comparison.scenario == name, effect], frame[effect])
        for key in ("csv_sobol", "csv_sobol_pairs"):
            checks = files[key + "_convergence"]
            self.assertEqual(set(checks.seed), {2147483647, 0, 1})
            self.assertEqual(set(checks.n), {256, 512})
            self.assertEqual(len(checks), 6 * len(files[key]))
            current = checks[(checks.n == 256) & (checks.seed == 2147483647)]
            pd.testing.assert_frame_equal(current[files[key].columns].reset_index(drop=True), files[key])

    def test_metric_and_second_order_exports(self):
        app = self.custom("sa")
        app.checkbox(key="sa_second").check()
        for design, metric, leader, size, calls in [
            ("四项均变化", "runoff", "pe", 6, 10240),
            ("四项均变化", "coefficient", "f", 6, 10240),
            ("固定净雨 80 mm", "coefficient", "f", 3, 8192),
        ]:
            with self.subTest(design=design, metric=metric):
                app.radio(key="sa_design").set_value(design)
                app.selectbox(key="sa_metric").select(metric)
                files = self.exports(app)
                main, pairs, config = files["csv_sobol"], files["csv_sobol_pairs"], files["json_sobol"]
                self.assertEqual(main.loc[main.ST.idxmax(), "parameter"], leader)
                self.assertEqual(config["response"], metric)
                self.assertTrue(config["second_order"])
                self.assertEqual(config["evaluations"], calls)
                self.assertEqual(len(pairs), size)
                np.testing.assert_allclose(app.dataframe[1].value.iloc[:, 2:], pairs[["S2", "S2_conf"]])
                if size == 3:
                    self.assertFalse(pairs.isin(["pe"]).any().any())

    def test_second_order_requires_two_inputs(self):
        app = self.custom("sa")
        app.checkbox(key="sa_second").check().run()
        _ranges(app, "sa", (20, 120), (110, 110), (.3, .3), (55, 55))
        files = self.exports(app)
        self.assertFalse(app.checkbox)
        self.assertNotIn("csv_sobol_pairs", files)
        self.assertFalse(files["json_sobol"]["second_order"])
        self.assertEqual(files["json_sobol"]["evaluations"], 3072)
        self.assertEqual(files["json_sobol"]["bootstrap_resamples"], 0)
        app.slider(key="sa_pe").set_range(80, 80).run()
        self.assertFalse(app.checkbox)
        self.assertIn("均已固定", app.info[0].value)
        app.slider(key="sa_pe").set_range(0, 0)
        app.slider(key="sa_f").set_range(10, 90)
        app.selectbox(key="sa_metric").select("coefficient")
        self.assertFalse(self.exports(app))
        self.assertIn("未定义", app.info[0].value)
        self.assertTrue(any("计划计算" in c.value for c in app.caption))

    def test_tiny_positive_values_keep_significant_digits(self):
        app = self.custom("mc")
        _ranges(app, "mc", (1, 1), (300, 300), (0.01, 0.02), (0, 0))
        app.number_input(key="mc_threshold").set_value(0.).run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("plotly_chart")), 1)
        self.assertEqual(_html(app).count("e-05<small>mm"), 4)
        self.assertIn("<b>100.00%</b>", _html(app))
        values = app.dataframe[0].value["产流 (mm)"].astype(float)
        self.assertTrue(values.between(1e-5, 4e-5).all())

    def test_rare_exceedance_is_not_shown_as_zero(self):
        app = self.custom("mc")
        _ranges(app, "mc", (0, 101), (100, 300), (0., 0.), (0, 0))
        app.number_input(key="mc_n").set_value(100000)
        app.number_input(key="mc_threshold").set_value(0.)
        with patch("hydrolab.stat_pages._exports"):
            app.run()
        self.assertFalse(app.exception)
        self.assertIn("<b>0.003%</b>", _html(app))

    def test_tied_effects_and_single_input(self):
        app = self.custom("sa")
        # R = PE - WM，两个独立均匀输入的区间等宽，各解释一半方差。
        _ranges(app, "sa", (100, 150), (50, 100), (0., 0.), (0, 0))
        for seed in (2026, 1024):
            app.number_input(key="sa_seed").set_value(seed).run()
            self.assertFalse(app.exception)
            self.assertIn("置信区间重叠", _html(app))
            self.assertNotIn("估计最高", _html(app))
        app.slider(key="sa_wm").set_range(50, 50).run()
        self.assertIn("产流方差全部来自这一项", _html(app))
        app.slider(key="sa_pe").set_range(100, 100).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("方差" in m.value for m in app.info))

    def test_preset_roundtrip_preserves_separate_ranges(self):
        app = self.custom("sa", "mc")
        _ranges(app, "sa", (27, 102), (76, 183), (0.2, 0.2), (40, 88))
        _ranges(app, "mc", (41, 87), (60, 170), (0.1, 0.5), (35, 35))
        app.run()
        original = {s.key: s.value for s in app.slider}
        self.assertEqual(len(original), 8)
        app.radio(key="sa_design").set_value("固定净雨 80 mm")
        app.radio(key="mc_design").set_value("四项均变化").run()
        self.assertFalse(app.slider)
        app.radio(key="sa_design").set_value("自定义范围")
        app.radio(key="mc_design").set_value("自定义范围").run()
        self.assertFalse(app.exception)
        self.assertEqual({s.key: s.value for s in app.slider}, original)


if __name__ == "__main__":
    unittest.main()
