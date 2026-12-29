"""HydroLab 的共用展示组件。传入 HTML 的文本均为应用内部定义或数值。"""
import base64
import math
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]


def number(value, digits=2):
    """保留常用定点格式，小于末位的非零水深改用科学计数法。"""
    if 0 < abs(value) < 10 ** (-digits):
        return f"{value:.2e}"
    return f"{value:.{digits}f}"


def percent(fraction):
    """避免把接近临界点的局部蓄满面积显示为 0% 或 100%。"""
    if 0 < fraction < .001:
        return "<0.1%"
    if .999 < fraction < 1:
        return ">99.9%"
    return f"{fraction:.1%}"


def banner():
    st.html(ROOT / "assets" / "style.css")
    paths = []
    for i in range(34):
        y = 5*i-25
        d = (f"M -8 {y} C 138 {y-96}, 146 {y+82}, 244 {y+21} "
             f"S 362 {y-35+i*1.6}, 443 {y-48+28*math.sin(i/9)} S 552 {y-2}, 626 {y-47}")
        paths.append(f'<path d="{d}" opacity="{(.62 if i%5==0 else .29):.2f}"/>')
    terrain = f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 120" preserveAspectRatio="none" fill="none">
    <g stroke="#83d3c5" stroke-width=".9">{''.join(paths)}</g>
    <path d="M296 134 C 311 101 437 114 400 86 S 357 57 440 43 S 476 14 530 -10"
       stroke="#9ae1da" stroke-width="3.5"/>
    <path d="M404 94 Q 432 85 465 89 T 545 68 M390 56 Q350 60 334 42 T300 31"
       stroke="#a5dadc" stroke-width="1.4"/>
    <circle cx="400" cy="86" r="6.2" fill="#0d5160" stroke="#e0fcf4" stroke-width="2.3"/>
    </svg>"""
    encoded = base64.b64encode(terrain.strip().encode()).decode("ascii")
    st.html(f"""
    <div class="hydro-banner">
    <img class="hydro-terrain" alt="" src="data:image/svg+xml;base64,{encoded}">
    <div class="hydro-id">HydroLab <span>水文气象学 · 数值实验</span></div>
    <div class="hydro-title">新安江模型产流实验室</div></div>""")


def heading(text, tag=None):
    label = f"<small>{tag}</small>" if tag else ""
    st.html(f'<div class="hydro-panel-title">{label}{text}</div>')


def stats(*items):
    cards = "".join(f'<div class="hydro-stat"><span>{label}</span>'
                    f'<b>{value}<small>{unit}</small></b></div>' for label, value, unit in items)
    st.html(f'<div class="hydro-stats">{cards}</div>')


def insight(message):
    st.html(f'<div class="hydro-observation">{message}</div>')


def plot(fig, key, alt):
    st.plotly_chart(fig, theme=None, key=key, width="stretch", alt=alt,
                    config={"displaylogo":False,"responsive":True,"scrollZoom":False,
                            "toImageButtonOptions":{"format":"png","filename":"HydroLab-"+key,
                                                    "height":650,"width":1024,"scale":2},
                            "modeBarButtonsToRemove":["lasso2d","select2d"]})


@st.cache_data(max_entries=12, show_spinner=False)
def as_csv(frame):
    return frame.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")


def download(frame, key, label="下载数据 CSV"):
    st.download_button(label, as_csv(frame), f"HydroLab-{key}.csv", "text/csv",
                       icon=":material/download:", key="csv_"+key, on_click="ignore")


def table(frame, rename=None):
    df = frame.rename(columns=rename or {})
    config = {}
    for k in df:
        if pd.api.types.is_float_dtype(df[k]):
            magnitude = df[k].abs()
            tiny = ((magnitude > 0) & (magnitude < 1e-4)).any()
            config[k] = st.column_config.NumberColumn(format="%.4g" if tiny else "%.4f")
    st.dataframe(df, width="stretch", hide_index=True, column_config=config)
