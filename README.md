# HydroLab ｜ 新安江模型产流实验室

同样是 **80 mm 净雨**，为什么有的流域只产生 **13.30 mm** 径流，另一些却产生 **69.00 mm**？

HydroLab 用新安江模型的蓄满产流模块做可重复的数值实验。固定平均蓄水容量为 110 mm、蓄水容量曲线指数为 0.30，将雨前蓄水比例从 20% 调到 90%，即可复现上面的两个情景。继续固定净雨量、改变流域参数，可以分辨各项输入对模拟差异的贡献。

[模型与公式](docs/methods.md) · [对照实验报告](docs/experiment.md) · [实测数据说明](docs/weierbach.md) · [验证记录](docs/validation.md) · [示例 CSV](examples/scenarios.csv)

![相同净雨下，非均匀流域相对均匀对照的额外产流深](docs/mechanism.svg)

选“偏干”后切换至“产流差 ΔR”，可看到新安江模型比均匀对照多产流 13.30 mm。两者差值在雨前蓄水比例约为 27.27% 时达到峰值 15.66 mm。继续提高雨前比例，两个模型都达到全域蓄满后，产流差降到零。

## 本地运行

下载仓库并解压，或用 Git 克隆到本机。请从包含 `run.cmd` 和 `requirements.txt` 的项目根目录启动，以便读取 `.streamlit/config.toml`。

```bash
git clone https://github.com/sixuansun/HydroLab.git
cd HydroLab
```

**Windows 快速启动**　安装 [uv](https://docs.astral.sh/uv/) 后双击 `run.cmd`。如果项目里的 `.venv` 已装好依赖，启动器会直接使用它。否则 uv 会按需准备 Python 3.12 和依赖，首次下载需要联网。uv 快速启动无需手动创建或激活 `.venv`。浏览器打开后请保留终端窗口，结束时在终端按 Ctrl+C。

**已有 Python 3.12，手动安装**　首次配置虚拟环境时，按操作系统选择一组命令。后续只需在项目根目录使用该环境运行 `launch.py`。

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

启动程序只监听本机地址，优先使用 [127.0.0.1:8501](http://127.0.0.1:8501)。端口被占用时会选择下一个可用端口。浏览器未自动打开时，可手动访问终端显示的地址。无图形环境可运行 `.\run.cmd --headless`（Windows）或 `python launch.py --headless`（已激活虚拟环境）。直接使用 Streamlit 时，入口为 `app.py`。

## 复现实验

| 页面 | 建议操作 | 可核对的结果 |
| --- | --- | --- |
| 产流模拟 | 依次选择偏干、中等、偏湿，保持另三项为默认值 | 产流深为 13.30、30.50、69.00 mm。临界雨前比例约 53.002%，以整数百分比试验时，54% 首次达到全域蓄满 |
| 参数响应 | 保持默认坐标轴，选择产流差，在热力图和三维曲面上开关临界线 | 两条线分别在雨前比例为零、净雨为 110 和 143 mm 处与横轴相交。6 对坐标轴均可查看 4 个响应变量 |
| 敏感性分析 | 取 N = 1,024，四项均变化，切换产流深与径流系数，再开启二阶交互 | 两个指标的总效应最高项分别为净雨量和雨前比例。开启二阶后由 6,144 次增至 10,240 次计算，得到 6 对交互 |
| 不确定性分析 | 选择雨前偏干，对照选雨前偏湿，种子 2026，各抽样 5,000 次 | 平均产流深分别为 14.70、43.88 mm，全域蓄满频率分别为 7.94%、63.26% |
| 批量实验 | 下载示例，修改数据后重新上传 | 首行产流差约为 13.30 mm。结果包含各情景的蓄水量、径流系数及水量残差 |
| 研究方法 | 展开三个对照实验和本地报告 | 查看产流差、敏感性及 Weierbach 实测验证图 |

各页面独立设置参数。统计页共用“四项均变化”“固定净雨 80 mm”“雨前偏干”“雨前偏湿”四个预设，也可自定义范围。图表的相机按钮可导出 PNG。

- 敏感性页可并排比较偏干与偏湿情景。两项及以上输入变化时，可开启二阶热力图和配对表，`S2_conf` 为 95% 置信半宽。星号表示区间包含零。
- 不确定性页可切换直方图与经验累积分布，分别下载当前与对照样本。JSON 的 `comparison` 记录对照名称、范围和统计。两组共用样本数、种子与阈值。
- 两页底部可按需运行收敛对照，查看两档样本量与三个随机种子的结果。修改输入后请重新运行。所有 CSV 与设置 JSON 在点击下载时生成。

### 实测流域验证

在“批量实验”顶部展开 **实测流域验证 · Weierbach 小流域**。应用直接读取[77 场事件](examples/weierbach.csv)，无需联网。以 2018-01-01 为界，48 场用于率定，29 场用于独立验证。可查看参照值与模拟值、逐场残差、干湿分组评分，并导出两张 CSV。默认情景模板及四字段上传方式保持不变。

验证期新安江模型 MAE 为 0.0511 mm，NSE 为 0.541。均匀模型在这批事件上均输出零。参照径流深由实测流量分离基流后积分得到，结论受场次筛选与处理假设影响。参见[完整实验报告](docs/experiment.md)和[筛选审计表](examples/weierbach_audit.csv)。

观测资料来自 [Hissler 等 / LIST，WEC v2](https://doi.org/10.5281/zenodo.4537700)，衍生表和相关图按随附 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 用于非商业教学研究。[数据说明](docs/weierbach.md)列出署名、许可差异、文件校验及从原始记录复算的步骤。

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

输出 `runoff` 为流域平均产流深，`gain` 为蓄水增量，单位均为 mm。`coefficient` 表示产流深除以净雨深，零净雨时留空。`saturated_fraction` 为雨后蓄满面积比例，取值 0～1。

单次情景、批量结果和响应网格还包含均匀对照产流深 `uniform_runoff`、产流差 `delta_runoff = runoff - uniform_runoff` 和水量平衡残差 `residual`，单位均为 mm。若将结果重新上传，请只保留四项输入和可选的 `case_id`。

### 命令行与测试

**Windows PowerShell**　以下命令使用与双击启动相同的依赖环境，适用于 uv 快速启动和已配置的 `.venv`。

```powershell
.\run.cmd -m unittest discover -s tests -v
.\run.cmd -m hydrolab.reproduce --out outputs
.\run.cmd docs/figure.py
.\run.cmd -m hydrolab.field
```

**已激活虚拟环境**　可直接使用 Python。

```bash
python -m unittest discover -s tests -v
python -m hydrolab.reproduce --out outputs
python docs/figure.py
python -m hydrolab.field
```

第一条命令运行测试。第二条导出默认组的 `scenarios.csv`、`response_grid.csv`、`sobol.csv`、`monte_carlo.csv` 和 `metadata.json`。为保留已有结果，重复运行时请改用新目录，例如 `--out outputs-2`。第三条重绘[产流差机制图](docs/mechanism.svg)、[敏感性对照图](docs/comparison.svg)和[实测验证图](docs/field.svg)。第四条复算并打印实测分组评分。

复现实验时可指定 `--seed`、`--sobol-n`、`--mc-n` 和 `--scenarios`。例如在 Windows 运行 `.\run.cmd -m hydrolab.reproduce --scenarios "我的情景.csv" --out outputs-3`。Excel 导出的整行空白会被忽略，部分字段缺失会报告原始行号。`--scenarios` 只替换批量输入表。命令行默认分析产流深，关闭二阶交互，使用四项均变化的范围。四组实验的复现代码见[报告末节](docs/experiment.md#复现代码)。

测试覆盖空间积分、水量平衡、解析灵敏度基准、四维求积、CSV 校验和界面交互，还检查实测窗口、流量积分以及验证期数据与参数率定的隔离。

## 模型边界与依据

应用聚焦单时段、空间均匀的非负净雨输入。未模拟连续蒸散发、三水源分割、不透水区及河道汇流。实测案例的参数只用于该案例。产流深（mm）不能直接作为出口流量（m³/s），模拟超阈值比例也不能用作实际洪水概率。

- 课程依据为《水文气象学》第五章第 5.2 节式（7）至（13）。
- Zhao, R.-J. (1992). [The Xinanjiang model applied in China](https://doi.org/10.1016/0022-1694%2892%2990096-E). *Journal of Hydrology*, 135, 371–381.
- 敏感性分析使用 [SALib 的 Sobol 采样和估计方法](https://salib.readthedocs.io/en/latest/user_guide/basics_with_interface.html)。蒙特卡洛抽样使用 NumPy，交互界面使用 Streamlit 与 Plotly。
