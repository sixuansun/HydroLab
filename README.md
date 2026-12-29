# HydroLab ｜ 新安江模型产流实验室

同样是 **80 mm 净雨**，为什么有的流域只产生 **13.30 mm** 径流，另一些却产生 **69.00 mm**？

HydroLab 用新安江模型的蓄满产流模块做可重复的数值实验。固定平均蓄水容量为 110 mm、蓄水容量曲线指数为 0.30，将雨前蓄水比例从 20% 调到 90%，即可复现上面的两个情景。继续固定净雨量、改变流域参数，可以分辨各项输入对模拟差异的贡献。

[模型与公式](docs/methods.md) · [对照实验报告](docs/experiment.md) · [示例 CSV](examples/scenarios.csv)

![两种净雨设定下各输入的一阶 Sobol 指数及置信区间](docs/comparison.svg)

在图示实验的独立均匀分布假设下，固定净雨量为 80 mm 后，雨前蓄水比例的一阶 Sobol 指数约为 0.903。**这一结果取决于实验设置**，两组方差的分母也不同。具体区间、置信半宽和样本量检验见[实验报告](docs/experiment.md)。

## 本地运行

使用 Python 3.12。下载仓库并解压，或运行以下命令。

```bash
git clone https://github.com/sixuansun/HydroLab.git
cd HydroLab
```

**Windows 快速启动**　已安装 [uv](https://docs.astral.sh/uv/) 时，双击 `run.cmd`。它会优先使用项目内已配置的虚拟环境，否则由 uv 准备依赖。首次安装需要联网。浏览器自动打开后，保留终端窗口。结束时在终端按 Ctrl+C。

**已有 Python，手动安装**　在项目根目录中按操作系统选择一组命令。

Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe launch.py
```

macOS / Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python launch.py
```

启动程序只监听本机地址，优先使用 [127.0.0.1:8501](http://127.0.0.1:8501)。如果端口已占用，会选择下一个可用端口。无图形环境可运行 `python launch.py --headless`。直接使用 Streamlit 时，入口为 `app.py`。

## 复现实验

| 页面 | 建议操作 | 可核对的结果 |
| --- | --- | --- |
| 产流模拟 | 依次选择偏干、中等、偏湿，保持另三项为默认值 | 产流深为 13.30、30.50、69.00 mm。临界雨前比例约 53.00% |
| 参数响应 | 在净雨量与雨前蓄水比例的网格上切换热力图和三维曲面 | 101 × 101 个点。将曲线指数设为 0 可以观察均匀蓄水对照 |
| 敏感性分析 | 用 1,024 个基准样本，比较四项均变化与固定净雨 80 mm | 一阶、总效应及其 95% 置信半宽。默认组共计算 6,144 次 |
| 不确定性分析 | 使用默认范围、随机种子 2026 和 5,000 次抽样 | 模拟中位数 20.27 mm，P5 至 P95 为 3.18～76.74 mm |
| 批量实验 | 下载示例，修改数据后重新上传 | 各情景的蓄水量、径流系数及水量残差 |
| 研究方法 | 查看公式、参数定义和计算边界 | 区分局部产流与全域蓄满 |

各页面的实验设置相互独立。统计页面可下载样本或指数表和 JSON 设置。图表的相机按钮可导出 PNG。

### CSV 输入约定

每行代表一个独立的净雨时段，行与行之间不传递蓄水状态。采用英文逗号，UTF-8 或 GB18030 编码。网页每次最多接收 10,000 行数据、5 MB。

```csv
case_id,pe,wm,b,f
dry,80,110,0.30,0.20
medium,80,110,0.30,0.55
wet,80,110,0.30,0.90
```

| 字段 | 含义 | 范围 |
| --- | --- | --- |
| `case_id` | 情景编号，可省略 | 文字或数字开头 |
| `pe` | 扣除蒸散发后的时段净雨深，mm | ≥ 0 |
| `wm` | 平均张力水蓄水容量，mm | > 0 |
| `b` | 蓄水容量曲线指数 | ≥ 0，等于 0 时各处均匀 |
| `f` | 雨前平均蓄水量占平均容量的比例 | 0～1，55% 填 0.55 |

输出 `runoff` 为流域平均产流深，`gain` 为蓄水增量，单位均为 mm。`coefficient` 表示产流深除以净雨深，零净雨时留空。`residual` 为净雨深减去产流深与蓄水变化量之和。

### 命令行与测试

在已装好依赖的环境中运行。若未激活 Windows 虚拟环境，请将下列 `python` 换成 `.\.venv\Scripts\python.exe`。

```bash
python -m unittest discover -s tests -v
python -m hydrolab.reproduce --out outputs
python docs/figure.py
```

第二条命令导出默认组的 `scenarios.csv`、`response_grid.csv`、`sobol.csv`、`monte_carlo.csv` 和 `metadata.json`。已存在同名结果时改用其他输出目录。可选参数有 `--seed`、`--sobol-n`、`--mc-n` 和 `--scenarios`。其中 `--scenarios` 只替换批量输入表，统计实验仍使用默认范围。两组对照的复现代码见[报告末节](docs/experiment.md#复现代码)。

测试包括独立的空间积分、随机水量平衡、解析灵敏度基准、四维数值求积、CSV 校验以及界面交互。数值检验验证程序与公式的一致性，真实流域的预测能力仍需实测资料检验。

## 模型边界与依据

应用聚焦单时段、空间均匀的非负净雨输入。未模拟连续蒸散发、三水源分割、不透水区及河道汇流。示例均为假设情景，未经真实流域率定。产流深（mm）不能直接作为出口流量（m³/s），模拟超阈值比例也不能用作实际洪水概率。

- 课程依据为《水文气象学》第五章第 5.2 节式（7）至（13）。仓库仅包含代码、独立撰写的说明和模拟示例。
- Zhao, R.-J. (1992). [The Xinanjiang model applied in China](https://doi.org/10.1016/0022-1694%2892%2990096-E). *Journal of Hydrology*, 135, 371–381.
- 敏感性分析使用 [SALib 的 Sobol 采样和估计方法](https://salib.readthedocs.io/en/latest/user_guide/basics_with_interface.html)。蒙特卡洛抽样使用 NumPy，交互界面使用 Streamlit 与 Plotly。
