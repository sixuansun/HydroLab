"""全局敏感性与不确定性实验页面。"""
import json

import streamlit as st

from .experiments import DEFAULT_BOUNDS, monte_carlo, sobol_indices
from .plots import SHORT, distribution, effects
from .ui import download, heading, insight, plot, stats, table


@st.cache_data(max_entries=12, show_spinner=False)
def _indices(bounds, n, seed):
    return sobol_indices(bounds, n=n, seed=seed)


@st.cache_data(max_entries=6, show_spinner=False)
def _samples(bounds, n, seed):
    return monte_carlo(bounds, n=n, seed=seed)


def _design(key):
    design = st.radio("实验设计", ["四项均变化", "固定净雨 80 mm", "自定义范围"],
                      key=key + "_design")
    if design == "自定义范围":
        st.caption("拖动区间两端调节范围。将两端合并即可固定该输入。")
        pe = st.slider("净雨量 PE (mm)", 0, 300, (20, 120), key=key + "_pe")
        wm = st.slider("平均蓄水容量 WM (mm)", 1, 300, (80, 160), key=key + "_wm")
        b = st.slider("曲线指数 b", 0., 2., (0.1, 0.6), 0.01, key=key + "_b")
        f = st.slider("雨前蓄水比例 f (%)", 0, 100, (10, 90), key=key + "_f")
        bounds = {"pe": pe, "wm": wm, "b": b, "f": (f[0]/100, f[1]/100)}
    else:
        bounds = DEFAULT_BOUNDS.copy()
        if design == "固定净雨 80 mm":
            bounds["pe"] = (80., 80.)
        rows = []
        for name, (lo, hi) in bounds.items():
            scale = 100 if name == "f" else 1
            unit = " mm" if name in ("pe", "wm") else ("%" if name == "f" else "")
            value = f"{lo * scale:g}" + (f" – {hi * scale:g}" if lo != hi else "")
            rows.append(f'<div class="hydro-split"><span>{SHORT[name]}</span>'
                        f'<b>{value}{unit}</b></div>')
        st.html('<div style="line-height:2">' + "".join(rows) + '</div>')
    st.caption("各变化输入相互独立，在指定区间内服从均匀分布。")
    return bounds


def _seed(key):
    return st.number_input("随机种子", min_value=0, max_value=2147483647,
                           value=2026, step=1, key=key + "_seed")


def _exports(frame, key, bounds, seed, settings, label):
    config = {
        "experiment": key, "response": "runoff", "bounds": bounds, "seed": seed,
        "distribution": "independent_uniform", "units": {
            "pe": "mm", "wm": "mm", "b": "1", "f": "fraction",
            "runoff": "mm", "gain": "mm", "coefficient": "fraction",
        }, **settings,
    }
    with st.container(horizontal=True):
        download(frame, key, label)
        st.download_button("下载实验设置 JSON", json.dumps(config, ensure_ascii=False, indent=2),
                           f"HydroLab-{key}.json", "application/json", key="json_" + key,
                           icon=":material/download:", on_click="ignore")


def sensitivity():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_saparam"):
        heading("Sobol 全局敏感性", "03  /  方差分解")
        bounds = _design("sa")
        n = st.selectbox("基准样本量 N", [256, 512, 1024, 2048, 4096, 8192],
                         index=2, key="sa_n")
        seed = _seed("sa")
        d = sum(hi > lo for lo, hi in bounds.values())
        calls = n * (d + 2) if d else 0
        st.caption(f"{d} 个变化输入 · 模型计算 {calls:,} 次")

    with right, st.container(key="panel_saresult"):
        heading("哪些因素主导产流深的变化？")
        try:
            frame = _indices(bounds, n, seed)
        except ValueError as exc:
            st.info(str(exc))
            st.caption("可切换到“四项均变化”，或扩大净雨量及雨前蓄水比例的范围。")
            return
        leader = frame.loc[frame.ST.idxmax()]
        name = SHORT[leader.parameter]
        stats(("总效应最高", name, ""), ("一阶指数 S₁", f"{leader.S1:.4f}", ""),
              ("总效应指数 Sₜ", f"{leader.ST:.4f}", ""))
        plot(effects(frame), "sobol", f"各输入对产流深的 Sobol 指数，{name}的总效应最高。")
        if d == 1:
            insight(f"只有<b>{name}</b>发生变化，产流方差全部来自这一项。")
            st.caption("该输入的一阶和总效应均为 1，固定输入记为 0，无需重抽样。")
        else:
            insight(f"在当前范围内，<b>{name}</b>的总效应估计最高。一阶指数衡量单独作用，"
                    "总效应还计入与其他输入的交互作用。不同输入的总效应不能直接相加。")
            st.caption("误差线为 100 次自助重抽样得到的 95% 置信半宽。"
                       "固定输入记为 0，有限样本估计可能略超出 0～1。")
        with st.expander("查看指数及置信半宽"):
            table(frame.assign(parameter=frame.parameter.map(SHORT)), {
                "parameter": "输入", "S1": "一阶", "ST": "总效应",
                "S1_conf": "一阶半宽", "ST_conf": "总效应半宽",
            })
        _exports(frame, "sobol", bounds, seed, {
            "base_n": n, "evaluations": calls, "second_order": False,
            "bootstrap_seed": seed + 1, "bootstrap_resamples": 100 if d > 1 else 0,
            "confidence_level": 0.95,
        }, "下载敏感性指数 CSV")


def uncertainty():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_mcparam"):
        heading("蒙特卡洛模拟", "04  /  不确定性传播")
        bounds = _design("mc")
        n = st.number_input("模拟次数", min_value=100, max_value=100000,
                            value=5000, step=1000, key="mc_n")
        seed = _seed("mc")
        threshold = st.number_input("产流深阈值 (mm)", min_value=0., max_value=300.,
                                    value=50., step=1., format="%.1f", key="mc_threshold")

    with right, st.container(key="panel_mcresult"):
        heading("模拟产流深的分布")
        try:
            frame = _samples(bounds, n, seed)
        except ValueError as exc:
            st.info(str(exc))
            return
        r = frame.runoff
        lo, mid, hi = r.quantile([.05, .50, .95])
        exceed = int((r > threshold).sum())
        stats(("平均值", f"{r.mean():.2f}", "mm"), ("P5", f"{lo:.2f}", "mm"),
              ("中位数", f"{mid:.2f}", "mm"), ("P95", f"{hi:.2f}", "mm"))
        if r.max() - r.min() <= 1e-12:
            st.info(f"所有模拟的产流深均为 {mid:.2f} mm。可扩大输入范围，观察分布变化。")
        plot(distribution(r.to_numpy(), threshold), "frequency",
             f"产流深频率直方图，中位数 {mid:.2f} mm，超过阈值的样本占 {exceed/n:.2%}。")
        insight(f"{n:,} 次模拟中有 <b>{exceed:,}</b> 次产流深大于 {threshold:g} mm，"
                f"占 <b>{exceed/n:.2%}</b>。该比例只适用于当前输入假设。")
        st.caption("P5 和 P95 分别为第 5 和第 95 百分位数。柱高表示该区间的样本频率。")
        with st.expander("查看抽样明细（前 100 行）"):
            table(frame.head(100), {
                "pe": "净雨 (mm)", "wm": "容量 (mm)", "b": "曲线指数", "f": "蓄水比例",
                "runoff": "产流 (mm)", "gain": "增蓄 (mm)", "coefficient": "径流系数",
            })
            st.caption("蓄水比例用 0～1 表示。净雨为零时，径流系数留空。")
        _exports(frame, "monte_carlo", bounds, seed, {
            "n": n, "threshold_mm": threshold, "exceedance": "runoff > threshold_mm",
            "quantiles": [0.05, 0.50, 0.95], "quantile_method": "linear",
        }, "下载全部样本 CSV")
