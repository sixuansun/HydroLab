"""统计页的阈值、精度、排序及实验状态回归。"""
import json
import unittest
from unittest.mock import patch

import numpy as np
from streamlit.testing.v1 import AppTest

from hydrolab.stat_pages import THRESHOLD_TOLERANCE_MM, count_exceedances


def _html(app):
    return " ".join(item.proto.body for item in app.get("html"))


def _ranges(app, key, pe, wm, b, f):
    for label, values in zip(("pe", "wm", "b", "f"), (pe, wm, b, f)):
        app.slider(key=f"{key}_{label}").set_range(*values)


class StatisticsTests(unittest.TestCase):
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

    def test_saturated_constant_and_threshold_config(self):
        app = self.custom("mc")
        # 对任意 b，R = 82 - 160 × (1 - 0.8) = 50，浮点结果略大于 50。
        _ranges(app, "mc", (82, 82), (160, 160), (0.1, 0.3), (80, 80))
        with patch("hydrolab.stat_pages.st.download_button") as download:
            app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("plotly_chart"))
        self.assertIn("50.00 mm", app.info[0].value)
        self.assertIn("<b>0.00%</b>", _html(app))
        config = next(json.loads(c.args[1]) for c in download.call_args_list
                      if c.kwargs.get("key") == "json_monte_carlo")
        self.assertEqual(config["exceedance_count"], 0)
        self.assertEqual(config["threshold_tolerance_mm"], THRESHOLD_TOLERANCE_MM)
        self.assertIn("threshold_tolerance_mm", config["exceedance"])
        app.number_input(key="mc_threshold").set_value(49.9).run()
        self.assertIn("<b>100.00%</b>", _html(app))
        app.slider(key="mc_pe").set_range(0, 0).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.get("plotly_chart"))
        self.assertIn("0.00 mm", app.info[0].value)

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
