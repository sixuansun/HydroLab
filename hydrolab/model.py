"""新安江模型的单时段蓄满产流计算。

依据《水文气象学》第五章 5.2 节式 (7)–(13)。假定净雨在流域上均匀，
不含不透水区、负净雨时段的蒸散发消耗、三水源分割及河道汇流。
"""

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]


class _State(NamedTuple):
    pe: Array
    wm: Array
    b: Array
    f: Array
    max_capacity: Array
    critical_rain: Array
    critical_fraction: Array
    rain_ratio: Array
    gain: Array
    runoff: Array


def _solve(pe: ArrayLike, wm: ArrayLike, b: ArrayLike, f: ArrayLike) -> _State:
    args = []
    for name, value in (("pe", pe), ("wm", wm), ("b", b), ("f", f)):
        if np.iscomplexobj(value):
            raise ValueError(f"{name} 必须为实数")
        a = np.asarray(value, dtype=np.float64)
        if not np.all(np.isfinite(a)):
            raise ValueError(f"{name} 含有缺失值或无穷值")
        args.append(a)
    pe, wm, b, f = np.broadcast_arrays(*args)
    if np.any(pe < 0):
        raise ValueError("pe 必须非负，请先扣除蒸发并单独处理亏水时段")
    if np.any(wm <= 0):
        raise ValueError("wm 必须大于 0")
    if np.any(b < 0):
        raise ValueError("b 必须非负")
    if np.any((f < 0) | (f > 1)):
        raise ValueError("f 必须在 [0, 1] 之间，请使用比例而非百分数")

    # 由式 (8)、(12) 求最大点蓄水容量 M 及完全蓄满所需的净雨深 M-a。
    with np.errstate(over="ignore"):
        maximum = wm * (1.0 + b)
    if not np.all(np.isfinite(maximum)):
        raise ValueError("wm 与 b 的组合超出浮点数表示范围")
    threshold = maximum * np.power(1.0 - f, 1.0 / (1.0 + b))
    ratio = np.minimum(pe, maximum) / maximum
    critical_f = 1.0 - np.power(ratio, 1.0 + b)
    deficit = wm * (1.0 - f)

    # x=PE/(M-a)。雨前已蓄满时令 x=1，超过门槛后新增降水全部产流。
    x = np.divide(
        np.minimum(pe, threshold), threshold, out=np.ones_like(pe), where=threshold > 0
    )
    # 临界比例接近 1 时，反算 M-a 会损失有效数字，直接比较 f 保留边界。
    x = np.where(f >= critical_f, 1.0, x)

    # 式 (13) 等价于 ΔW=(WM-W)·[1-(1-x)^(1+b)]。
    # log1p/expm1 避免微量雨时两个接近 1 的数相减。x=1 单独处理。
    log_rest = np.log1p(-x, out=np.zeros_like(x), where=x < 1)
    gain = np.where(x == 1, deficit, deficit * -np.expm1((1.0 + b) * log_rest))
    gain = np.where(b == 0, np.minimum(pe, deficit), gain)
    gain = np.minimum(gain, pe)
    return _State(pe, wm, b, f, maximum, threshold, critical_f, x, gain, pe - gain)


def runoff(pe: ArrayLike, wm: ArrayLike, b: ArrayLike, f: ArrayLike) -> Array:
    """仅返回产流深 R (mm)，适用于大批量采样。参数含义同 evaluate。"""
    return np.asarray(_solve(pe, wm, b, f).runoff)


def evaluate(
    pe: ArrayLike, wm: ArrayLike, b: ArrayLike, f: ArrayLike
) -> dict[str, Array]:
    """计算一次净雨事件，各输入按 NumPy 广播规则组合。

    pe 为扣除蒸发后的非负雨量 (mm)，wm 为流域平均蓄水容量 (mm)，
    b 为蓄水容量曲线指数 (b=0 表示空间均匀)，f 为雨前蓄水比例 W/WM。
    输出均为数组，标量对应零维数组。水深以 mm 计，比例均为 0–1。
    coefficient 为 R/PE，无净雨时定义为 NaN。critical_fraction 是
    给定 PE 下全流域蓄满所需的最小 f，不是开始产流的门槛。
    """
    s = _solve(pe, wm, b, f)
    initial = s.wm * s.f
    final = np.minimum(initial + s.gain, s.wm)
    # 式 (9) 在 b=0 时退化为阶跃，蓄满后面积比例直接取 1。
    unsaturated = np.power(1.0 - s.f, s.b / (1.0 + s.b))
    before = np.where(s.f == 1, 1.0, 1.0 - unsaturated)
    after = np.where(
        s.rain_ratio == 1,
        1.0,
        1.0 - unsaturated * np.power(1.0 - s.rain_ratio, s.b),
    )
    values = {
        "runoff": s.runoff,
        "gain": s.gain,
        "initial_storage": initial,
        "final_storage": final,
        "coefficient": np.divide(
            s.runoff, s.pe, out=np.full_like(s.pe, np.nan), where=s.pe > 0
        ),
        "initial_saturated_fraction": before,
        "saturated_fraction": after,
        "critical_fraction": s.critical_fraction,
        "critical_rain": s.critical_rain,
        "max_capacity": s.max_capacity,
        "uniform_runoff": np.maximum(0.0, s.pe - s.wm * (1.0 - s.f)),
        "residual": (s.pe - s.runoff) - (final - initial),
    }
    return {key: np.asarray(value) for key, value in values.items()}
