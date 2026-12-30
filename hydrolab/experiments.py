"""单时段净雨产流实验。区间内独立均匀抽样，固定值用等端点表示。

pe、wm 的单位为 mm，b 为蓄水容量曲线指数，f 是期初蓄水比例（0～1）。
Sobol 指数的响应量可选产流深 R（mm）或净雨径流系数 R/PE。
"""

from collections.abc import Mapping
from itertools import combinations
from numbers import Integral

import numpy as np
import pandas as pd

from .model import evaluate


DEFAULT_BOUNDS = {
    "pe": (20.0, 120.0),
    "wm": (80.0, 160.0),
    "b": (0.1, 0.6),
    "f": (0.1, 0.9),
}
FIXED_RAIN_BOUNDS = {**DEFAULT_BOUNDS, "pe": (80., 80.)}
DRY_BOUNDS = {**DEFAULT_BOUNDS, "f": (0.1, 0.4)}
WET_BOUNDS = {**DEFAULT_BOUNDS, "f": (0.6, 0.9)}
PRESETS = {
    "四项均变化": DEFAULT_BOUNDS,
    "固定净雨 80 mm": FIXED_RAIN_BOUNDS,
    "雨前偏干": DRY_BOUNDS,
    "雨前偏湿": WET_BOUNDS,
}
PARAMETERS = tuple(DEFAULT_BOUNDS)
_OUTPUTS = ("runoff", "gain", "coefficient", "saturated_fraction")
_INDICES = ("S1", "ST", "S1_conf", "ST_conf")
_NO_VARIANCE = "本次抽样的响应量没有可辨识的方差，无法估计 Sobol 指数。请增大样本量或调整输入范围。"
_RESAMPLES = 100
_CONFIDENCE = .95


def sobol_settings(d, n, seed, metric="runoff", second_order=False):
    """网页和命令行共用的采样计划，d 为变化输入个数。"""
    return {
        "response": metric, "base_n": n, "second_order": second_order,
        "evaluations": n * ((2 if second_order else 1) * d + 2) if d else 0,
        "bootstrap_seed": seed + 1, "bootstrap_resamples": _RESAMPLES if d > 1 else 0,
        "confidence_level": _CONFIDENCE,
    }


def _check_bootstrap(ab, seed):
    """验证各次重抽样的方差分母，使用与 SALib 1.5.2 相同的配对索引。"""
    # 稀疏产流时，某次重抽样可能只抽中产流为零的行。标准化后浮点
    # 舍入会把常量的方差算成极小正数，导致有限但毫无意义的误差棒。
    n = len(ab)
    index = np.random.default_rng(seed).integers(n, size=(n, _RESAMPLES))
    low = ab.min(axis=1)[index].min(axis=0)
    high = ab.max(axis=1)[index].max(axis=0)
    tol = 64 * np.finfo(float).eps * np.maximum(np.abs(low), np.abs(high))
    invalid = int(np.count_nonzero(high - low <= tol))
    if invalid:
        raise ValueError(
            f"{_RESAMPLES} 次重抽样中有 {invalid} 次未检测到响应量的方差，无法可靠估计置信区间。"
            "请增大基准样本量或调整输入范围。"
        )


def _range_arrays(bounds):
    if not isinstance(bounds, Mapping) or set(bounds) != set(PARAMETERS):
        raise ValueError("取值范围必须恰好包含 pe、wm、b、f。")
    try:
        pairs = np.asarray([bounds[key] for key in PARAMETERS], dtype=float)
    except (ValueError, TypeError) as exc:
        raise ValueError("每个范围都应给出两个数值端点。") from exc
    if pairs.shape != (len(PARAMETERS), 2) or not np.isfinite(pairs).all():
        raise ValueError("每个范围都应给出两个有限数值端点。")
    low, high = pairs.T
    if np.any(low > high):
        raise ValueError("范围下限不能高于上限。")
    if np.any(low < 0) or low[1] == 0 or high[3] > 1:
        raise ValueError("请确保 pe ≥ 0、wm > 0、b ≥ 0 且 f 在 0～1 之间。")
    return low, high


def _sampling_args(n, seed):
    if not isinstance(n, Integral) or isinstance(n, bool) or n < 1:
        raise ValueError("样本数必须为正整数。")
    if not isinstance(seed, Integral) or isinstance(seed, bool) or seed < 0:
        raise ValueError("随机种子必须为非负整数。")
    return int(n), int(seed)


def _results(inputs, *, full=False):
    values = evaluate(**inputs)
    outputs = values if full else {k: values[k] for k in _OUTPUTS}
    return pd.DataFrame({**inputs, **outputs})


def monte_carlo(bounds, n=5000, seed=2026):
    """返回每次抽样的输入、产流深、蓄水增量、径流系数和雨后蓄满面积比例。"""
    low, high = _range_arrays(bounds)
    n, seed = _sampling_args(n, seed)
    samples = np.random.default_rng(seed).uniform(low, high, (n, len(PARAMETERS)))
    return _results(dict(zip(PARAMETERS, samples.T)))


def summarize_samples(samples, quantiles=(.05, .50, .95)):
    """用未舍入的模型输出统计全域蓄满与零产流。两种事件可以同时发生。"""
    levels = samples.runoff.quantile(quantiles)
    return {
        "runoff_mean_mm": float(samples.runoff.mean()),
        "runoff_quantiles_mm": {f"P{q * 100:02g}": v for q, v in levels.items()},
        "quantile_method": "linear",
        "full_saturation_count": int((samples.saturated_fraction == 1).sum()),
        "zero_runoff_count": int((samples.runoff == 0).sum()),
    }


def response_grid(params, x, y, x_values, y_values):
    """给定另两个参数，计算 x 与 y 的笛卡尔积。x 在每个 y 值下先变化。

    返回长表，任意响应列可直接 reshape(len(y_values), len(x_values))。
    params 中与坐标轴同名的值会被网格坐标覆盖。
    """
    if x == y or x not in PARAMETERS or y not in PARAMETERS:
        raise ValueError("横纵轴请选择两个不同的模型输入变量。")
    fixed = set(PARAMETERS) - {x, y}
    if not isinstance(params, Mapping) or not fixed <= set(params) <= set(PARAMETERS):
        raise ValueError("请提供除两坐标轴外的固定参数。")
    try:
        u, v = (np.asarray(axis, dtype=float) for axis in (x_values, y_values))
        constants = {name: float(params[name]) for name in fixed}
    except (TypeError, ValueError) as exc:
        raise ValueError("网格坐标和固定参数应为数值。") from exc
    if any(a.ndim != 1 or not a.size for a in (u, v)):
        raise ValueError("横纵坐标都必须是非空的一维数组。")
    data = {x: np.tile(u, v.size), y: np.repeat(v, u.size), **constants}
    return _results({name: data[name] for name in PARAMETERS}, full=True)


def sobol_indices(bounds, n=1024, seed=2026, metric="runoff", second_order=False):
    """计算产流深或净雨径流系数的一阶和总效应指数，固定项记为 0。

    默认计算 n(D+2) 个样本，D 为变化输入数。启用二阶分析时计算 n(2D+2)
    个样本，返回（主表，变化输入配对表）。*_conf 为 100 次重抽样的 95% 置信半宽。
    保留有限样本估计的原值，不截断到 [0, 1]。无方差时指数未定义。
    """
    low, high = _range_arrays(bounds)
    n, seed = _sampling_args(n, seed)
    if n < 2 or n & (n - 1):
        raise ValueError("Sobol 基准样本数至少为 2，且应为 2 的整数次幂。")
    if metric not in ("runoff", "coefficient"):
        raise ValueError("Sobol 响应量应为 runoff 或 coefficient。")
    if not isinstance(second_order, bool):
        raise ValueError("second_order 必须为布尔值。")
    if metric == "coefficient" and high[0] == 0:
        raise ValueError("净雨量为零时径流系数未定义，请增大净雨量或改选产流深。")
    varied = np.flatnonzero(high > low)
    d = len(varied)
    if d == 0:
        raise ValueError("四项输入均已固定，响应量没有方差。请放宽至少一个输入区间。")

    from SALib.analyze import sobol as analyzer
    from SALib.sample import sobol as sampler

    names = [PARAMETERS[i] for i in varied]
    problem = {
        "num_vars": d,
        "names": names,
        "bounds": [[low[i], high[i]] for i in varied],
    }
    sample = sampler.sample(
        problem, n, calc_second_order=second_order, scramble=True, seed=seed
    )
    # 两种设计都以 A 和 B 为每组的首尾，中间为交叉样本。
    values = np.broadcast_to(low, (len(sample), len(PARAMETERS))).copy()
    values[:, varied] = sample
    response = evaluate(*values.T)[metric]
    ab = response.reshape(n, -1)[:, [0, -1]]
    if not np.isfinite(response).all():
        raise ValueError("响应量存在非有限值，请检查输入范围。计算径流系数时样本净雨量须大于零。")
    if np.ptp(ab) <= 64 * np.finfo(float).eps * np.max(np.abs(ab)):
        raise ValueError(_NO_VARIANCE)

    table = np.zeros((len(PARAMETERS), len(_INDICES)))
    pairs = []
    if d == 1:
        # 唯一变化的输入解释全部方差，不需要估计。
        table[varied, :2] = 1.0
    else:
        _check_bootstrap(ab, seed + 1)
        # 用独立的非零种子重抽样。部分 SALib 版本把 seed=0 当作未指定。
        with np.errstate(divide="ignore", invalid="ignore"):
            result = analyzer.analyze(
                problem, response, calc_second_order=second_order, num_resamples=_RESAMPLES,
                conf_level=_CONFIDENCE, seed=seed + 1, print_to_console=False,
            )
        table[varied] = np.column_stack([result[k] for k in _INDICES])
        if second_order:
            pairs = [(names[i], names[j], result["S2"][i, j], result["S2_conf"][i, j])
                     for i, j in combinations(range(d), 2)]
        if not np.isfinite(table).all() or not np.isfinite([row[2:] for row in pairs]).all():
            raise ValueError("重抽样出现零方差，请增加基准样本数或调整输入范围。")
    frame = pd.DataFrame(table, columns=_INDICES)
    frame.insert(0, "parameter", PARAMETERS)
    if second_order:
        return frame, pd.DataFrame(pairs, columns=["parameter1", "parameter2", "S2", "S2_conf"])
    return frame
