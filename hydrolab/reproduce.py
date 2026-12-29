"""在项目根目录执行 python -m hydrolab.reproduce，复现实验并导出数据。"""

import argparse
import json
import platform
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .batch import run_batch
from .experiments import DEFAULT_BOUNDS, monte_carlo, response_grid, sobol_indices


DEFAULT_SCENARIOS = Path(__file__).resolve().parents[1] / "examples" / "scenarios.csv"
_QUANTILES = (0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.975)


def reproduce(out=Path("outputs"), scenarios=DEFAULT_SCENARIOS, *,
              seed=2026, sobol_n=1024, mc_n=5000):
    """写出四张 CSV 和一份实验元数据。遇到同名文件时保留原文件。"""
    out = Path(out)
    files = ("scenarios.csv", "response_grid.csv", "sobol.csv", "monte_carlo.csv")
    for name in (*files, "metadata.json"):
        if (out / name).exists():
            raise FileExistsError(f"{out / name} 已存在，请用 --out 指定其他目录。")

    cases = run_batch(Path(scenarios).read_bytes())
    fixed = {"wm": 110.0, "b": 0.3}
    pe = np.linspace(0, 200, 101)
    f = np.linspace(0, 1, 101)
    grid = response_grid(fixed, "pe", "f", pe, f)
    indices = sobol_indices(DEFAULT_BOUNDS, n=sobol_n, seed=seed)
    samples = monte_carlo(DEFAULT_BOUNDS, n=mc_n, seed=seed)
    quantiles = samples["runoff"].quantile(_QUANTILES)
    metadata = {
        "model": "新安江单时段蓄满产流，独立情景，无河道汇流",
        "units": {
            "mm": ["pe", "wm", "runoff", "gain", "initial_storage", "final_storage",
                   "critical_rain", "max_capacity", "uniform_runoff", "residual"],
            "dimensionless": ["b", "f", "coefficient", "initial_saturated_fraction",
                              "saturated_fraction", "critical_fraction", "S1", "ST",
                              "S1_conf", "ST_conf"],
        },
        "missing_values": "净雨为零时径流系数未定义，CSV 中留空。",
        "versions": {
            "python": platform.python_version(),
            **{package: version(package) for package in ("numpy", "pandas", "scipy", "SALib")},
        },
        "scenarios": {"source": Path(scenarios).name, "rows": len(cases)},
        "response_grid": {
            "x": {"variable": "pe", "range": [0, 200], "points": len(pe)},
            "y": {"variable": "f", "range": [0, 1], "points": len(f)},
            "fixed": fixed,
            "rows": len(grid),
        },
        "seed": seed,
        "distribution": "独立均匀分布，供 Sobol 分析与蒙特卡洛抽样使用",
        "bounds": DEFAULT_BOUNDS,
        "sobol": {
            "base_n": sobol_n,
            "evaluations": sobol_n * (sum(lo < hi for lo, hi in DEFAULT_BOUNDS.values()) + 2),
            "response": "runoff",
            "second_order": False,
            "bootstrap_seed": seed + 1,
            "bootstrap_resamples": 100,
            "confidence_level": 0.95,
            "confidence_columns": "S1_conf、ST_conf 为置信区间半宽",
        },
        "monte_carlo": {
            "n": mc_n,
            "runoff_mean_mm": float(samples["runoff"].mean()),
            "runoff_quantiles_mm": {f"P{q * 100:02g}": v for q, v in quantiles.items()},
            "quantile_method": "linear",
        },
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, frame in zip(files, (cases, grid, indices, samples)):
        frame.to_csv(out / name, mode="x", encoding="utf-8-sig", index=False, lineterminator="\n")
    with (out / "metadata.json").open("x", encoding="utf-8") as stream:
        json.dump(metadata, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    return metadata


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("outputs"), help="输出目录，默认 outputs")
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS,
                        help="仅替换批量计算的情景 CSV，其他实验独立运行")
    parser.add_argument("--seed", type=int, default=2026, help="非负随机种子，默认 2026")
    parser.add_argument("--sobol-n", type=int, default=1024, help="Sobol 基准样本数，默认 1024")
    parser.add_argument("--mc-n", type=int, default=5000, help="蒙特卡洛样本数，默认 5000")
    args = parser.parse_args(argv)
    try:
        reproduce(**vars(args))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已导出四张 CSV 表和 metadata.json 至 {args.out.resolve()}")


if __name__ == "__main__":
    main()
