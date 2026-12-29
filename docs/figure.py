"""运行 python docs/figure.py，从两个实验的实时结果生成 comparison.svg。"""
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hydrolab.experiments import DEFAULT_BOUNDS, sobol_indices


INK, GREEN, ORANGE = "#0b4052", "#007e78", "#c86524"
GRID, MUTED = "#dfe9eb", "#476878"
N, SEED = 1024, 2026
LABELS = {"pe": "净雨量 PE", "f": "雨前蓄水比例 f", "wm": "平均蓄水容量 WM", "b": "曲线指数 b"}


def figure():
    cases = [DEFAULT_BOUNDS, {**DEFAULT_BOUNDS, "pe": (80., 80.)}]
    tables = [sobol_indices(c, n=N, seed=SEED).set_index("parameter") for c in cases]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="368" '
        'viewBox="0 0 1160 368" role="img" aria-labelledby="title desc">',
        '<title id="title">净雨量变化与固定时的产流深一阶 Sobol 指数</title>',
        '<desc id="desc">圆点对应四项输入均变化，菱形对应固定净雨量为 80 毫米。'
        '横线表示 95% 置信区间，右侧列出指数估计值及置信半宽。</desc>',
        '<rect width="1160" height="368" fill="white"/>',
        '<g font-family="Microsoft YaHei, Noto Sans CJK SC, PingFang SC, '
        'WenQuanYi Micro Hei, Arial, sans-serif">',
    ]

    def text(x, y, value, size=16, color=INK, anchor="start", weight=400, numeric=False):
        font = ' font-family="Consolas, DejaVu Sans Mono, monospace"' if numeric else ""
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                     f'font-weight="{weight}" text-anchor="{anchor}"{font}>{escape(value)}</text>')

    def line(x1, y1, x2, y2, color=GRID, width=1):
        parts.append(f'<path d="M{x1:.2f} {y1} L{x2:.2f} {y2}" '
                     f'stroke="{color}" stroke-width="{width}"/>')

    def marker(x, y, case):
        if case == 0:
            parts.append(f'<circle cx="{x:.2f}" cy="{y}" r="5.5" fill="{GREEN}"/>')
        else:
            parts.append(f'<path d="M{x:.2f} {y-7} l7 7 -7 7 -7 -7 Z" fill="{ORANGE}"/>')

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
    return "\n".join([*parts, "</g>", "</svg>", ""])


if __name__ == "__main__":
    Path(__file__).with_name("comparison.svg").write_text(figure(), encoding="utf-8")
