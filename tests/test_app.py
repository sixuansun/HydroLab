"""端到端组件回归，覆盖实验间独立状态与边界输入。"""
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest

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


if __name__ == "__main__":
    unittest.main()
