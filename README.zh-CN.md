# BRep Witness Benchmark (`brep-witness-bench`)

> 面向 CAD 内核、STEP 几何转换器、几何验证工具与 AI CAD Agent 的可复现参数化几何基准与 **Open CASCADE (OCP)** 独立验收套件。

[STEP Witness](https://github.com/xqj0423/cad_parts) 用于对照独立 JSON 规格核验板件通孔；本基准内置适配器，可在其声明的支持范围内将其作为外部基线评测。

[English README](README.md) · [评测协议与划分](docs/BENCHMARK_PROTOCOL.md) · [系统架构](docs/ARCHITECTURE.md) · [已知限制](docs/LIMITATIONS.md) · [许可与第三方边界](docs/LICENSING.md) · [命名查重](docs/NAME_AUDIT.md) · [复现指南](docs/REPRODUCE.md)

## 核心价值

仅检查“文件能否打开”“包围盒一致”或“体积一致”在 `public_dev_v0.1` 受控错误集中会漏掉 **14 / 27（51.9%）** 的几何错误：两个 STEP 模型可以拥有**完全相同的体积、表面积、包围盒与孔数量**，却存在孔心偏移（`+0.01 / +0.1 / +1.0 mm`）、非对称倒角方向反转、阶梯孔倒置、实体未合并、错镜像面或坐标系旋转。

**BRep Witness Benchmark**（`brep-witness-bench`）提供跨平台、离线、零作弊的独立基准与验证基础设施：

1. **三源分离真值与冲突裁决规则**：独立解析数学公式（`math_truth.py`）、SOLIDWORKS 2026 实测值与 Open CASCADE 8.0 独立读取值严格分离，杜绝用同一套 API 自证；冲突裁决规则见 [`docs/BENCHMARK_PROTOCOL.md`](docs/BENCHMARK_PROTOCOL.md)。
2. **无 SOLIDWORKS 依赖的独立 OCP 验证内核**：基于 `cadquery-ocp 8.0` 在 Windows/Linux 离线运行。利用 `BRepClass3d_SolidClassifier`（含薄底微探针与共轴实心隔板检测）精确分离通孔/盲孔/阶梯孔、圆柱凸台与内外圆角弧面，结合 `shell_count` 校验（捕获封闭内腔）、双向布尔对称差（`BRepAlgoAPI_Cut`）与精确点到边界面距离（`BRepExtrema_DistShapeShape`）完成严格几何验收。
3. **默认严格世界坐标对比**：`brep-witness-bench compare` 默认禁止自动对齐；刚体对齐（`--allow-rigid-alignment`）为显式可选诊断，且同时保留 `strict_pass` 与 `aligned_pass`。
4. **受控对抗错误集 + 几何等价阴性对照**：包含 27 件受控阳性错误模型与 5 件几何等价阴性对照模型（双层合并拉伸、旋转建模、6 次独立切孔、2D 草图圆角、OCCT 真 STEP AP242 对照），同时度量 **召回率** 与 **误报率**。
5. **与 STEP Witness 独立建仓、适配器联动**：通过 [`adapters/step_witness_adapter.py`](adapters/step_witness_adapter.py) 将同生态独立工具 **STEP Witness**（`cadparts-witness`）作为首个外部验证器基线接入评测，严格按其声明范围区分域内精度与域外拒识。

---

## 基线实测对照表（`public_dev_v0.1`，32 组对抗与等价配对）

以下数字全部来自本机真实运行（`reports/baselines_results.json`，Windows 11，Python 3.11.9，`cadquery-ocp 8.0.1.1.0`，`cadparts-witness 0.1.0`）：

| 评测基线 / 验证器 | 适配器预筛 | 实际执行 | 工具拒识 (`unsupported`) | 可评分 (`In-Scope/32`) | TP | FP | TN | FN | NV | 域内 P / R / F1 | 全量错件检出 (`TP/27`) | 耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **朴素体积检查器（Volume-Only）** | 0 | 32 | 0 | 32 / 32 (100%) | 13 | 0 | 5 | 14 | 0 | 1.0 / 0.4815 / **0.6500** | 48.15% | 1.63 s *(共享读取)* |
| **体积 + 包围盒（Volume+BBox）** | 0 | 32 | 0 | 32 / 32 (100%) | 15 | 0 | 5 | 12 | 0 | 1.0 / 0.5556 / **0.7143** | 55.56% | 1.63 s *(共享读取)* |
| **STEP Witness（`cadparts-witness 0.1.0` 适配器）** | 11 *(8 无孔, 2 盲孔, 1 阶梯孔)* | 21 | 4 | 17 / 32 (53.1%) | 14 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 51.85% | 3.85 s |
| **BRep Witness Benchmark（全量 OCP 严格）** | 0 | 32 | 0 | 32 / 32 (100%) | **27** | **0** | **5** | **0** | **0** | **1.0 / 1.0 / 1.0000** | **100.00%** | 4.39 s |

结论解读：
- **朴素体积检查器**漏掉 **14 / 27** 个真实几何错误；加上包围盒后仍漏掉 **12 / 27**（两项朴素基线共享单次 OCP 读取与体积/包围盒计算计时）。
- **STEP Witness**（`cadparts-witness 0.1.0`）按声明的 Z 向圆通孔目标域，由适配器预筛掉 11 件非通孔/无孔参考规格后实际执行 21 件，其中工具自身对 4 件非板件（`ADV12`、`ADV13`、`ADV19`、`F05`）诚实返回 `unsupported`，对其余 17 件可评分通孔板取得 **`14/14 TP, 3/3 TN, 0 FP, 0 FN`（域内 F1 = 1.0000）**；域内 F1 仅反映其声明域精度，与全量错件检出率（`51.85%`）并列展示。
- **BRep Witness 全量引擎**覆盖全部 32/32 配对，取得 **`27/27 TP, 5/5 TN, 0 FP, 0 FN, 0 NV`（`F1 = 1.0000`）**。

---

## 全项验收摘要（`public_dev_v0.1`）

| 验收项 | 实测结果 | 证据文件 |
| :--- | :--- | :--- |
| 标准参数化基准集（A–F 组 30 件） | **30 / 30 PASS**（0 失败，0 `NOT_VERIFIED`，全部 30 件 OCP 与解析理论体积偏差 `0.0000 mm³`） | `reports/benchmark_results.json` |
| 数据集清单完整性与三源一致性门禁 | **PASS**（`159/159` SHA-256 哈希 + `30/30` 解析/SW/OCP 三源校验） | `benchmarks/dataset_manifest.json`, `brep-witness-bench verify-dataset` |
| 单件 `validate` 错件全扫 | **27 / 27** 阳性错误模型全部被参考 `specification.json` 拒收 | `tests/test_codex_regressions.py` |
| 自动化测试与静态检查 | **pytest 41 / 41 PASS**（含封闭内腔、薄底/薄隔板、三态 `NOT_VERIFIED` 基线、清单篡改、PNG/HTML 隐私、模板发现与 Python 3.10 兼容测试），**Ruff 0 错误** | `tests/`, `.github/workflows/ci.yml` |
| 发布资产隐私与元数据审计（中性 STEP/PNG/HTML/Wheel/源码 ZIP） | **CLEAN（0 本地隐私告警）**；原生 `.sldprt` **不随 `v0.1.0` 发布** | `src/brep_witness_bench/privacy.py`, `.github/workflows/ci.yml` |
| 脱离源码树的干净环境 Wheel 独立复测 | 已从全新临时虚拟环境验证 `run --suite all`、`verify-dataset`、`baselines --cadparts-bin` 与 `pytest 41/41` | `docs/REPRODUCE.md`, `.github/workflows/ci.yml` |

---

## 快速上手

### 方式一：直接从 PyPI 安装 CLI（用于检查或比对你自己的 STEP 文件）

```powershell
python -m pip install brep-witness-bench
brep-witness-bench inspect path/to/your_part.step
brep-witness-bench compare path/to/ref.step path/to/candidate.step
```

> **代码包与数据集分流说明**：PyPI Wheel（约 `77 KB`）仅包含 Python 验证引擎与 CLI，**不包含**约 12 MB 的 `benchmarks/` 基准数据集。如需运行 `verify-dataset`、`run --suite all` 或 `baselines`，请克隆本仓库或从 [GitHub Releases](https://github.com/xqj0423/brep-witness-bench/releases) 下载解压 `brep-witness-bench-v0.1.0-source-and-dataset.zip`，并在命令中传入 `--benchmarks-dir <解压目录>/benchmarks`（或在仓库根目录执行）。

### 方式二：在源码仓库根目录复现全量 62 模型基准套件

```powershell
python -m pip install -e ".[dev]"

# Windows 中文/非 ASCII 目录提示：editable 安装可能出现安装成功但 CLI 无法导入包，请改用普通安装：
# uv pip install --python .venv/Scripts/python.exe ".[dev]"
# （或：python -m pip install ".[dev]"）

# 校验数据集完整性（159 项 SHA-256 + 30 件三源真值）
brep-witness-bench verify-dataset --benchmarks-dir benchmarks

# 检查单个 STEP 文件
brep-witness-bench inspect benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step

# 对照独立解析真值 specification.json 验收
brep-witness-bench validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step --spec benchmarks/holes/B01_single_through_hole/specification.json

# 严格坐标比对等体积错孔位样件
brep-witness-bench compare benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step benchmarks/discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step

# 运行全量 62 模型套件并生成独立交互式 3D HTML 报告
brep-witness-bench run --suite all --output reports/benchmark_results.json
brep-witness-bench report --format html --input reports/benchmark_results.json --output reports/benchmark_report.html

# 运行基线对照（传入 --cadparts-bin 可加入 STEP Witness 实测）
brep-witness-bench baselines --output reports/baselines_results.json
```

---

## 许可证说明

- **源代码**（`src/`、`adapters/`、`builders/`、`tests/`、`examples/`、`scripts/`）：**Apache-2.0**（[`LICENSE`](LICENSE)）。
- **原创数据集与文档**（`benchmarks/`、`schemas/`、`docs/`、`README*.md`）：**CC-BY-4.0**（[`LICENSE-DATA`](LICENSE-DATA)）。
- **Dutchman #2092 CC0-1.0 单列说明**：`v0.1.0` 未复用 Dutchman #1975/#2092 的任何样件；后续如复用其中 14 件 CC0-1.0 样件，将继续单独标注 **CC0-1.0** 并单列清单，不重签为 CC-BY-4.0。第三方依赖与排除文件详见 [`docs/LICENSING.md`](docs/LICENSING.md)。
