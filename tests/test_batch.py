import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import pandas as pd

from hydrolab.batch import MAX_ROWS, run_batch
from hydrolab.model import evaluate
from hydrolab.reproduce import DEFAULT_SCENARIOS, main, reproduce


class BatchTests(unittest.TestCase):
    def test_reference_and_boundary_cases(self):
        cases = run_batch(DEFAULT_SCENARIOS.read_bytes())
        self.assertTrue(set(evaluate(80, 110, 0.3, 0.2)) <= set(cases.columns))
        np.testing.assert_allclose(cases.runoff[:3], [13.300234, 30.5, 69], atol=1e-6)
        np.testing.assert_allclose(cases.delta_runoff[:3], [13.300234, 0, 0], atol=1e-6)
        self.assertTrue(cases.loc[cases.pe == 0, "coefficient"].isna().all())
        np.testing.assert_allclose(cases.residual, 0, atol=1e-10)

    def test_encodings_quoted_labels_and_reordered_columns(self):
        text = 'case_id,b,f,wm,pe\r\n"湿润,情景",0.3,0.9,110,80\r\n'
        for encoding in ("utf-8", "utf-8-sig", "gb18030"):
            with self.subTest(encoding=encoding):
                row = run_batch(text.encode(encoding)).iloc[0]
                self.assertEqual(row.case_id, "湿润,情景")
                self.assertAlmostEqual(row.runoff, 69)

    def test_optional_label_and_row_limit(self):
        data = b"pe,wm,b,f\n" + b"80,110,0.3,0.55\n" * MAX_ROWS + b",,,\n"
        cases = run_batch(data)
        self.assertEqual(cases.case_id.nunique(), MAX_ROWS)
        with self.assertRaisesRegex(ValueError, str(MAX_ROWS)):
            run_batch(data + b"20,110,0.3,0.2\n")

    def test_blank_excel_rows(self):
        raw = (b"pe,wm,b,f\r\n,,,\r\n80,110,.3,.2\r\n"
               b' ,"",\t, \r\n80,110,.3,.9\r\n,,,\r\n')
        cases = run_batch(raw)
        self.assertEqual(cases.case_id.tolist(), ["case-00001", "case-00002"])
        np.testing.assert_allclose(cases.runoff, [13.300234, 69], atol=1e-6)
        with self.assertRaisesRegex(ValueError, "缺少数据行"):
            run_batch(b"case_id,pe,wm,b,f\n,,,,\n")

    def test_partial_rows_after_blanks_still_fail(self):
        for row in ("A,80,110,0.3,", ",80,110,0.3,0.2", "A,,,,", "A,80,110,0.3"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "第 4 行"):
                run_batch(f"case_id,pe,wm,b,f\n,,,,\nB,80,110,0.3,0.2\n{row}".encode())

    def test_unsafe_names(self):
        for name in (" ", "=1+2", "+1", "-1", "  @SUM(A1)", "\t=1", "＝1", "\u200b=1"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "case_id"):
                run_batch(f"case_id,pe,wm,b,f\n{name},80,110,0.3,0.2".encode())

    def test_reject_invalid_structure(self):
        for content in (b"", b"pe,wm,b,f", b"pe,wm,b,f,f\n1,1,1,1,1",
                        b"pe,wm,b,f\n1,1,1", b"pe,wm,b,f\n1,1,1,1,1",
                        b'pe,wm,b,f\n"1,1,1,1', b"pe,wm,b,f\n\xff"):
            with self.subTest(content=content), self.assertRaises(ValueError):
                run_batch(content)

    def test_reject_invalid_values_with_line_number(self):
        for row in ("1,0,0,0", "1,2,-1,0", "1,2,3,80", "1,2,3,-1", "-1,2,3,0",
                    "NaN,2,3,0", "1,2,inf,0", "1,2,3,", "=1,2,3,0"):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "第 3 行"):
                run_batch(f"pe,wm,b,f\n80,110,0.3,0.2\n{row}".encode())


class ReproduceTests(unittest.TestCase):
    def test_custom_input_and_export_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "input.csv"
            source.write_text("pe,wm,b,f\n80,110,.3,.9", encoding="utf-8")
            out = Path(temp) / "results"
            main(["--out", str(out), "--scenarios", str(source), "--seed", "5",
                  "--mc-n", "40", "--sobol-n", "256"])
            metadata = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["seed"], 5)
            self.assertEqual(metadata["sobol"]["evaluations"], 256 * 6)
            self.assertIn("delta_runoff", metadata["units"]["mm"])
            self.assertAlmostEqual(pd.read_csv(out / "scenarios.csv").runoff.item(), 69)
            self.assertEqual(len(pd.read_csv(out / "sobol.csv")), 4)
            grid = pd.read_csv(out / "response_grid.csv")
            self.assertEqual(len(grid), 101 * 101)
            np.testing.assert_allclose(grid.delta_runoff, grid.runoff - grid.uniform_runoff, atol=1e-12)
            self.assertTrue(grid.loc[grid.pe == 0, "coefficient"].isna().all())
            sample = pd.read_csv(out / "monte_carlo.csv")
            self.assertEqual(len(sample), 40)
            summary = metadata["monte_carlo"]
            self.assertEqual(summary["full_saturation_count"], (sample.saturated_fraction == 1).sum())
            self.assertEqual(summary["zero_runoff_count"], (sample.runoff == 0).sum())
            self.assertAlmostEqual(metadata["monte_carlo"]["runoff_quantiles_mm"]["P05"],
                                   sample.runoff.quantile(0.05))

    def test_preserve_previous_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            old = Path(temp) / "metadata.json"
            old.write_text("retain", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                reproduce(out=temp)
            self.assertEqual(list(Path(temp).iterdir()), [old])
            self.assertEqual(old.read_text(encoding="utf-8"), "retain")
