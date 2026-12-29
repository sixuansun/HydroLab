"""端到端组件回归，覆盖实验间独立状态与边界输入。"""
import csv
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from hydrolab.reproduce import reproduce

APP = Path(__file__).resolve().parents[1] / "app.py"


class AppTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(APP), default_timeout=35).run()
        self.assertFalse(self.app.exception)

    def test_dashboard_and_presets(self):
        app = self.app
        self.assertEqual([x.label for x in app.tabs],
                         ["产流模拟","参数响应","敏感性分析","不确定性分析","批量实验","研究方法"])
        self.assertEqual(len(app.get("plotly_chart")), 4)
        self.assertEqual(len(app.get("download_button")), 8)
        next(b for b in app.button if b.label=="偏干").click().run()
        self.assertEqual(app.slider(key="case_f").value, 20)
        self.assertEqual(app.slider(key="case_pe").value, 80)
        app.slider(key="case_pe").set_value(0).run()
        self.assertFalse(app.exception)
        next(b for b in app.button if b.label=="恢复默认参数").click().run()
        self.assertEqual(app.slider(key="case_f").value, 55)
        self.assertEqual(app.slider(key="case_pe").value, 80)
        self.assertFalse(app.exception)

    def test_design_and_surface(self):
        app = self.app
        app.radio(key="sa_design").set_value("固定净雨 80 mm")
        app.radio(key="mc_design").set_value("固定净雨 80 mm")
        next(r for r in app.radio if r.label=="图形").set_value("三维曲面")
        app.run()
        self.assertFalse(app.exception)
        self.assertAlmostEqual(app.dataframe[0].value.iloc[3, 1], 0.9033, places=4)
        self.assertTrue((app.dataframe[1].value.iloc[:,0]==80).all())
        self.assertEqual(len(app.dataframe[2].value), 8)
        app.radio(key="sa_design").set_value("自定义范围").run()
        app.slider(key="sa_pe").set_range(0,0).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("方差" in item.value for item in app.info))

    def test_grid_preserves_inputs_when_axes_change(self):
        app = self.app
        app.slider(key="grid_wm").set_value(173).run()
        app.selectbox[0].select(("pe", "wm")).run()
        app.selectbox[0].select(("pe", "f")).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.slider(key="grid_wm").value, 173)
        self.assertEqual(app.slider(key="case_wm").value, 110)

    def test_at_capacity_and_tiny_runoff(self):
        app = self.app
        for key, value in dict(pe=58, wm=100, b=0., f=42).items():
            app.slider(key="case_" + key).set_value(value)
        app.run()
        self.assertFalse(app.exception)
        html = "".join(e.proto.body for e in app.get("html"))
        self.assertIn("全流域蓄满", html)
        self.assertNotIn("0.0%</b> 的流域面积", html)
        for key, value in dict(pe=1, wm=250, b=.01, f=0).items():
            app.slider(key="case_" + key).set_value(value)
        app.run()
        self.assertFalse(app.exception)
        html = "".join(e.proto.body for e in app.get("html"))
        self.assertIn("1.98e-05", html)
        self.assertNotIn("对照的产流量相同", html)

    def test_rounded_boundary_is_not_a_reachable_slider_value(self):
        app = self.app
        app.slider(key="case_f").set_value(53).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("至少为 54%" in c.value for c in app.caption))
        self.assertTrue(any("的流域面积达到蓄满" in e.proto.body for e in app.get("html")))
        app.slider(key="case_f").set_value(54).run()
        self.assertTrue(any("已使全流域蓄满" in e.proto.body for e in app.get("html")))

    def test_downloads_match_screen_and_reproduction(self):
        app = self.app
        for key, value in dict(pe=58, wm=100, b=0., f=42).items():
            app.slider(key="case_" + key).set_value(value)
        with patch("streamlit.download_button") as download:
            app.run()
        self.assertFalse(app.exception)
        files = {c.kwargs["key"]: c.args[1] for c in download.call_args_list}
        case = next(csv.DictReader(io.StringIO(files["csv_case"].decode("utf-8-sig"))))
        self.assertEqual(float(case["saturated_fraction"]), 1)
        self.assertEqual(float(case["runoff"]), 0)
        with tempfile.TemporaryDirectory() as d:
            reproduce(out=d)
            for key, path in (("csv_grid", "response_grid.csv"), ("csv_sobol", "sobol.csv"),
                              ("csv_monte_carlo", "monte_carlo.csv"), ("csv_batch-results", "scenarios.csv")):
                self.assertEqual(files[key], (Path(d) / path).read_bytes(), path)


if __name__ == "__main__":
    unittest.main()
