"""在项目根目录运行 python docs/figure.py，从模型结果重绘报告插图。"""
from html import escape
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hydrolab import evaluate
from hydrolab.experiments import DEFAULT_BOUNDS, FIXED_RAIN_BOUNDS, sobol_indices
from hydrolab.field import EVENTS, validate


INK, GREEN, ORANGE = "#0b4052", "#007e78", "#c86524"
GRID, MUTED = "#dfe9eb", "#476878"
N, SEED = 1024, 2026
LABELS = {"pe": "净雨量 PE", "f": "雨前蓄水比例 f", "wm": "平均蓄水容量 WM", "b": "曲线指数 b"}


class SVG:
    def __init__(self, title, desc, height):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="{height}" '
            f'viewBox="0 0 1160 {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="desc">{escape(desc)}</desc>',
            f'<rect width="1160" height="{height}" fill="white"/>',
            '<g font-family="Microsoft YaHei, Noto Sans CJK SC, PingFang SC, '
            'WenQuanYi Micro Hei, Arial, sans-serif">',
        ]

    def text(self, x, y, value, size=16, color=INK, anchor="start", weight=400, numeric=False):
        font = ' font-family="Consolas, DejaVu Sans Mono, monospace"' if numeric else ""
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                          f'font-weight="{weight}" text-anchor="{anchor}"{font}>{escape(value)}</text>')

    def line(self, x1, y1, x2, y2, color=GRID, width=1):
        self.parts.append(f'<path d="M{x1:.2f} {y1} L{x2:.2f} {y2}" '
                          f'stroke="{color}" stroke-width="{width}"/>')

    def marker(self, x, y, case):
        if case == 0:
            self.parts.append(f'<circle cx="{x:.2f}" cy="{y}" r="5.5" fill="{GREEN}"/>')
        else:
            self.parts.append(f'<path d="M{x:.2f} {y-7} l7 7 -7 7 -7 -7 Z" fill="{ORANGE}"/>')

    def render(self):
        return "\n".join([*self.parts, "</g>", "</svg>", ""])


def mechanism():
    pe, wm, b = 80, 110, .30
    peak, full = evaluate(pe, wm, [0, b], 0)["critical_fraction"]
    f = np.unique(np.r_[np.linspace(0, 1, 201), peak, full])
    delta = evaluate(pe, wm, b, f)["delta_runoff"]
    fig = SVG("雨前蓄水比例对额外产流深的影响",
              f"雨前蓄水比例为 {peak:.2%} 时，非均匀流域比均匀对照多产流 {delta.max():.2f} mm。"
              f"当比例达到约 {full:.3%} 时，两者均已全域蓄满，产流深相同。", 420)
    fig.text(28, 37, "非均匀流域比均匀对照多产生多少径流？", 26, weight=700)
    fig.text(1132, 36, f"净雨 {pe} mm　平均容量 {wm} mm　曲线指数 {b:.2f} 与 0", 18, MUTED, "end")
    fig.text(28, 80, "额外产流深 ΔR（mm）", 18, MUTED)
    for i in range(0, 17, 4):
        y = 340 - 13 * i
        fig.line(66, y, 1116, y)
        fig.text(50, y + 6, str(i), 17, MUTED, "end")
    for i in range(0, 101, 10):
        x = 66 + 10.5 * i
        fig.line(x, 340, x, 346, MUTED)
        fig.text(x, 367, f"{i}%", 17, MUTED, "middle")
    fig.text(591, 402, "雨前蓄水比例 f", 19, INK, "middle")

    x, y = 66 + 1050 * f, 340 - 13 * delta
    path = "M" + " ".join(f"{u:.2f},{v:.2f}" for u, v in zip(x, y))
    fig.parts.append(f'<path d="{path} H66 Z" fill="#e0f3f0"/>')
    fig.parts.append(f'<path d="{path}" fill="none" stroke="{GREEN}" stroke-width="4"/>')
    px, fx = 66 + 1050 * np.array([peak, full])
    fig.line(px, y.min(), px, 340, GREEN, 1.5)
    fig.marker(px, y.min(), 0)
    fig.text(px, 92, f"均匀对照刚好蓄满  {peak:.2%}", 18, INK, "middle")
    fig.text(px, 121, f"峰值 {delta.max():.2f} mm", 21, GREEN, "middle", 700)
    fig.line(fx, 190, fx, 340, ORANGE, 2)
    fig.marker(fx, 340, 1)
    fig.text(fx + 14, 204, f"非均匀流域全域蓄满  {full:.3%}", 20, ORANGE, weight=600)
    fig.text(fx + 14, 228, "此后两者产流深相同，ΔR = 0", 18)
    return fig.render()


def figure():
    cases = [DEFAULT_BOUNDS, FIXED_RAIN_BOUNDS]
    tables = [sobol_indices(c, n=N, seed=SEED).set_index("parameter") for c in cases]
    fig = SVG("净雨量变化与固定时的产流深一阶 Sobol 指数",
              "圆点对应四项输入均变化，菱形对应固定净雨量为 80 毫米。"
              "横线表示 95% 置信区间，右侧列出指数估计值及置信半宽。", 368)
    text, line, marker = fig.text, fig.line, fig.marker

    def scale(value):
        return 200 + 588 * value

    text(24, 36, "不同净雨条件下，哪些因素主导产流方差？", 24, weight=700)
    text(1136, 35, f"新安江模型  ·  N = {N:,}  ·  随机种子 {SEED}", 15, MUTED, "end")
    text(24, 75, "输入变量", 15, MUTED)
    text(200, 75, "一阶 Sobol 指数及 95% 置信区间", 15, MUTED)
    lo, hi = DEFAULT_BOUNDS["pe"]
    marker(825, 70, 0)
    text(840, 75, f"净雨 {lo:g}–{hi:g} mm", 15, GREEN, weight=600)
    marker(1000, 70, 1)
    text(1015, 75, "固定净雨 80 mm", 15, ORANGE, weight=600)
    for i in range(6):
        x = scale(i / 5)
        line(x, 90, x, 334)
        text(x, 357, f"{i/5:.1f}", 14, MUTED, "middle")
    for i in range(5):
        line(24, 90 + i * 61, 1136, 90 + i * 61)

    for row, (key, label) in enumerate(LABELS.items()):
        center = 120 + 61 * row
        text(24, center + 6, label, 17, weight=500)
        for case, frame in enumerate(tables):
            column = (886, 1063)[case]
            if cases[case][key][0] == cases[case][key][1]:
                text(column, center + 6, "固定量", 16, MUTED, "middle")
                continue
            estimate, half = frame.loc[key, ["S1", "S1_conf"]]
            y = center + (-9 if case == 0 else 9)
            color = (GREEN, ORANGE)[case]
            left, right = scale(estimate - half), scale(estimate + half)
            line(left, y, right, y, color, 2.5)
            for edge in [left, right]:
                line(edge, y - 5, edge, y + 5, color, 1.6)
            marker(scale(estimate), y, case)
            text(column, center + 5, f"{estimate:.4f} ± {half:.4f}",
                 15, INK, "middle", numeric=True)
    return fig.render()


def field():
    events, _ = validate(pd.read_csv(EVENTS))
    test = events[events.period == "验证"]
    worst = test.loc[test.xaj_error.abs().idxmax()]
    fig = SVG("Weierbach 验证期场次径流深与残差",
              "左图对照流量分离结果，右图按时间排列新安江模型残差。", 540)
    fig.text(28, 40, f"Weierbach 小流域　/　{len(test)} 场独立验证", 25, weight=700)
    for i, name in enumerate(("偏湿", "偏干")):
        fig.marker(897 + 125*i, 33, i)
        fig.text(912 + 125*i, 39, f"{name} {(test.group == name).sum()} 场", 16)
    fig.text(28, 90, "新安江模型产流深（mm）", 17, weight=600)
    fig.text(502, 90, "逐场残差（模拟 − 参照，mm）", 17, weight=600)
    for i in range(7):
        x, y = 78 + i*55, 446 - i*55
        fig.line(78, y, 408, y)
        fig.line(x, 116, x, 446)
        fig.text(65, y+5, f"{i/10:.1f}", 14, MUTED, "end")
        fig.text(x, 470, f"{i/10:.1f}", 14, MUTED, "middle")
        fig.line(554, y, 1124, y, MUTED if i == 4 else GRID)
        fig.text(541, y+5, f"{(i-4)/10:.1f}", 14, MUTED, "end")
    fig.line(78, 446, 408, 116, MUTED, 1.5)
    fig.text(365, 134, "1∶1", 14, MUTED, "end")
    for i, row in enumerate(test.itertuples()):
        dry = int(row.group == "偏干")
        fig.marker(78 + row.runoff_mm*550, 446 - row.xaj*550, dry)
        x, y = 565 + i*548/(len(test)-1), 226 - row.xaj_error*550
        fig.line(x, 226, x, y, ORANGE if dry else GREEN, 2)
        fig.marker(x, y, dry)
        if i % 7 == 0:
            fig.text(x, 470, str(i+1), 14, MUTED, "middle")
    fig.text(243, 500, "流量分离得到的径流深（mm）", 16, MUTED, "middle")
    fig.text(839, 500, "按开始日期排列的事件序号", 16, MUTED, "middle")
    fig.text(1120, 429, f"最大绝对误差　{worst.date}　{abs(worst.xaj_error):.3f} mm", 16, INK, "end")
    fig.text(28, 526, "Hissler 等 / LIST，WEC v2，CC BY-NC 4.0　·　HydroLab 场次提取与模拟", 13, MUTED)
    return fig.render()


if __name__ == "__main__":
    for name, chart in [("comparison.svg", figure), ("mechanism.svg", mechanism), ("field.svg", field)]:
        Path(__file__).with_name(name).write_text(chart(), encoding="utf-8", newline="\n")
