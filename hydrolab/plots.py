"""构建可独立导出的 Plotly 图。内部比例用 0–1，横纵轴上的蓄水比例用百分数。"""
import numpy as np
import plotly.graph_objects as go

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


def response(params):
    z = evaluate(**params)
    threshold = float(z["critical_fraction"]) * 100
    f = params["f"] * 100
    x = np.unique(np.r_[np.linspace(0, 100, 251), threshold, f,
                        max(0, 1 - params["pe"]/params["wm"]) * 100])
    vals = evaluate(**{**params, "f": x / 100})
    fig = go.Figure()
    for key, name, line in [
        ("runoff", "新安江模型", dict(color=TEAL, width=3.3)),
        ("uniform_runoff", "均匀蓄水对照", dict(color=ORANGE, width=2.1, dash="dash")),
    ]:
        fig.add_scatter(
            x=x, y=vals[key], name=name, mode="lines", line=line,
            fill="tonexty" if key == "uniform_runoff" else None,
            fillcolor="rgba(36,175,161,0.14)",
            hovertemplate="%{x:.2f}% · %{y:.6~g} mm<extra>"+name+"</extra>",
        )
    fig.add_vline(x=threshold, line_color="#849bad", line_dash="dot", line_width=1.45)
    critical_label = (f"{threshold:.1f}%" if abs(threshold-round(threshold,1)) < 1e-10
                      else f"≈ {threshold:.3f}%")
    fig.add_annotation(x=threshold, y=.97, yref="paper", showarrow=False,
                       xanchor="right" if threshold>55 else "left",
                       xshift=-5 if threshold>55 else 5, bgcolor="rgba(255,255,255,.87)",
                       text=f"全域蓄满临界值 {critical_label}", font=dict(color=GRAY, size=12))
    fig.add_scatter(x=[f], y=[float(z["runoff"])], name="当前情景", mode="markers",
                    marker=dict(size=12, color=INK, line_width=2, line_color="white"),
                    cliponaxis=False, hovertemplate="%{x:.1f}% · %{y:.6~g} mm<extra>当前情景</extra>")
    fig.update_xaxes(title=AXIS["f"], range=[0, 100])
    fig.update_yaxes(title="产流深 R (mm)", range=[0, max(1, 1.12*params["pe"])])
    return style(fig, 325)


def capacity(params):
    """以等面积分位点绘图，面积分别表示雨前蓄水量和新增蓄水量。"""
    z = evaluate(**params)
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


def grid(frame, x, y, metric, surface=False):
    u = frame[x].unique() * (100 if x == "f" else 1)
    v = frame[y].unique() * (100 if y == "f" else 1)
    z = frame[metric].to_numpy().reshape(len(v), len(u))
    unit = "mm" if metric != "coefficient" else ""
    title = {"runoff":"产流深", "gain":"新增蓄水", "coefficient":"净雨径流系数"}[metric]
    kwargs = dict(x=u, y=v, z=z, colorscale=SCALE, colorbar=dict(title=unit, thickness=13, len=.9),
                  hovertemplate=AXIS[x]+"  %{x:.2f}<br>"+AXIS[y]+"  %{y:.2f}<br>"+title+
                  "  %{z:.6~g} "+unit+"<extra></extra>")
    if surface:
        fig = go.Figure(go.Surface(**kwargs, contours_z=dict(show=True, usecolormap=True,
                        project_z=True), lighting=dict(ambient=.85, diffuse=.6)))
        fig.update_layout(scene=dict(xaxis_title=AXIS[x], yaxis_title=AXIS[y],
                          zaxis_title=title+(" (mm)" if unit else ""), camera_eye=dict(x=1.45,y=-1.55,z=1.15)))
    else:
        fig = go.Figure(go.Heatmap(**kwargs, hoverongaps=False))
        fig.update_xaxes(title=AXIS[x], range=[u[0], u[-1]])
        fig.update_yaxes(title=AXIS[y], range=[v[0], v[-1]])
    return style(fig, 465)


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


def distribution(r, threshold):
    counts, edges = np.histogram(r, bins=45)
    x = (edges[1:]+edges[:-1])/2
    # 柱宽比 0.01 mm 还小时，按实际箱宽设置悬浮区间的小数位数。
    decimals = max(2, int(np.ceil(-np.log10(edges[1]-edges[0])))+1)
    interval = ("%{customdata[0]:."+str(decimals)+"f} – %{customdata[1]:."+str(decimals)+"f} mm")
    fig = go.Figure()
    fig.add_bar(x=x, y=counts/len(r)*100, width=.94*np.diff(edges), marker_color=TEAL,
                customdata=np.c_[edges[:-1],edges[1:]], showlegend=False,
                hovertemplate=interval+"<br>频率 %{y:.4~g}%<extra></extra>")
    if edges[0]<=threshold<=edges[-1]:
        fig.add_vline(x=threshold, line_color=ORANGE, line_dash="dash",
                      annotation_text=f"阈值 {threshold:g} mm", annotation_font_color=ORANGE,
                      annotation_position="top left" if threshold > x.mean() else "top right")
    fig.update_xaxes(title="模拟产流深 R (mm)")
    fig.update_yaxes(title="样本频率 (%)", rangemode="tozero")
    return style(fig, 330)
