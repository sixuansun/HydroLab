"""Weierbach 场次产流对照。按日期留出后期事件，所有参数只由前期确定。"""
from pathlib import Path

import numpy as np
import pandas as pd

from .model import runoff

EVENTS = Path(__file__).resolve().parents[1] / "examples" / "weierbach.csv"
SPLIT = "2018-01-01"
MODELS = {"xaj": "新安江模型", "uniform": "均匀对照"}


def metrics(observed, predicted):
    """总量偏差以高估为正。参照恒定或总量为零时，对应指标留空。"""
    obs = np.asarray(observed, float)
    error = np.asarray(predicted, float) - obs
    sse = error @ error
    variance = np.sum((obs - obs.mean()) ** 2)
    return dict(n=len(obs), mae_mm=np.abs(error).mean(), rmse_mm=np.sqrt(sse / len(obs)),
                bias_mm=error.mean(), pbias_pct=100 * error.sum() / obs.sum() if obs.sum() else np.nan,
                nse=1 - sse / variance if np.ptp(obs) > 0 else np.nan)


def _fit(train):
    # 新安江网格包含均匀对照所在的第 0 行。只广播一次，共用候选预测。
    capacities = np.arange(20, 251, 2)
    exponents = np.r_[0., np.geomspace(.001, 1.5, 61)]
    predicted = runoff(train.net_mm.to_numpy(), capacities[:, None],
                       exponents[:, None, None], train.f.to_numpy())
    loss = np.mean((predicted - train.runoff_mm.to_numpy()) ** 2, axis=-1)
    i, j = np.unravel_index(loss.argmin(), loss.shape)
    return {"xaj": (capacities[j], exponents[i]), "uniform": (capacities[loss[0].argmin()], 0.)}


def validate(events):
    """返回两种模型对同一批事件的预测、残差和分组评分。"""
    data = events.sort_values("date").reset_index(drop=True)
    train = pd.to_datetime(data.date) < pd.Timestamp(SPLIT)
    if data.event_id.duplicated().any() or data.event_id.isna().any() or data.date.isna().any():
        raise ValueError("事件编号必须唯一，编号和日期不能为空。")
    values = data[["rain_mm", "net_mm", "moisture", "runoff_mm"]].to_numpy(float)
    if (not np.isfinite(values).all() or (values < 0).any() or (data.moisture > 1).any()
            or (data.net_mm > data.rain_mm).any()):
        raise ValueError("事件水深或土壤含水量缺失或超出范围。")
    if train.sum() < 2 or train.all():
        raise ValueError("需要至少两场率定事件和一场独立验证事件。")
    low, middle, high = data.loc[train, "moisture"].quantile([.05, .5, .95])
    if low == high:
        raise ValueError("率定期雨前含水量缺少变化，无法换算雨前蓄水比例。")
    data["f"] = np.interp(data.moisture, [low, high], [.1, .9])
    data["period"] = np.where(train, "率定", "验证")
    data["group"] = np.where(data.moisture < middle, "偏干", "偏湿")
    rows = []
    for key, (wm, b) in _fit(data[train]).items():
        data[key] = runoff(data.net_mm, wm, b, data.f)
        data[key + "_error"] = data[key] - data.runoff_mm
        for label, mask in [("率定", train), ("验证", ~train),
                            ("验证·偏干", ~train & (data.group == "偏干")),
                            ("验证·偏湿", ~train & (data.group == "偏湿"))]:
            if mask.any():
                rows.append(dict(subset=label, model=MODELS[key], wm=wm, b=b,
                                 **metrics(data.runoff_mm[mask], data[key][mask])))
    return data, pd.DataFrame(rows).sort_values("subset", kind="stable", ignore_index=True)


if __name__ == "__main__":
    _, results = validate(pd.read_csv(EVENTS))
    print(results.to_string(index=False))
