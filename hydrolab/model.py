"""新安江模型的单时段蓄满产流计算。

依据《水文气象学》第五章 5.2 节式 (7)–(13)。假定净雨在流域上均匀，
不含不透水区、负净雨时段的蒸散发消耗、三水源分割及河道汇流。
"""

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

Array = NDArray[np.float64]
# 仅用于三个量级相近的乘除、幂运算结果的边界判断。没有固定的 mm 截断值。
_REL_TOL = 8 * np.finfo(np.float64).eps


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
    uniform_runoff: Array


def _log_unsaturated(b: Array, f: Array) -> Array:
    """雨前未蓄满面积比例的对数。f=1 留给全域蓄满分支单独处理。"""
    return (b / (1.0 + b)) * np.log1p(-f, out=np.zeros_like(f), where=f < 1)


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
    critical_f = np.where(ratio >= 1 - _REL_TOL, 0.0, 1.0 - np.power(ratio, 1.0 + b))
    deficit = wm * (1.0 - f)
    # 如 100 × (1−0.42) 在双精度下略大于 58，反向舍入又会产生伪径流。
    # 只在净雨与亏缺相对相等时将两者对齐，雨前已蓄满时保留再小的正净雨。
    same_depth = np.abs(pe - deficit) <= _REL_TOL * np.maximum(pe, deficit)
    uniform_gain = np.where(same_depth, pe, np.minimum(pe, deficit))

    # x=PE/(M-a)。雨前已蓄满时令 x=1，超过门槛后新增降水全部产流。
    x = np.divide(
        np.minimum(pe, threshold), threshold, out=np.ones_like(pe), where=threshold > 0
    )
    # 正向计算允许最后几位的舍入。临界比例接近 1 时，回代 M-a 会损失
    # 有效数字，保留反解 f 的判断。无雨时，只有雨前已蓄满才算全域蓄满。
    full = (f == 1) | ((pe > 0) & ((x >= 1 - _REL_TOL) | (f >= critical_f)))
    x = np.where(full, 1.0, x)

    # 式 (13) 等价于 ΔW=(WM-W)·[1-(1-x)^(1+b)]。
    # log1p/expm1 避免微量雨时两个接近 1 的数相减。x=1 单独处理。
    log_rest = np.log1p(-x, out=np.zeros_like(x), where=x < 1)
    gain = np.where(full | (b == 0), uniform_gain, deficit * -np.expm1((1.0 + b) * log_rest))
    gain = np.minimum(gain, pe)
    r = pe - gain
    # 极小雨且雨前偏干时 PE−ΔW 丢失有效位。直接展开式 (13) 的 R/PE，
    # 保留初始蓄满区的贡献，以及新蓄满区中随 x 增长的一次、二次项。
    tiny = (pe > 0) & (b > 0) & (x < 1e-6 / (1.0 + b))
    if np.any(tiny):
        t = np.where(tiny, x, 0.0)
        initial_area = -np.expm1(_log_unsaturated(b, f))
        extra = b * t * (0.5 - (b - 1.0) * t / 6.0)
        r = np.where(tiny, pe * (initial_area + (1.0 - initial_area) * extra), r)
        gain = np.where(tiny, pe - r, gain)
    return _State(pe, wm, b, f, maximum, threshold, critical_f, x, gain, r, pe - uniform_gain)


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
    给定 PE 下全流域蓄满所需的最小 f。delta_runoff 是相对均匀容量的产流增量。
    """
    s = _solve(pe, wm, b, f)
    initial = s.wm * s.f
    full = s.rain_ratio == 1
    final = np.where(full, s.wm, np.minimum(initial + s.gain, s.wm))
    # 式 (9) 在 b=0 时退化为阶跃，蓄满后面积比例直接取 1。
    log_before = _log_unsaturated(s.b, s.f)
    before = np.where(s.f == 1, 1.0, -np.expm1(log_before))
    log_rest = np.log1p(-s.rain_ratio, out=np.zeros_like(s.pe), where=~full)
    area = -np.expm1(log_before + s.b * log_rest)
    # 未蓄满面积再小也不能因显示精度而触发下游的“全域蓄满”判断。
    after = np.where(full, 1.0, np.minimum(area, np.nextafter(1.0, 0.0)))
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
        "uniform_runoff": s.uniform_runoff,
        "delta_runoff": s.runoff - s.uniform_runoff,
        "residual": (s.pe - s.runoff) - (final - initial),
    }
    return {key: np.asarray(value) for key, value in values.items()}
