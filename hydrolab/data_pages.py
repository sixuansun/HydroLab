"""批量情景和方法说明页面，供主应用的两个选项卡调用。"""

import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .batch import MAX_ROWS, run_batch
from .field import EVENTS, MODELS, SPLIT, validate
from .plots import GRAY, ORANGE, TEAL, style
from .ui import ROOT, download, heading, insight, number, plot, stats, table

_DOCS = ROOT / "docs"
_COLUMNS = {
    "case_id": "情景",
    "pe": "净雨量",
    "wm": "平均容量",
    "b": "指数 b",
    "f": "雨前比例",
    "runoff": "产流深",
    "delta_runoff": "产流差 ΔR",
    "gain": "新增蓄水",
    "coefficient": "径流系数",
    "saturated_fraction": "雨后蓄满面积比例",
}


_validate = st.cache_data(max_entries=1, show_spinner=False)(validate)


def _comparison(test, residual):
    fig = go.Figure()
    if residual:
        fig.add_hline(y=0, line_color=GRAY, line_dash="dot")
        fig.update_xaxes(title="事件开始日期")
        fig.update_yaxes(title="模拟 − 参照 (mm)")
    else:
        limit = test[["runoff_mm", *MODELS]].max().max() * 1.08
        fig.add_scatter(x=[0, limit], y=[0, limit], mode="lines", name="完全一致",
                        line=dict(color=GRAY, dash="dot"), hoverinfo="skip")
        fig.update_xaxes(title="流量分离得到的场次径流深 (mm)", rangemode="tozero")
        fig.update_yaxes(title="模拟产流深 (mm)", rangemode="tozero")
    for key, color, symbol in [("xaj", TEAL, "circle"), ("uniform", ORANGE, "diamond-open")]:
        fig.add_scatter(x=test.date if residual else test.runoff_mm,
                        y=test[key + "_error"] if residual else test[key],
                        mode="markers", name=MODELS[key], text=test.event_id + " · " + test.group,
                        marker=dict(color=color, symbol=symbol, size=9), cliponaxis=False,
                        hovertemplate="%{text}<br>%{x} → %{y:.4f} mm<extra>%{fullData.name}</extra>")
    return style(fig, 380)


@st.fragment
def _field():
    st.markdown("用卢森堡 Weierbach 小流域的降雨、雨前土壤含水量和出口流量，"
                "检验蓄水容量的空间差异能否改善场次径流深估计。")
    st.caption("数据源为 [Hissler 等 / LIST，2020，WEC v2](https://doi.org/10.5281/zenodo.4537700)。"
               "本项目按 CC BY-NC 4.0 使用筛选和换算后的数据，仅供非商业教学研究。")
    try:
        events, scores = _validate(pd.read_csv(EVENTS))
    except (OSError, ValueError, KeyError) as exc:
        st.error(f"实测事件表无法读取或校验失败。{exc}")
        return
    test = events[events.period == "验证"]
    xaj, baseline = scores[scores.subset == "验证"].itertuples()
    stats(("率定事件", len(events) - len(test), "场"), ("留出验证", len(test), "场"),
          ("新安江 MAE", number(xaj.mae_mm, 4), "mm"), ("均匀对照 MAE", number(baseline.mae_mm, 4), "mm"))
    st.caption(f"以 {SPLIT} 为界，仅用之前的事件确定参数。雨前含水量的率定期 P5～P95 映射到 f 的 10%～90%，"
               "两端截断。按率定期中位数分组，低于中位数为偏干。")
    view = st.radio("验证期图表", ["参照与模拟", "逐场残差"], horizontal=True, key="field_view")
    plot(_comparison(test, view == "逐场残差"), "field_comparison", "验证期两种模型的" + view)
    if not test.uniform.any():
        insight("所有验证事件的净雨都未超过均匀对照的蓄水亏缺，对照均给出零径流。"
                "这限制了比较的解释力。实验报告另用固定径流系数作参照。")
    table(scores, {"subset": "样本", "model": "模型", "n": "场数", "wm": "WM", "mae_mm": "MAE",
                   "rmse_mm": "RMSE", "bias_mm": "平均偏差", "pbias_pct": "PBIAS (%)", "nse": "NSE"})
    st.caption("水深单位为 mm，偏差为正表示高估。净雨和参照径流深分别受蒸散估计、基流分离及退水窗口影响。"
               "这里只比较选定场次的径流深，不能据此预报洪峰。")
    with st.container(horizontal=True):
        download(events, "field-events", "下载逐场输入、模拟与残差")
        download(scores, "field-scores", "下载率定参数与分组评分")
    _document("数据来源、筛选与处理方法", "weierbach.md")


def batch_page():
    with st.expander("实测流域验证 · Weierbach 小流域", on_change="rerun") as panel:
        if panel.open:
            _field()
    with st.container(key="panel_batch"):
        heading("批量情景计算", "05  /  数据实验")
        sample = (ROOT / "examples" / "scenarios.csv").read_bytes()
        file_col, format_col = st.columns([5, 6], gap="large")
        with file_col:
            uploaded = st.file_uploader(
                "上传 CSV 替换示例，移除文件可恢复示例",
                type="csv", key="batch_input", max_upload_size=5,
            )
            st.download_button(
                "下载示例模板", lambda: b"\xef\xbb\xbf" + sample.removeprefix(b"\xef\xbb\xbf"),
                "HydroLab-scenarios.csv", "text/csv", icon=":material/download:",
                key="batch_template", on_click="ignore",
            )
        with format_col:
            st.markdown(
                "**每行代表独立情景，蓄水量不跨行传递。**\n\n"
                "净雨量 `pe` ≥ 0，平均蓄水容量 `wm` > 0，单位均为 mm。"
                "曲线指数 `b` ≥ 0，雨前蓄水比例 `f` 取 0 至 1，55% 填 0.55。"
                "可省略编号列 `case_id`，程序将按行编号。"
            )
            st.caption(f"英文逗号分隔，UTF-8 或 GB18030 编码，最多 {MAX_ROWS:,} 行数据。")
        try:
            cases = run_batch(sample if uploaded is None else uploaded.getvalue())
        except ValueError as exc:
            st.error(f"本次未计算。{exc}")
            st.caption("若使用导出的结果表，请只保留 pe、wm、b、f 和可选的 case_id 列。编号请用文字或数字开头。")
            return

        residual = cases.residual.abs().max()
        stats(
            ("示例情景" if uploaded is None else "上传情景", f"{len(cases):,}", "组"),
            ("最小产流深", number(cases.runoff.min()), "mm"),
            ("最大产流深", number(cases.runoff.max()), "mm"),
            ("最大绝对水量平衡残差", f"{residual:.2e}" if residual else "0", "mm"),
        )
        st.caption("ΔR 为相对均匀对照的额外产流深。水深单位为 mm，比例和系数用小数表示。净雨为零时，径流系数无定义。")
        table(cases[list(_COLUMNS)], _COLUMNS)
        if uploaded is None:
            insight("对照前 3 行，同为 80 mm 净雨，雨前蓄水比例从 20% 增至 90% 时，"
                    "产流深从 13.30 mm 增至 69.00 mm。第 4 行为偏干情景的均匀蓄水对照。")
        download(cases, "batch-results", "下载完整计算结果 CSV")
        st.caption("结果文件另含期初与期末蓄水量、临界净雨量、全域蓄满临界比例、"
                   "均匀对照产流深及逐行水量平衡残差。")


def _document(title, filename):
    """仅在展开时读取同版本的说明，避免离线时跳转到远端旧稿。"""
    with st.expander(title, on_change="rerun") as panel:
        if not panel.open:
            return
        source = (_DOCS / filename).read_text(encoding="utf-8")
        # Markdown 中的相对路径只在仓库中有效。正文保留链接文字，图用本地文件。
        source = re.sub(r"(?<!!)\[([^\]]+)\]\([^)]+\)", r"\1", source)
        for i, part in enumerate(re.split(r"^!\[.*?\]\((\w+\.svg)\)$", source, flags=re.M)):
            if i % 2:
                st.image(str(_DOCS / part), width="stretch")
            else:
                st.markdown(part, anchors=False)


def methods():
    with st.container(key="panel_methods"):
        heading("从净雨量到产流深", "06  /  方法与适用范围")
        insight("蓄水容量较小的区域可以先蓄满、先产流。全域蓄满的临界值对应容量最大的地点刚好蓄满。")
        st.markdown(
            r"本实验采用《水文气象学》第五章第 5.2 节式（7）至（13）。"
            r"输入的净雨量 $P_E$ 已扣除本时段蒸发，假定其非负且在全流域均匀分布。"
            r"输出 $R$ 表示该时段的流域平均产流深，水深单位均为 mm。"
        )
        left, right = st.columns(2, gap="large")
        with left:
            st.markdown("**容量分布与雨前状态 · 式（7）至（12）**")
            st.markdown(
                r"记平均蓄水容量为 $W_M$，最大点容量为 $M=(1+b)W_M$。"
                r"当 $b>0$ 时，点容量不超过 $c$ 的面积比例为"
            )
            st.latex(r"\alpha(c)=1-(1-c/M)^b,\quad 0\le c\le M")
            st.markdown(
                r"雨前蓄水比例 $f=W_0/W_M$ 表示平均容量已利用的份额。"
                r"先换算为等效填充水深 $a$，再用 $\alpha(a)$ 求雨前蓄满的面积比例。"
            )
            st.latex(r"a=M\left[1-(1-f)^{1/(1+b)}\right]")
        with right:
            st.markdown("**分区产流与水量平衡 · 式（13）**")
            st.markdown(
                r"填充水深从 $a$ 升至 $a+P_E$，新增净雨在已蓄满区域形成径流。"
                r"当 $c\ge M$ 时令 $\alpha(c)=1$。"
            )
            st.latex(r"R=\int_a^{a+P_E}\alpha(c)\,\mathrm{d}c")
            st.markdown(
                r"当 $P_E\ge M-a$ 时，全域蓄满，$R=P_E-W_M(1-f)$。"
                r"当 $b=0$ 时各点容量相同，采用均匀对照。"
            )
            st.latex(r"R_{\rm uni}=\max\{0,P_E-W_M(1-f)\}")
        st.caption("水量平衡残差为净雨量减去产流深和蓄水增量。接近零说明收支闭合，"
                   "预测能力还需用独立观测检验。")
        with st.expander("对照实验一　蓄水容量不均匀会多产生多少径流？"):
            st.markdown(
                r"在“产流模拟”中选“产流差 ΔR”。保持净雨量、平均容量和雨前比例相同，计算 "
                r"$\Delta R=R(b)-R_{\rm uni}$。下图中，均匀对照刚好蓄满时，产流差达到峰值。"
                r"再提高雨前比例，直到两个流域都蓄满，产流差降至零。"
            )
            st.image(str(_DOCS / "mechanism.svg"), width="stretch")
            st.caption("在“参数响应”中选择净雨量 × 雨前蓄水比例，查看两条蓄满临界线如何随净雨量变化。")
        with st.expander("对照实验二　哪些输入主导产流差异？"):
            st.markdown("在“敏感性分析”中保持基准样本量 1,024、种子 2026，比较四项均变化和固定净雨 80 mm。"
                        "各组指数以本组响应的方差为分母。还可切换至净雨径流系数，或勾选二阶交互分析。")
            st.image(str(_DOCS / "comparison.svg"), width="stretch")
        with st.expander("对照实验三　雨前干湿状态怎样改变产流分布？"):
            st.markdown("在“不确定性分析”中选择雨前偏干，对照情景选雨前偏湿。"
                        "两组仅改变雨前蓄水比例范围（10%～40% 和 60%～90%）。"
                        "用种子 2026 各抽取 5,000 组输入，全域蓄满的样本分别占 7.94% 和 63.26%。"
                        "该比例统计雨后整个流域都已蓄满的模拟次数，与单次模拟中蓄满的面积比例含义不同。")
        st.markdown(
            "**适用范围**　模型仅计算单一净雨时段，未模拟连续亏水、三水源分割和河道汇流。"
            "教学示例采用假设参数。“批量实验”中的 Weierbach 案例单独率定，验证场次径流深，不能直接用于洪峰预报。"
        )
        _document("公式推导与检验", "methods.md")
        _document("对照实验与复现代码", "experiment.md")
        st.markdown(
            "[新安江模型文献](https://doi.org/10.1016/0022-1694%2892%2990096-E)　·　"
            "[SALib 灵敏度分析指南](https://salib.readthedocs.io/en/latest/user_guide/basics_with_interface.html)"
        )
