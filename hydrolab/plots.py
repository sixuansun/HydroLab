"""构建可独立导出的 Plotly 图。内部比例用 0–1，横纵轴上的蓄水比例用百分数。"""
import numpy as np
import plotly.graph_objects as go
from scipy.optimize import brentq

from .model import evaluate

INK = "#18394f"
TEAL = "#007e78"
ORANGE = "#c86524"
GRID = "#e6edef"
GRAY = "#587181"
FONT = '"Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif'
AXIS = {"pe": "净雨量 PE (mm)", "wm": "平均蓄水容量 WM (mm)", "b": "曲线指数 b", "f": "雨前蓄水比例 f (%)"}
SHORT = {"pe": "净雨量", "wm": "蓄水容量", "b": "曲线指数", "f": "雨前蓄水比例"}
SCALE = ["#e7f5ed", "#99dbcf", "#44b7ad", "#138484", "#105776", "#0b294e"]


def style(fig, height=350):
    fig.update_layout(
        font=dict(family=FONT, color=INK, size=13), height=height,
        margin=dict(t=18, l=16, r=20, b=12), hovermode="closest",
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font_size=12),
        hoverlabel=dict(bgcolor="white", font_size=13, font_family=FONT),
        paper_bgcolor="white", plot_bgcolor="white", template="none",
    )
    for update in (fig.update_xaxes, fig.update_yaxes):
        update(automargin=True, gridcolor=GRID, zeroline=False, tickfont_color=GRAY,
               title_font_size=13, title_standoff=10, nticks=6, linecolor="#c7d7dc")
    return fig


def response(params, z, delta=False):
    threshold = float(z["critical_fraction"]) * 100
    f = params["f"] * 100
    # 均匀对照恰好蓄满时 ΔR 最大。若 PE ≥ WM，则峰值位于 f=0。
    peak = max(0, 1 - params["pe"]/params["wm"]) * 100
    x = np.unique(np.r_[np.linspace(0, 100, 251), threshold, f, peak])
    vals = evaluate(**{**params, "f": x / 100})
    fig = go.Figure()
    metric = "delta_runoff" if delta else "runoff"
    series = [
        ("runoff", "新安江模型", dict(color=TEAL, width=3.3)),
        ("uniform_runoff", "均匀蓄水对照", dict(color=ORANGE, width=2.1, dash="dash")),
    ]
    if delta:
        series = [(metric, "产流差 ΔR", dict(color=TEAL, width=3))]
    for key, name, line in series:
        fig.add_scatter(
            x=x, y=vals[key], name=name, mode="lines", line=line,
            fill="tozeroy" if delta else ("tonexty" if key == "uniform_runoff" else None),
            fillcolor="rgba(36,175,161,0.14)",
            hovertemplate="%{x:.4~f}% · %{y:.6~g} mm<extra>"+name+"</extra>",
        )
    maximum = vals[metric].max()
    if delta and maximum > 0:
        fig.add_scatter(x=[peak], y=[maximum], name=f"峰值 {maximum:.5g} mm（f ≈ {peak:.3f}%）",
                        mode="markers", marker=dict(size=11, color=ORANGE, symbol="diamond"),
                        cliponaxis=False, hovertemplate="%{x:.5~f}% · %{y:.6~g} mm<extra>峰值</extra>")
    fig.add_vline(x=threshold, line_color="#849bad", line_dash="dot", line_width=1.45)
    critical_label = (f"{threshold:.1f}%" if abs(threshold-round(threshold,1)) < 1e-10
                      else f"≈ {threshold:.3f}%")
    fig.add_annotation(x=threshold, y=.97, yref="paper", showarrow=False,
                       xanchor="right" if threshold>55 else "left",
                       xshift=-5 if threshold>55 else 5, bgcolor="rgba(255,255,255,.87)",
                       text=f"全域蓄满临界值 {critical_label}", font=dict(color=GRAY, size=12))
    fig.add_scatter(x=[f], y=[float(z[metric])], name="当前情景", mode="markers",
                    marker=dict(size=12, color=INK, line_width=2, line_color="white"),
                    cliponaxis=False, hovertemplate="%{x:.1f}% · %{y:.6~g} mm<extra>当前情景</extra>")
    fig.update_xaxes(title=AXIS["f"], range=[0, 100])
    fig.update_yaxes(title="产流差 ΔR (mm)" if delta else "产流深 R (mm)", range=[0, 1.12*maximum or 1])
    return style(fig, 325)


def capacity(params, z):
    """以等面积分位点绘图，面积分别表示雨前蓄水量和新增蓄水量。"""
    x = np.linspace(0, 1, 1001)
    b = params["b"]
    m = float(z["max_capacity"])
    y = m*(1-(1-x)**(1/b)) if b else np.full_like(x, m)
    a = m-float(z["critical_rain"])
    fig = go.Figure()
    for line, name, color, fill in [
        (np.minimum(y, a), "雨前蓄水", "#267e99", "rgba(37,116,156,.30)"),
        (np.minimum(y, a+params["pe"]), "雨后蓄水", TEAL, "rgba(21,173,151,.28)"),
        (y, "各点蓄水容量", INK, None),
    ]:
        fig.add_scatter(x=x*100, y=line, name=name, mode="lines", line=dict(width=2, color=color),
                        fill=("tozeroy" if not fig.data else "tonexty") if fill else None,
                        fillcolor=fill, hovertemplate="%{x:.1f}% · %{y:.2f} mm<extra>"+name+"</extra>")
    fig.update_xaxes(title="按蓄水容量从小到大排序的累计面积 (%)", range=[0,100])
    fig.update_yaxes(title="水深 (mm)", rangemode="tozero")
    return style(fig, 325)


def _grid_coordinate(name, axis):
    # b 轴步长为 0.015，奇数步的坐标需要三位小数。
    fmt = ".3f" if name == "b" else ".2f"
    return f"{AXIS[name]}  %{{{axis}:{fmt}}}"


def _boundary_points(frame, x, y, uniform):
    """沿一轴取样，反解另一轴。补上临界线与图框的交点，不改变导出网格。"""
    target = next(k for k in ("f", "pe", "wm") if k in (x, y))
    axis = y if target == x else x
    p = {k: frame[k].iat[0] for k in AXIS}

    def level(t):
        pe, wm, b, f = (t if k == axis else p[k] for k in ("pe", "wm", "b", "f"))
        power = 1 if uniform else 1 + b
        if target == "f":
            # 保留负值以找到 f=0 的交点，避免沿底边多画一段。
            return 1 - (pe / (wm * power)) ** power
        factor = power * (1 - f) ** (1 / power)
        return wm * factor if target == "pe" else pe / factor

    t = np.unique(frame[axis])
    values = np.broadcast_to(level(t), t.shape)
    lo, hi = frame[target].min(), frame[target].max()
    # 六种轴组合的临界值均单调，每条边至多有一个独立交点。
    keep = (lo <= values) & (values <= hi)
    points = list(zip(t[keep], values[keep]))
    for edge in (lo, hi):
        if values.min() < edge < values.max() and edge not in values:
            points.append((brentq(lambda v: level(v) - edge, t[0], t[-1]), edge))
    p[axis], p[target] = np.asarray(sorted(points)).reshape(-1, 2).T
    return p


def _boundaries(fig, frame, x, y, metric, surface):
    lines = [(True, "均匀对照蓄满", ORANGE, "dash"), (False, "新安江全域蓄满", "#95235a", "solid")]
    if frame.b.max() == 0 or frame.pe.max() == 0:
        lines = [(False, "两种模型同时蓄满", "#95235a", "solid")]
    for uniform, label, color, dash in lines:
        p = _boundary_points(frame, x, y, uniform)
        if len(p[x]) < 2:
            continue
        coords = {a: p[k] * (100 if k == "f" else 1) for a, k in (("x", x), ("y", y))}
        if surface:
            coords["z"] = evaluate(**p)[metric]
        trace = go.Scatter3d if surface else go.Scatter
        fig.add_trace(trace(**coords, mode="lines", name=label, showlegend=True, hoverinfo="skip",
                            line=dict(color=color, dash="solid" if surface else dash, width=7 if surface else 2.5)))


def grid(frame, x, y, metric, surface=False, boundaries=True):
    u = frame[x].unique() * (100 if x == "f" else 1)
    v = frame[y].unique() * (100 if y == "f" else 1)
    z = frame[metric].to_numpy().reshape(len(v), len(u))
    unit = "mm" if metric != "coefficient" else ""
    title = {"runoff":"产流深", "delta_runoff":"产流差 ΔR", "gain":"新增蓄水", "coefficient":"净雨径流系数"}[metric]
    kwargs = dict(x=u, y=v, z=z, colorscale=SCALE, colorbar=dict(title=unit, thickness=13, len=.9),
                  hovertemplate=(_grid_coordinate(x, "x") + "<br>" + _grid_coordinate(y, "y") +
                                 "<br>" + title + "  %{z:.6~g} " + unit + "<extra></extra>"))
    if surface:
        # 让与曲面等高的临界线可见，不人为抬高其 z 值。
        fig = go.Figure(go.Surface(**kwargs, opacity=.94, contours_z=dict(show=True, usecolormap=True,
                        project_z=True), lighting=dict(ambient=.85, diffuse=.6)))
        side = 1 if metric == "delta_runoff" else -1
        fig.update_layout(scene=dict(xaxis_title=AXIS[x], yaxis_title=AXIS[y],
                          zaxis_title=title+(" (mm)" if unit else ""),
                          camera_eye=dict(x=1.5*side, y=1.75*side, z=1.75)))
    else:
        fig = go.Figure(go.Heatmap(**kwargs, hoverongaps=False))
        fig.update_xaxes(title=AXIS[x], range=[u[0], u[-1]])
        fig.update_yaxes(title=AXIS[y], range=[v[0], v[-1]])
    if boundaries and frame.saturated_fraction.min() < 1:
        _boundaries(fig, frame, x, y, metric, surface)
    style(fig, 500 if surface else 465)
    if surface:
        fig.update_layout(legend=dict(y=-.02, yanchor="top"))
    return fig


def effects(frame):
    fig = go.Figure()
    names = [SHORT[i] for i in frame.parameter]
    for key, label, color in [("S1", "一阶效应 S₁", "#64bcb0"), ("ST", "总效应 Sₜ", "#165979")]:
        fig.add_bar(y=names, x=frame[key], name=label, orientation="h", marker_color=color,
                    error_x=dict(type="data", array=frame[key+"_conf"], color=INK, thickness=1.2, width=3),
                    customdata=frame[key+"_conf"],
                    hovertemplate="%{y}<br>%{x:.4f} ± %{customdata:.4f}<extra>"+label+"</extra>")
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title="Sobol 指数", rangemode="tozero")
    fig.update_layout(barmode="group", bargap=.35, bargroupgap=.12)
    return style(fig, 345)


def threshold_label(value):
    """与数值输入框一致，用可还原原值的最短十进制表示。"""
    if 0 < value < 1e-6:
        return np.format_float_scientific(value, trim="-", exp_digits=1)
    return np.format_float_positional(value, trim="-") if value else "0"


def interactions(pairs):
    """配对表只含变化输入。对角线无二阶估计，保持空白。"""
    active = set(pairs.parameter1) | set(pairs.parameter2)
    names = [k for k in SHORT if k in active]
    labels = [SHORT[k] for k in names]
    values = np.full((len(names), len(names)), np.nan)
    widths = np.full_like(values, np.nan)
    text = np.full(values.shape, "", dtype=object)
    for row in pairs.itertuples():
        i, j = names.index(row.parameter1), names.index(row.parameter2)
        values[i, j] = values[j, i] = row.S2
        widths[i, j] = widths[j, i] = row.S2_conf
        mark = " *" if abs(row.S2) <= row.S2_conf else ""
        text[i, j] = text[j, i] = f"{row.S2:.3g}" + mark
    limit = np.nanmax(np.abs(values)) or 1
    fig = go.Figure(go.Heatmap(
        x=labels, y=labels, z=values, zmin=-limit, zmax=limit, customdata=widths,
        colorscale=[ORANGE, "#f1f6f7", TEAL], colorbar=dict(title="S₂", thickness=12),
        text=text, texttemplate="%{text}", hoverongaps=False, xgap=2, ygap=2,
        hovertemplate="%{x} × %{y}<br>S₂ = %{z:.5~g} ± %{customdata:.5~g}<extra></extra>",
    ))
    fig.update_yaxes(autorange="reversed")
    return style(fig, 90 + 65 * len(names))


def mark_threshold(fig, threshold):
    lo, hi = fig.layout.xaxis.range
    if lo <= threshold <= hi:
        fig.add_vline(x=threshold, line_color=ORANGE, line_dash="dash",
                      annotation_text=f"阈值 {threshold_label(threshold)} mm", annotation_font_color=ORANGE,
                      annotation_position="top left" if threshold > (lo + hi)/2 else "top right")


def distribution(r, threshold=None, comparison=None, *, cumulative=False):
    """两组共用横轴与分箱，按各自的样本数计算频率或经验累积分布。"""
    groups = [("当前情景", r, TEAL)]
    if comparison is not None:
        groups.append(("对照情景", comparison, "#5878b5"))
    fig = go.Figure()
    lo = min(np.min(v) for _, v, _ in groups)
    hi = max(np.max(v) for _, v, _ in groups)
    if cumulative:
        pad = .5 if hi - lo <= 1e-12 else (hi - lo) * .02
        lo, hi = lo - pad, hi + pad
        for name, values, color in groups:
            points, counts = np.unique(values, return_counts=True)
            # 重复水深只跳一次，两端补到相同横轴边界。
            fig.add_scatter(x=np.r_[lo, points, hi],
                            y=np.r_[0., counts.cumsum() / len(values) * 100, 100.],
                            mode="lines", line=dict(color=color, shape="hv"), name=name,
                            showlegend=len(groups)>1,
                            hovertemplate="R ≤ %{x:.6~g} mm<br>"+name+"累计频率 %{y:.6~g}%<extra></extra>")
    else:
        edges = np.histogram_bin_edges([lo, hi], bins=45)
        lo, hi = edges[0], edges[-1]
        x = (edges[1:]+edges[:-1])/2
        # 柱宽比 0.01 mm 还小时，按实际箱宽设置悬浮区间的小数位数。
        decimals = max(2, int(np.ceil(-np.log10(edges[1]-edges[0])))+1)
        interval = ("%{customdata[0]:."+str(decimals)+"f} – %{customdata[1]:."+str(decimals)+"f} mm")
        for name, values, color in groups:
            counts, _ = np.histogram(values, bins=edges)
            fig.add_bar(x=x, y=counts/len(values)*100, name=name, marker_color=color,
                        customdata=np.c_[edges[:-1],edges[1:]], showlegend=len(groups)>1,
                        hovertemplate=interval+"<br>"+name+"频率 %{y:.4~g}%<extra></extra>")
        fig.update_layout(bargap=.06, barmode="group")
    fig.update_xaxes(title="模拟产流深 R (mm)", range=[lo, hi])
    fig.update_yaxes(title="累计频率 (%)" if cumulative else "样本频率 (%)", rangemode="tozero")
    if threshold is not None:
        mark_threshold(fig, threshold)
    return style(fig, 330)
