"""实测事件抽取、率定隔离和评分回归。"""
import unittest

import numpy as np
import pandas as pd

from examples.prepare_weierbach import AREA, depth
from hydrolab.field import EVENTS, SPLIT, metrics, validate


class FieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = pd.read_csv(EVENTS)
        cls.data, cls.scores = validate(cls.events)

    def test_event_table_matches_audit(self):
        audit = pd.read_csv(EVENTS.with_name("weierbach_audit.csv"))
        kept = audit[audit.reason == "ok"].reset_index(drop=True)
        self.assertEqual((len(audit), len(kept)), (410, 77))
        pd.testing.assert_frame_equal(kept[self.events.columns], self.events)
        self.assertTrue((kept.end.iloc[:-1].to_numpy() < kept.start.iloc[1:].to_numpy()).all())
        self.assertFalse(((kept.start < SPLIT) & (kept.end >= SPLIT)).any())

    def test_discharge_integral(self):
        # 2 个 15 分钟区间内，线性基流上方三角形的面积为 450 m³。
        self.assertEqual(AREA, 450_000)
        self.assertAlmostEqual(depth(pd.Series([1., 2., 2.]), 1., 2.), 1.)

    def test_held_out_observations_cannot_affect_fit(self):
        changed = self.events.copy()
        test = changed.date >= SPLIT
        changed.loc[test, "runoff_mm"] += 7
        data, scores = validate(changed)
        columns = ["f", "group", "xaj", "uniform"]
        pd.testing.assert_frame_equal(data[columns], self.data[columns])
        pd.testing.assert_frame_equal(scores.iloc[:2], self.scores.iloc[:2])
        changed.loc[test, "moisture"] = 1.
        data, scores = validate(changed)
        pd.testing.assert_frame_equal(scores.iloc[:2], self.scores.iloc[:2])
        self.assertTrue((data.loc[test, "f"] == .9).all())

    def test_scores_and_residuals(self):
        self.assertEqual(self.scores.n.tolist(), [48, 48, 29, 29, 12, 12, 17, 17])
        test = self.data[self.data.period == "验证"]
        self.assertTrue((test.uniform == 0).all())
        np.testing.assert_allclose(test.xaj_error, test.xaj - test.runoff_mm)
        row = self.scores.iloc[2]
        self.assertEqual(row.wm, 140)
        self.assertAlmostEqual(row.mae_mm, .05107560661)
        self.assertAlmostEqual(row.nse, .541122, places=6)
        self.assertAlmostEqual(row.pbias_pct, -14.303884, places=6)

    def test_metrics(self):
        result = metrics([1., 3.], [2., 4.])
        self.assertEqual((result["nse"], result["rmse_mm"], result["pbias_pct"]), (0., 1., 50.))
        zeros = metrics([0., 0.], [0., 0.])
        self.assertTrue(np.isnan(zeros["nse"]) and np.isnan(zeros["pbias_pct"]))

    def test_reject_invalid_events(self):
        for frame in [self.events.head(5), self.events.tail(3), self.events.assign(moisture=.5),
                      self.events.assign(event_id="重复"), self.events.assign(net_mm=np.nan)]:
            with self.assertRaises(ValueError):
                validate(frame)
