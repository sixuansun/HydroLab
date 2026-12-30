"""全局敏感性与不确定性实验页面。"""
import json

import numpy as np
import pandas as pd
import streamlit as st

from .experiments import PRESETS, monte_carlo, sobol_indices, sobol_settings, summarize_samples
from .plots import SHORT, distribution, effects, interactions, mark_threshold, threshold_label
from .ui import download, heading, insight, number, plot, stats, table


THRESHOLD_TOLERANCE_MM = 1e-12
RESPONSES = {"runoff": "产流深", "coefficient": "净雨径流系数"}
INDEX_LABELS = {
    "n": "N", "seed": "随机种子", "parameter": "输入", "S1": "一阶", "ST": "总效应",
    "S1_conf": "一阶半宽", "ST_conf": "总效应半宽", "parameter1": "输入一",
    "parameter2": "输入二", "S2": "二阶 S₂", "S2_conf": "95% 置信半宽",
}
_indices = st.cache_data(max_entries=12, show_spinner=False)(sobol_indices)


# 两组各保留当前样本及收敛对照所用的三组种子。
@st.cache_data(max_entries=8, show_spinner=False)
def _samples(bounds, n, seed):
    frame = monte_carlo(bounds, n, seed)
    return frame, summarize_samples(frame)


@st.cache_data(max_entries=6, show_spinner=False)
def _distribution(bounds, compare, n, seed, cumulative, _values, _reference):
    # 两组数组由前四项唯一确定，不重复散列大样本。每次读取都得到独立的图。
    return distribution(_values, comparison=_reference, cumulative=cumulative)


def count_exceedances(runoff, threshold):
    """严格超阈次数。水深以 mm 计，浮点舍入容差内视为相等。"""
    difference = np.asarray(runoff, dtype=float) - threshold
    return int(np.count_nonzero(difference > THRESHOLD_TOLERANCE_MM))


def _design(key):
    design = st.radio("实验设计", [*PRESETS, "自定义范围"], key=key + "_design")
    if design == "自定义范围":
        st.caption("拖动区间两端调节范围。将两端合并即可固定该输入。")
        # 切回预设时 Streamlit 会回收滑块状态。两页分别保存最近一次自定义值。
        saved = st.session_state.get(key + "_ranges", {})
        pe = st.slider("净雨量 PE (mm)", 0, 300, saved.get("pe", (20, 120)), key=key + "_pe")
        wm = st.slider("平均蓄水容量 WM (mm)", 1, 300, saved.get("wm", (80, 160)), key=key + "_wm")
        b = st.slider("曲线指数 b", 0., 2., saved.get("b", (0.1, 0.6)), 0.01, key=key + "_b")
        f = st.slider("雨前蓄水比例 f (%)", 0, 100, saved.get("f", (10, 90)), key=key + "_f")
        st.session_state[key + "_ranges"] = {"pe": pe, "wm": wm, "b": b, "f": f}
        bounds = {"pe": pe, "wm": wm, "b": b, "f": (f[0]/100, f[1]/100)}
    else:
        bounds = PRESETS[design]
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
        "experiment": key, "bounds": bounds, "seed": seed,
        "distribution": "independent_uniform", "units": {
            "pe": "mm", "wm": "mm", "b": "1", "f": "fraction",
            "runoff": "mm", "gain": "mm", "coefficient": "fraction", "saturated_fraction": "fraction",
        }, **settings,
    }
    with st.container(horizontal=True):
        download(frame, key, label)
        st.download_button("下载实验设置 JSON", lambda: json.dumps(config, ensure_ascii=False, indent=2),
                           f"HydroLab-{key}.json", "application/json", key="json_" + key,
                           icon=":material/download:", on_click="ignore")


def _runs(key, n, seed, minimum):
    sizes = sorted([n, n // 2 if n >= 2 * minimum else 2 * n])
    seeds = [(seed + i) % 2**31 for i in range(3)]
    st.caption(f"样本量 {sizes[0]:,} 与 {sizes[1]:,}，种子 {', '.join(map(str, seeds))}。"
               "仅检查模拟结果随抽样的变化，不能检验实测精度。修改参数后请重新运行。")
    if st.button("运行收敛对照", key=key + "_convergence"):
        return sizes, seeds


def _sobol_convergence(bounds, n, seed, metric, second):
    plan = _runs("sa", n, seed, 256)
    if not plan:
        return
    sizes, seeds = plan
    main, pairs = {}, {}
    for size in sizes:
        for s in seeds:
            try:
                result = _indices(bounds, size, s, metric=metric, second_order=second)
            except ValueError as exc:
                st.warning(f"N = {size}，种子 {s}。{exc}")
                continue
            if second:
                main[size, s], pairs[size, s] = result
            else:
                main[size, s] = result
    for rows, key, label in [(main, "sobol", "一阶与总效应"), (pairs, "sobol_pairs", "二阶交互")]:
        if rows:
            data = pd.concat(rows, names=["n", "seed"]).reset_index(level=[0, 1])
            table(data.replace(SHORT), INDEX_LABELS)
            download(data.assign(response=metric, second_order=second), key + "_convergence",
                     f"下载{label}收敛对照 CSV")


def _dry_wet(n, seed, metric, second):
    frames = {}
    for name in ("雨前偏干", "雨前偏湿"):
        result = _indices(PRESETS[name], n, seed, metric=metric, second_order=second)
        frames[name] = result[0] if second else result
    st.caption("两组均使用预设范围、相同的 N 与种子，仅改变 f。"
               f"误差线为{RESPONSES[metric]}指数的 95% 置信半宽。分组基于独立均匀抽样假设，未使用实测事件。")
    data = pd.concat(frames, names=["scenario"]).reset_index(level=0)
    estimates = data[["S1", "ST"]].to_numpy()
    widths = data[["S1_conf", "ST_conf"]].to_numpy()
    limits = [min(0., (estimates - widths).min()) * 1.05, (estimates + widths).max() * 1.05]
    for column, (name, frame) in zip(st.columns(2), frames.items()):
        with column:
            low, high = PRESETS[name]["f"]
            st.markdown(f"**{name}**　f = {low:.0%}～{high:.0%}")
            fig = effects(frame)
            fig.update_xaxes(range=limits)
            plot(fig, "sobol_" + ("dry" if name == "雨前偏干" else "wet"),
                 f"{name}时各输入对{RESPONSES[metric]}的一阶和总效应。")
    download(data.assign(n=n, seed=seed, response=metric, second_order=second),
             "sobol_dry_wet", "下载干湿对照 CSV")


def sensitivity():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_saparam"):
        heading("Sobol 全局敏感性", "03  /  方差分解")
        bounds = _design("sa")
        metric = st.selectbox("分析指标", list(RESPONSES), format_func=RESPONSES.get, key="sa_metric")
        response = RESPONSES[metric]
        varying = [name for name, (lo, hi) in bounds.items() if lo < hi]
        d = len(varying)
        second = d >= 2 and st.checkbox("计算二阶交互 S₂", key="sa_second")
        if d < 2:
            st.caption("至少需要两项输入发生变化，才能估计二阶交互。")
        n = st.selectbox("基准样本量 N", [256, 512, 1024, 2048, 4096, 8192],
                         index=2, key="sa_n")
        seed = _seed("sa")
        settings = sobol_settings(d, n, seed, metric, second)
        st.caption(f"{d} 个变化输入 · 计划计算 {settings['evaluations']:,} 次")

    with right, st.container(key="panel_saresult"):
        heading(f"哪些因素主导{response}的变化？")
        try:
            result = _indices(bounds, n, seed, metric=metric, second_order=second)
        except ValueError as exc:
            st.info(str(exc))
            return
        frame, pairs = result if second else (result, None)
        active = frame[frame.parameter.isin(varying)]
        leader = active.loc[active.ST.idxmax()]
        name = SHORT[leader.parameter]
        # 区间重叠只用作排名提示，并非输入间的显著性检验。
        near = active[active.ST + active.ST_conf >= leader.ST - leader.ST_conf]
        if len(near) > 1:
            stats(*[(f"{SHORT[row.parameter]} Sₜ", number(row.ST, 4), "")
                    for row in near.itertuples()])
            names = "、".join(near.parameter.map(SHORT))
            summary = f"{names}的总效应估计接近，95% 置信区间重叠，暂不判断谁居首。"
        else:
            stats(("总效应估计最高", name, ""), ("该输入的一阶指数 S₁", number(leader.S1, 4), ""),
                  ("该输入的总效应 Sₜ", number(leader.ST, 4), ""))
            summary = f"在当前范围内，{name}的总效应估计最高。"
        plot(effects(frame), "sobol", f"各输入对{response}的 Sobol 指数。" + summary)
        if d == 1:
            subject = "产流" if metric == "runoff" else response
            insight(f"只有<b>{name}</b>发生变化，{subject}方差全部来自这一项。")
            st.caption("该输入的一阶和总效应均为 1，固定输入记为 0，无需重抽样。")
        else:
            insight(f"<b>{summary}</b>一阶指数衡量单个输入独立解释的{response}方差比例。"
                    "总效应还计入交互作用，各输入的总效应不能直接相加。")
            st.caption("误差线为 100 次自助重抽样得到的 95% 置信半宽。"
                       "固定输入记为 0，有限样本估计可能略超出 0～1。")
        with st.expander("查看指数及置信半宽"):
            table(frame.replace(SHORT), INDEX_LABELS)
        if second:
            heading("两项输入的交互贡献")
            plot(interactions(pairs), "sobol_pairs", "二阶交互指数。星号表示 95% 置信区间包含零。")
            st.caption("S₂ 只计这一对输入的交互。Sₜ − S₁ 包含该输入参与的所有交互。"
                       "星号 * 表示 95% 置信区间包含零，样本不足以明确区分该效应与零。")
            table(pairs.replace(SHORT), INDEX_LABELS)
            download(pairs, "sobol_pairs", "下载二阶交互 CSV")
        _exports(frame, "sobol", bounds, seed, settings, "下载敏感性指数 CSV")
        if st.toggle("并排比较雨前偏干与偏湿", key="sa_compare"):
            _dry_wet(n, seed, metric, second)
        with st.expander("当前情景的 Sobol 指数收敛对照"):
            _sobol_convergence(bounds, n, seed, metric, second)


def _rate(count, n):
    # 大样本中的一次事件也不能显示为 0.00%。
    return f"{count/n:.3%}" if n > 10000 else f"{count/n:.2%}"


def _mc_result(bounds, n, seed, threshold):
    frame, result = _samples(bounds, n, seed)
    result["exceedance_count"] = count_exceedances(frame.runoff, threshold)
    return frame, result


def _mc_convergence(bounds, compare, n, seed, threshold):
    plan = _runs("mc", n, seed, 100)
    if not plan:
        return
    sizes, seeds = plan
    groups = {st.session_state.mc_design: bounds}
    if compare in PRESETS:
        groups[compare] = PRESETS[compare]
    st.caption("同一种子下，小样本取大样本的前若干行。分位数单位为 mm，超阈率按当前阈值计算。")
    rows = []
    for s in seeds:
        for name, ranges in groups.items():
            frame, summary = _samples(ranges, sizes[-1], s)
            for size in sizes:
                sample = frame.head(size)
                result = summary if size == sizes[-1] else summarize_samples(sample)
                count = count_exceedances(sample.runoff, threshold)
                rows.append({"scenario": name, "seed": s, "n": size,
                             **result["runoff_quantiles_mm"], "exceedance_rate": count / size})
    data = pd.DataFrame(rows)
    table(data.assign(exceedance_rate=data.exceedance_rate * 100), {
        "scenario": "情景", "seed": "随机种子", "n": "模拟次数", "exceedance_rate": "超阈率 (%)",
    })
    download(data.assign(threshold_mm=threshold, threshold_tolerance_mm=THRESHOLD_TOLERANCE_MM),
             "monte_carlo_convergence", "下载分位数与超阈率收敛对照 CSV")


def uncertainty():
    left, right = st.columns([1, 2.15], gap="medium")
    with left, st.container(key="panel_mcparam"):
        heading("蒙特卡洛模拟", "04  /  不确定性传播")
        bounds = _design("mc")
        compare = st.selectbox("对照情景", ["不对比"] + [k for k, v in PRESETS.items() if v != bounds],
                               key="mc_compare", help="两组共用样本数、随机种子和阈值。")
        n = st.number_input("模拟次数", min_value=100, max_value=100000,
                            value=5000, step=1000, key="mc_n")
        seed = _seed("mc")
        # 17 位有效数字足以还原双精度值，前端的 %g 会去掉多余尾数。
        threshold = st.number_input("产流深阈值 (mm)", min_value=0., max_value=300.,
                                    value=50., step=1., format="%.17g", key="mc_threshold")
        st.caption("仅统计严格大于阈值的样本。差值在 10⁻¹² mm 以内视为相等，不计入超阈次数。")
        cumulative = st.radio("分布图", ["频率直方图", "经验累积分布"], horizontal=True,
                              key="mc_plot") == "经验累积分布"

    with right, st.container(key="panel_mcresult"):
        heading("模拟产流深的分布")
        frame, result = _mc_result(bounds, n, seed, threshold)
        r = frame.runoff
        q = result["runoff_quantiles_mm"]
        exceed = result["exceedance_count"]
        rate = _rate(exceed, n)
        reference = None
        if compare in PRESETS:
            other, ref = _mc_result(PRESETS[compare], n, seed, threshold)
            reference = other.runoff.to_numpy()
            result["comparison"] = {"name": compare, "bounds": PRESETS[compare], **ref}
            st.dataframe([{
                "情景": name, "平均值": number(row["runoff_mean_mm"]),
                **{k: number(v) for k, v in row["runoff_quantiles_mm"].items()},
                "全域蓄满": _rate(row["full_saturation_count"], n),
                "不产流": _rate(row["zero_runoff_count"], n),
                "超阈": _rate(row["exceedance_count"], n),
            } for name, row in [(st.session_state.mc_design, result), (compare, ref)]],
                hide_index=True, width="stretch")
            st.caption(f"首行为当前情景，第二行为对照情景（{compare}）。水深单位为 mm。")
        else:
            stats(("平均值", number(result["runoff_mean_mm"]), "mm"), ("P5", number(q["P05"]), "mm"),
                  ("中位数", number(q["P50"]), "mm"), ("P95", number(q["P95"]), "mm"))
        constant = not cumulative and reference is None and r.max() - r.min() <= THRESHOLD_TOLERANCE_MM
        if constant:
            st.info(f'本次抽样的产流深均为 {number(q["P50"])} mm。可扩大输入范围，观察分布变化。')
        else:
            fig = _distribution(bounds, compare, n, seed, cumulative, r.to_numpy(), reference)
            mark_threshold(fig, threshold)
            plot(fig, "ecdf" if cumulative else "frequency",
                 f"产流深{st.session_state.mc_plot}，当前情景超过阈值的样本占 {rate}。")
            if cumulative:
                st.caption("阶梯高度为产流深小于或等于横轴值的样本占比。超阈频率另按上述浮点容差计算。")
        full, zero = result["full_saturation_count"], result["zero_runoff_count"]
        insight(f"当前情景的 {n:,} 次模拟中有 <b>{exceed:,}</b> 次产流深大于 {threshold_label(threshold)} mm，"
                f"占 <b>{rate}</b>。全域蓄满 {full:,} 次（{_rate(full, n)}），不产流 {zero:,} 次（{_rate(zero, n)}）。")
        st.caption("P5 至 P95 表示模拟结果中间 90% 的范围。各比例仅适用于设定的输入分布，不能作为实际洪水概率。")
        with st.expander("查看抽样明细（前 100 行）"):
            table(frame.head(100), {
                "pe": "净雨 (mm)", "wm": "容量 (mm)", "b": "曲线指数", "f": "蓄水比例",
                "runoff": "产流 (mm)", "gain": "增蓄 (mm)", "coefficient": "径流系数",
                "saturated_fraction": "雨后蓄满面积比例",
            })
            st.caption("蓄水比例用 0～1 表示。净雨为零时，径流系数留空。")
        if reference is not None:
            download(other, "monte_carlo_reference", "下载对照样本 CSV")
        _exports(frame, "monte_carlo", bounds, seed, {
            "response": "runoff", "n": n, "threshold_mm": threshold, "threshold_tolerance_mm": THRESHOLD_TOLERANCE_MM,
            "exceedance": "runoff - threshold_mm > threshold_tolerance_mm",
            "quantiles": [0.05, 0.50, 0.95], **result,
        }, "下载当前样本 CSV")
        with st.expander("分位数与超阈率收敛对照"):
            _mc_convergence(bounds, compare, n, seed, threshold)
