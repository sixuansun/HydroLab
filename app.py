"""Run with python -m streamlit run app.py."""
import itertools

import numpy as np
import pandas as pd
import streamlit as st

from hydrolab import evaluate, plots
from hydrolab.experiments import response_grid
from hydrolab.ui import banner, download, heading, insight, number, percent, plot, stats
from hydrolab.data_pages import batch_page, methods
from hydrolab.stat_pages import sensitivity, uncertainty

st.set_page_config(page_title="HydroLab · 新安江模型产流实验室", page_icon="💧", layout="wide")

# 交互输入中 f 用百分数，模型与 CSV 中用 0–1 的比例。
LIMITS = {
    "pe": (0, 200, 80, 1, "%d mm"), "wm": (20, 250, 110, 1, "%d mm"),
    "b": (0., 1.5, 0.30, 0.01, "%.2f"), "f": (0, 100, 55, 1, "%d%%"),
}
NAMES = {"pe":"净雨量 PE", "wm":"平均蓄水容量 WM", "b":"蓄水容量曲线指数 b", "f":"雨前蓄水比例 f"}
HELP = {
    "pe":"时段降雨扣除蒸散发后的非负雨量，单位 mm。",
    "wm":"整个流域的平均张力水蓄水容量，单位 mm，区别于最大点蓄水容量。",
    "b":"控制容量分布的空间差异。取 0 时，各处蓄水容量相同。",
    "f":"期初蓄水量与平均蓄水容量之比，区别于已蓄满面积的比例。",
}
PAIRS = [("pe", "f")] + [t for t in itertools.combinations(LIMITS, 2) if t != ("pe", "f")]
OUTPUTS = {"runoff":"产流深 R (mm)", "gain":"新增蓄水量 ΔW (mm)", "coefficient":"净雨径流系数 R/PE"}


def sliders(keys, prefix):
    result = {}
    # Streamlit 会在切换扫描轴时清理暂时隐藏的滑块，需要独立保留其值。
    saved = st.session_state.setdefault(prefix + "last_values", {})
    for k in keys:
        lo, hi, initial, step, fmt = LIMITS[k]
        key = prefix+k
        st.session_state.setdefault(key, saved.get(k, initial))
        val = st.slider(NAMES[k], lo, hi, step=step, key=key, format=fmt, help=HELP[k])
        saved[k] = val
        result[k] = val/100 if k == "f" else val
    return result


def set_case(value):
    if value is None:
        for k, limits in LIMITS.items():
            st.session_state["case_"+k] = limits[2]
    else:
        st.session_state["case_f"] = value


def experiment():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_inputs"):
        heading("情景参数", "01  /  单时段实验")
        st.caption("切换雨前状态，其余参数保持不变。")
        with st.container(horizontal=True, gap="xsmall"):
            for text, f in [("偏干",20),("中等",55),("偏湿",90)]:
                st.button(text, on_click=set_case, args=(f,), width="stretch", help=f"雨前蓄水比例 {f}%")
        p = sliders(LIMITS, "case_")
        st.button("恢复默认参数", icon=":material/restart_alt:", on_click=set_case,
                  args=(None,), width="stretch")
    z = {k:float(v) for k,v in evaluate(**p).items()}
    with right, st.container(key="panel_response"):
        c = number(z["coefficient"], 3) if p["pe"] else "—"
        stats(("产流深 R", number(z["runoff"]), "mm"),
              ("新增蓄水量 ΔW", number(z["gain"]), "mm"), ("净雨径流系数", c, ""))
        mode = st.segmented_control("响应图", ["产流响应", "蓄水容量曲线"], default="产流响应",
                                    required=True, label_visibility="collapsed")
        if mode == "产流响应":
            plot(plots.response(p), "response", "雨前蓄水比例变化时，新安江模型与均匀蓄水模型的产流深")
            d = z["runoff"]-z["uniform_runoff"]
            extra = (f"比均匀蓄水对照多产流 <b>{number(d)} mm</b>。"
                     if d > 1e-12 else "与均匀蓄水对照的产流量相同。")
            if not p["pe"]:
                insight("净雨量为零，产流深和新增蓄水量都为零。净雨径流系数未定义。")
            elif z["saturated_fraction"] == 1:
                insight(f'本次净雨已使全流域蓄满。再增加 1 mm 净雨，将多产生 1 mm 径流。当前情景{extra}')
            else:
                insight(f'雨后有 <b>{percent(z["saturated_fraction"])}</b> 的流域面积达到蓄满。当前情景{extra}')
        else:
            plot(plots.capacity(p), "capacity", "各点蓄水容量随面积排序及雨前雨后蓄水分布")
            insight(f'雨前蓄满面积占比为 <b>{percent(z["initial_saturated_fraction"])}</b>，雨后为 '
                    f'<b>{percent(z["saturated_fraction"])}</b>。曲线下方两层填色分别表示雨前蓄水和新增蓄水。')
    with st.container(key="panel_ledger"):
        a, b = st.columns([1.3,1], gap="large")
        with a:
            heading("水量平衡")
            pct = z["coefficient"]*100 if p["pe"] else 0
            remaining = 100-pct if p["pe"] else 0
            st.html(f'<div class="hydro-split"><span style="color:#007e78">产流 {number(z["runoff"])} mm</span>'
                    f'<span style="color:#195572">蓄水增加 {number(z["gain"])} mm</span></div>'
                    f'<div class="hydro-balance"><span style="background:#05857f;width:{pct}%"></span>'
                    f'<span style="background:#275c7c;width:{remaining}%"></span></div>')
            st.caption(f'雨前蓄水 {z["initial_storage"]:.2f} mm　→　雨后蓄水 {z["final_storage"]:.2f} mm')
            st.caption(f'水量平衡残差 PE − R − (W₁ − W₀) 为 {z["residual"]:.2e} mm。')
        with b:
            heading("全域蓄满条件")
            st.write(f'在当前雨前状态下，蓄满整个流域需净雨 **{z["critical_rain"]:.2f} mm**。')
            if not p["b"]:
                st.caption("均匀对照下各处同时蓄满。恰好蓄满时没有多余的水形成径流。")
            elif p["pe"]:
                minimum = int(np.ceil(z["critical_fraction"]*100 - 1e-12))
                st.caption(f"以滑块的 1% 步长计，雨前蓄水比例至少为 {minimum}% 才能在本次净雨后全域蓄满。"
                           "容量较小的区域可以提前产流。")
            else:
                st.caption("没有净雨时，雨前已经蓄满的区域维持原状。")
            download(pd.DataFrame([{**p, **z}]), "case", "导出本次情景")


@st.cache_data(max_entries=6, show_spinner=False)
def cached_grid(p, x, y):
    def axis(k):
        lo, hi = LIMITS[k][:2]
        return np.linspace(lo/100, hi/100, 101) if k == "f" else np.linspace(lo, hi, 101)
    return response_grid(p, x, y, axis(x), axis(y))


def surface():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_gridparams"):
        heading("二维参数扫描", "02  /  响应面")
        x, y = st.selectbox("横轴 × 纵轴", PAIRS, format_func=lambda t: " × ".join(plots.SHORT[i] for i in t))
        metric = st.selectbox("响应变量", list(OUTPUTS), format_func=OUTPUTS.get)
        mode = st.radio("图形", ["热力图", "三维曲面"], horizontal=True)
        st.caption("其余两个输入在网格上保持恒定。")
        fixed = sliders([k for k in LIMITS if k not in (x,y)], "grid_")
        frame = cached_grid(fixed, x, y)
        download(frame, "grid", "下载 10,201 个网格点")
    with right, st.container(key="panel_gridchart"):
        heading(OUTPUTS[metric])
        if frame[metric].notna().any():
            plot(plots.grid(frame,x,y,metric,mode=="三维曲面"), "grid", OUTPUTS[metric]+"随两项输入的变化")
            st.caption(f'101 × 101 个网格点，响应范围为 {number(frame[metric].min(),3)} 至 {number(frame[metric].max(),3)}。'
                       + ("净雨量为 0 时系数留空。" if metric=="coefficient" else ""))
        else:
            st.info("净雨量为 0，径流系数未定义。请增大净雨量或更换响应变量。")


banner()
pages = {"产流模拟": experiment, "参数响应": surface, "敏感性分析": sensitivity,
         "不确定性分析": uncertainty, "批量实验": batch_page, "研究方法": methods}
for tab, show in zip(st.tabs(list(pages)), pages.values()):
    with tab:
        show()
st.caption("HydroLab　 /　新安江模型 · 单时段蓄满产流　 /　教学与科研模拟")
