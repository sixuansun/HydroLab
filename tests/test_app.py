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

    def test_runoff_difference_peak_and_export(self):
        app = self.app
        app.segmented_control[0].set_value("产流差 ΔR")
        app.selectbox[1].select("delta_runoff")
        app.checkbox(key="grid_lines").uncheck()
        with patch("streamlit.plotly_chart") as charts, patch("streamlit.download_button") as downloads:
            app.run()
        self.assertFalse(app.exception)
        figs = {c.kwargs["key"]: c.args[0] for c in charts.call_args_list}
        curve = figs["delta_response"].data[0]
        self.assertAlmostEqual(curve.x[curve.y.argmax()], (1 - 80/110) * 100)
        self.assertAlmostEqual(curve.y.max(), 15.664891295, places=8)
        self.assertEqual(len(figs["grid"].data), 1)
        data = next(c.args[1]() for c in downloads.call_args_list if c.kwargs["key"] == "csv_grid")
        rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        dry = next(r for r in rows if float(r["pe"]) == 80 and float(r["f"]) == .2)
        self.assertAlmostEqual(float(dry["delta_runoff"]), figs["grid"].data[0].z[20, 40])
        self.assertAlmostEqual(float(dry["delta_runoff"]), 13.3002341483, places=8)

    def test_grid_hover_preserves_curve_exponent_on_both_axes(self):
        app = self.app
        for pair, axis in [(("pe", "b"), "y"), (("b", "f"), "x")]:
            app.selectbox[0].select(pair)
            for mode in ("热力图", "三维曲面"):
                with self.subTest(pair=pair, mode=mode), patch("streamlit.plotly_chart") as charts:
                    next(r for r in app.radio if r.label == "图形").set_value(mode).run()
                    self.assertFalse(app.exception)
                    fig = next(c.args[0] for c in charts.call_args_list if c.kwargs["key"] == "grid")
                    trace = fig.data[0]
                    self.assertEqual(trace.type, "heatmap" if mode == "热力图" else "surface")
                    self.assertEqual(trace.z.shape, (101, 101))
                    self.assertAlmostEqual(trace[axis][1], .015)
                    self.assertIn("%{" + axis + ":.3f}", trace.hovertemplate)
                    if pair == ("pe", "b"):
                        self.assertEqual(trace.x[15], 30)
                        self.assertAlmostEqual(trace.z[1, 15], .520461, places=6)

    def test_at_capacity_and_tiny_runoff(self):
        app = self.app
        for key, value in dict(pe=58, wm=100, b=0., f=42).items():
            app.slider(key="case_" + key).set_value(value)
        app.run()
        self.assertFalse(app.exception)
        html = "".join(e.proto.body for e in app.get("html"))
        self.assertIn("全流域蓄满", html)
        self.assertTrue(any("至少为 58 mm" in c.value for c in app.caption))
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
        self.assertTrue(any("80.002511423 mm" in m.value for m in app.markdown))
        self.assertTrue(any("至少为 81 mm" in c.value for c in app.caption))
        self.assertTrue(any("至少为 54%" in c.value for c in app.caption))
        self.assertTrue(any("96.3%" in e.proto.body for e in app.get("html")))
        app.slider(key="case_pe").set_value(81).run()
        self.assertTrue(any("已使全流域蓄满" in e.proto.body for e in app.get("html")))
        app.slider(key="case_pe").set_value(80)
        app.slider(key="case_f").set_value(54).run()
        self.assertTrue(any("已使全流域蓄满" in e.proto.body for e in app.get("html")))

    def test_rain_slider_near_integer_and_out_of_range(self):
        app = self.app
        for key, value in dict(pe=59, wm=81, b=.79, f=80).items():
            app.slider(key="case_" + key).set_value(value)
        app.run()
        self.assertTrue(any("59.000000309 mm" in m.value for m in app.markdown))
        self.assertTrue(any("至少为 60 mm" in c.value for c in app.caption))
        app.slider(key="case_wm").set_value(250)
        app.slider(key="case_f").set_value(0).run()
        self.assertTrue(any("超过" in c.value and "200 mm" in c.value for c in app.caption))
        app.slider(key="case_f").set_value(100).run()
        self.assertTrue(any("雨前已全域蓄满" in m.value for m in app.markdown))

    def test_downloads_match_screen_and_reproduction(self):
        app = self.app
        # 完整加载时保存各页的默认下载，随后只改动单次情景。
        with patch("streamlit.download_button") as download:
            app.run()
        files = {c.kwargs["key"]: c.args[1]() for c in download.call_args_list}
        for key, value in dict(pe=58, wm=100, b=0., f=42).items():
            app.slider(key="case_" + key).set_value(value)
        with patch("streamlit.download_button") as download:
            app.run()
        self.assertFalse(app.exception)
        self.assertEqual([c.kwargs["key"] for c in download.call_args_list], ["csv_case"])
        case = next(csv.DictReader(io.StringIO(download.call_args.args[1]().decode("utf-8-sig"))))
        self.assertEqual(float(case["saturated_fraction"]), 1)
        self.assertEqual(float(case["runoff"]), 0)
        with tempfile.TemporaryDirectory() as d:
            reproduce(out=d)
            for key, path in (("csv_grid", "response_grid.csv"), ("csv_sobol", "sobol.csv"),
                              ("csv_monte_carlo", "monte_carlo.csv"), ("csv_batch-results", "scenarios.csv")):
                self.assertEqual(files[key], (Path(d) / path).read_bytes(), path)

    def test_field_exports_and_residuals(self):
        app = AppTest.from_string("from hydrolab.data_pages import _field\n_field()")
        with patch("streamlit.download_button") as buttons:
            app.run()
        self.assertFalse(app.exception)
        saved = {c.kwargs["key"]: c.args[1] for c in buttons.call_args_list}
        app.radio(key="field_view").set_value("逐场残差")
        with patch("streamlit.plotly_chart") as plot:
            app.run()
        self.assertFalse(app.exception)
        def records(key):
            data = saved[key]().decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(data)))
        cases = records("csv_field-events")
        self.assertEqual(len(cases), 77)
        self.assertEqual(len(records("csv_field-scores")), 8)
        self.assertEqual(list(plot.call_args.args[0].data[0].y),
                         [float(row["xaj_error"]) for row in cases if row["period"] == "验证"])


if __name__ == "__main__":
    unittest.main()
