"""从 WEC v2.0 原始记录重建场次及审计表，口径和许可见 docs/weierbach.md。"""
from datetime import timedelta
from hashlib import md5
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
RAW = OUT.parent / ".local" / "weierbach"
H = timedelta(hours=1)
SPLIT = pd.Timestamp("2018-01-01")
AREA = 450_000  # m²
FILES = {
    "rain": ("Weierbach_rainfall_Holtz_2009-2019.xlsx", "3aa7147a52efe270c14a53f193b6dc73"),
    "flow": ("Weierbach_stream discharge_2009-2019.xlsx", "35941bc4809afb2c7d8efa9eeb79b87c"),
    "soil": ("Weierbach_soil-volumetric water content_2010-2019_v2.xlsx", "30e2cb3be36740200f88f9f2e64a5b95"),
    "air": ("Weierbach_air-temperature and humidity_2012-2019_v2.xlsx", "08790bdd20b7bdc359241a2353c94fcf"),
}


def records(key, sheets=(0,)):
    """按 Zenodo 提供的文件摘要核对版本，保留无时区原始时间。"""
    from python_calamine import CalamineWorkbook

    name, checksum = FILES[key]
    path = RAW / name
    if path.exists():
        data = path.read_bytes()
    else:
        url = f"https://zenodo.org/api/records/4537700/files/{quote(name)}/content"
        with urlopen(url, timeout=180) as response:
            data = response.read()
    if md5(data, usedforsecurity=False).hexdigest() != checksum:
        raise ValueError(f"{name} 与 Zenodo 版本不符")
    if not path.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    book = CalamineWorkbook.from_path(str(path))
    frames = []
    for sheet in sheets:
        table = pd.DataFrame(book.get_sheet_by_index(sheet).to_python()[3:])
        table.index = pd.to_datetime(table.pop(0)).dt.round("min")
        table = table.loc["2014-08":].apply(pd.to_numeric, errors="coerce")
        frames.append(table)
    return pd.concat(frames, axis=1)


def observations():
    rain = records("rain")[1]
    # 2016 起改为每 10 分钟记录。缺一个时次就把整小时标缺。
    groups = rain.resample("h").agg(["sum", "count"])
    hourly = groups["sum"].where(groups["count"] == np.where(groups.index.year < 2016, 4, 6))
    flow = records("flow")[1].asfreq("15min")
    temp = records("air")[1].asfreq("15min")
    soil = records("soil", (1, 2, 3, 5, 6)).mean(axis=1, skipna=False).asfreq("30min")
    return hourly, flow, temp, soil


def hourly_et(temp):
    """按 FAO-56 式 21、52 估算日参考蒸散量，均摊到小时。"""
    daily = temp.resample("D").agg(["max", "min", "count"])
    phase = 2 * np.pi * daily.index.dayofyear.to_numpy() / 365
    lat = np.deg2rad(49.83)
    dr = 1 + 0.033 * np.cos(phase)
    dec = 0.409 * np.sin(phase - 1.39)
    angle = np.arccos(-np.tan(lat) * np.tan(dec))
    ra = 1440 / np.pi * 0.0820 * dr * (
        angle * np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.sin(angle)
    )
    mean = (daily["max"] + daily["min"]) / 2
    et = 0.0023 * (mean + 17.8) * np.sqrt(daily["max"] - daily["min"]) * 0.408 * ra
    return et.where(daily["count"] == 96) / 24


def depth(q, start_flow, end_flow):
    """线性基流上方的流量积分，m³/s × s ÷ m² × 1000 → mm。"""
    excess = np.maximum(q.to_numpy() - np.linspace(start_flow, end_flow, len(q)), 0)
    return np.trapezoid(excess, dx=900) * 1000 / AREA


def events(rain, flow, temp, soil):
    et = hourly_et(temp).reindex(rain.index, method="ffill")
    wet = rain[rain > 0]
    for _, storm in wet.groupby(wet.index.to_series().diff().gt(24 * H).cumsum()):
        start, stop = storm.index[0], storm.index[-1] + H
        if start < pd.Timestamp("2014-09-01"):
            continue
        end = stop + 48 * H
        total = storm.sum()
        row = dict(event_id=f"W{start:%Y%m%d%H}", date=start.date(), start=start, stop=stop,
                   end=end, rain_mm=total)
        flags = []
        if start < SPLIT <= end:
            flags.append("cross_split")
        if total < 2:
            flags.append("small")
        if stop - start > 96 * H:
            flags.append("long")
        if end > rain.index[-1] or rain.loc[start - 24 * H:end].isna().any():
            flags.append("rain_gap")
        if rain.loc[stop:end].gt(0).any():
            flags.append("overlap")
        if flow.loc[start - H:end].isna().any():
            flags.append("flow_gap")
        weather = temp.loc[start - 48 * H:stop]
        loss = et.loc[storm.index].sum(skipna=False)
        if weather.isna().any() or pd.isna(loss):
            flags.append("temp_gap")
        elif weather.min() < 1:
            flags.append("snow_risk")
        moisture = soil.loc[start - 6 * H:start].iloc[:-1].mean(skipna=False)
        if not 0 < moisture <= 1:
            flags.append("soil_gap")
        if not flags:
            # 首尾各用 4 个 15 分钟观测点，雨前基流只取降雨开始之前的数据。
            q = flow.loc[start:end]
            q0, q1 = flow.loc[start - H:start].iloc[:-1].mean(), q.iloc[-4:].mean()
            if q1 - q0 > max(0.0001, 0.5 * (q.max() - q0)):
                flags.append("recession")
            row.update(moisture=moisture, net_mm=max(0, total - loss),
                       net_elapsed_mm=max(0, total - et.loc[start:stop - H].sum()),
                       runoff_mm=depth(q, q0, q1), constant_mm=depth(q, q0, q0))
            later = stop + 72 * H
            if (later <= rain.index[-1] and not start < SPLIT <= later
                    and rain.loc[end:later].eq(0).all() and flow.loc[end:later].notna().all()):
                extended = flow.loc[start:later]
                row["extended_mm"] = depth(extended, q0, extended.iloc[-4:].mean())
        row["reason"] = "|".join(flags) or "ok"
        yield row


if __name__ == "__main__":
    audit = pd.DataFrame(events(*observations()))
    columns = ["event_id", "date", "rain_mm", "net_mm", "moisture", "runoff_mm"]
    selected = audit.loc[audit.reason == "ok", columns]
    for name, frame in (("weierbach", selected), ("weierbach_audit", audit)):
        frame.to_csv(OUT / f"{name}.csv", index=False, float_format="%.8f", lineterminator="\n")
    print(f"{len(selected)} / {len(audit)} events")
