"""批量情景和方法说明页面，供主应用的两个选项卡调用。"""

import streamlit as st

from .batch import MAX_ROWS, run_batch
from .ui import ROOT, download, heading, insight, number, stats, table

_DOCS = "https://github.com/sixuansun/HydroLab/blob/main/docs"
_COLUMNS = {
    "case_id": "情景",
    "pe": "净雨量",
    "wm": "平均容量",
    "b": "指数 b",
    "f": "雨前比例",
    "runoff": "产流深",
    "gain": "新增蓄水",
    "coefficient": "径流系数",
    "saturated_fraction": "雨后蓄满面积比例",
}


def batch_page():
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
                "下载示例模板", b"\xef\xbb\xbf" + sample.removeprefix(b"\xef\xbb\xbf"),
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
            st.caption("请对照示例模板修改后重新上传。编号请用文字或数字开头。")
            return

        residual = cases.residual.abs().max()
        stats(
            ("示例情景" if uploaded is None else "上传情景", f"{len(cases):,}", "组"),
            ("最小产流深", number(cases.runoff.min()), "mm"),
            ("最大产流深", number(cases.runoff.max()), "mm"),
            ("最大绝对水量平衡残差", f"{residual:.2e}" if residual else "0", "mm"),
        )
        st.caption("水深单位为 mm，比例和系数用小数表示。净雨为零时，径流系数无定义。")
        table(cases[list(_COLUMNS)], _COLUMNS)
        if uploaded is None:
            insight("对照前 3 行，同为 80 mm 净雨，雨前蓄水比例从 20% 增至 90% 时，"
                    "产流深从 13.30 mm 增至 69.00 mm。第 4 行为偏干情景的均匀蓄水对照。")
        download(cases, "batch-results", "下载完整计算结果 CSV")
        st.caption("结果文件另含期初与期末蓄水量、临界净雨量、全域蓄满临界比例、"
                   "均匀对照产流深及逐行水量平衡残差。")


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
        with st.expander("如何设计对照实验、解读敏感性与不确定性？"):
            st.markdown(
                "**响应曲面**　固定平均蓄水容量和曲线指数，改变净雨量与雨前蓄水比例。"
                "比较各情景的产流深，再将指数改为 0，观察空间差异如何影响产流。\n\n"
                "**Sobol 分析**　假设变化的输入相互独立且服从均匀分布。"
                "一阶指数描述单个输入独立解释的产流方差比例，总效应还包含交互作用。"
                "将净雨量固定为 80 mm，可研究同一场雨下哪些输入更重要。"
                "各组的分母为该组的产流方差，比较时应同时检查输入范围。\n\n"
                "**蒙特卡洛模拟**　记录输入区间、抽样数和种子。"
                "P5 至 P95 表示模拟结果中间 90% 的范围，仅描述设定分布下的产流差异。"
            )
        st.markdown(
            "**适用范围**　模型仅计算单一净雨时段，未模拟连续亏水、三水源分割和河道汇流。"
            "示例采用假设参数，未经实测流域率定，不能直接用于出口流量或洪峰预报。"
        )
        st.markdown(
            f"[公式推导与检验]({_DOCS}/methods.md)　·　[对照实验与复现代码]({_DOCS}/experiment.md)　·　"
            "[新安江模型文献](https://doi.org/10.1016/0022-1694%2892%2990096-E)　·　"
            "[SALib 灵敏度分析指南](https://salib.readthedocs.io/en/latest/user_guide/basics_with_interface.html)"
        )
