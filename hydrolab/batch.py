"""读取相互独立的单时段情景，所有行均显式给定雨前状态。"""

import csv
import io
import math
import unicodedata

import pandas as pd

from .model import evaluate


MAX_ROWS = 10_000
_INPUTS = ("pe", "wm", "b", "f")


def _decode(raw):
    if not isinstance(raw, bytes):
        raise ValueError("请上传 CSV 文件的原始字节。")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法读取字符编码，请将 CSV 保存为 UTF-8 或 GB18030。")


def _read_row(row, number, index):
    name = row.get("case_id", f"case-{index:05d}").strip()
    # 防止用户给出的编号在导出后被电子表格软件当作公式执行。
    normalized = unicodedata.normalize("NFKC", name)
    if (
        not name
        or normalized.lstrip().startswith(("=", "+", "-", "@"))
        or any(unicodedata.category(c) in ("Cc", "Cf") for c in name)
    ):
        raise ValueError(f"第 {number} 行 case_id 为空或含有不安全的公式前缀、控制符。")
    values = {}
    for key in _INPUTS:
        try:
            x = float(row[key])
        except ValueError:
            raise ValueError(f"第 {number} 行 {key} 必须为数值。") from None
        if not math.isfinite(x):
            raise ValueError(f"第 {number} 行 {key} 必须为有限数值。")
        values[key] = x
    if values["pe"] < 0 or values["wm"] <= 0 or values["b"] < 0 or not 0 <= values["f"] <= 1:
        raise ValueError(f"第 {number} 行应满足 pe ≥ 0、wm > 0、b ≥ 0、0 ≤ f ≤ 1。")
    return {"case_id": name, **values}


def run_batch(raw: bytes) -> pd.DataFrame:
    """校验 UTF-8/GB18030 CSV，按原顺序返回输入及 evaluate 的全部字段。

    数据列为 pe、wm、b、f，编号列 case_id 可省略。跳过整行空白，零净雨的系数为 NaN。
    """
    reader = csv.reader(io.StringIO(_decode(raw), newline=""), strict=True)
    rows = []
    try:
        fields = [field.strip() for field in next(reader, [])]
        expected = set(_INPUTS)
        if len(fields) != len(set(fields)) or set(fields) not in (expected, expected | {"case_id"}):
            raise ValueError("CSV 表头应包含 pe,wm,b,f，可另加 case_id。请检查缺列、多列或重复列。")
        for record in reader:
            # Excel 可能把格式化过的空白行保存成连续逗号。只跳过所有字段都为空的行。
            if not any(cell.strip() for cell in record):
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError(f"每份 CSV 最多允许 {MAX_ROWS} 行数据。")
            if len(record) != len(fields):
                raise ValueError(f"第 {reader.line_num} 行与表头的列数不一致。")
            rows.append(_read_row(dict(zip(fields, record)), reader.line_num, len(rows) + 1))
    except csv.Error as exc:
        raise ValueError(f"第 {reader.line_num} 行附近 CSV 格式错误，请检查引号及分隔符。") from exc
    if not rows:
        raise ValueError("CSV 缺少数据行。")
    inputs = pd.DataFrame(rows)
    outputs = evaluate(**{key: inputs[key].to_numpy() for key in _INPUTS})
    return pd.concat([inputs, pd.DataFrame(outputs)], axis=1)
