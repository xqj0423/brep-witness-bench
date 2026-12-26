# BRep Witness Benchmark (`brep-witness-bench`)

> 面向 CAD 内核、STEP 几何转换器、几何验证工具与 AI CAD Agent 的可复现参数化几何基准与 **Open CASCADE (OCP)** 独立验收套件。

[STEP Witness](https://github.com/xqj0423/cad_parts) 用于对照独立 JSON 规格核验板件/实体中的 Z 轴孔特征；本基准内置适配器，现同时支持 v1（旧版通孔契约）与 v2（`cadparts-witness >=0.2.0` 通孔/盲孔/沉孔/阶梯孔契约），与朴素基线并列实测。

[English README](README.md) · [评测协议与划分](docs/BENCHMARK_PROTOCOL.md) · [系统架构](docs/ARCHITECTURE.md) · [已知限制](docs/LIMITATIONS.md) · [许可与第三方边界](docs/LICENSING.md) · [命名查重](docs/NAME_AUDIT.md) · [复现指南](docs/REPRODUCE.md) · [更新日志](CHANGELOG.md)

## 核心价值

在 `public_dev_v0.1` 受控错误集中，**纯体积检查**会漏掉 **14 / 27（51.9%）** 的几何错误，叠加**包围盒检查**后仍会漏掉 **12 / 27（44.4%）**：两个 STEP 模型可以拥有**完全相同的体积、表面积、包围盒与孔数量**，却存在孔心偏移（`+0.01 / +0.1 / +1.0 mm`）、非对称倒角方向反转、阶梯孔倒置、实体未合并、错镜像面或坐标系旋转。在未公开的 50 件 **`private_holdout_v0.2`** 盲测集上，纯体积与体积+包围盒基线均漏检 **10 / 14（71.4%）** 错件（`F1 = 0.4444`）。

**BRep Witness Benchmark**（`brep-witness-bench`）提供跨平台、离线、零作弊的独立基准与验证基础设施：

1. **三源分离真值与冲突裁决规则**：独立解析数学公式（`math_truth.py`）、SOLIDWORKS 2026 实测值与 Open CASCADE 8.0 独立读取值严格分离，杜绝用同一套 API 自证；冲突裁决规则见 [`docs/BENCHMARK_PROTOCOL.md`](docs/BENCHMARK_PROTOCOL.md)。
2. **无 SOLIDWORKS 依赖的独立 OCP 验证内核**：基于 `cadquery-ocp` 在 Windows/Linux（Python `3.10+`）离线运行。利用 `BRepClass3d_SolidClassifier`（含薄底微探针与共轴实心隔板检测）精确分离通孔/盲孔/阶梯孔、圆柱凸台与内外圆角弧面，结合 `shell_count` 校验（捕获封闭内腔）、双向布尔对称差（`BRepAlgoAPI_Cut`）与双向表面采样点到边界面距离（`BRepExtrema_DistShapeShape`，作为连续 Hausdorff 距离的离散采样下界）完成严格几何验收。
3. **默认严格世界坐标对比**：`brep-witness-bench compare` 默认禁止自动对齐；刚体对齐（`--allow-rigid-alignment`）为显式可选诊断，且同时保留 `strict_pass` 与 `aligned_pass`。
4. **受控对抗错误集 + 几何等价阴性对照 + 离线私有盲集**：公开集 `public_dev_v0.1` 包含 27 件受控阳性错误模型与 5 件等价阴性对照；私有盲集 `private_holdout_v0.2` 新增 30 件未见过标准件与 20 件临界偏移/对抗/跨导出器样件，严格留在公开树之外以检验真实泛化表现。
5. **与 STEP Witness 独立建仓、双协议适配器联动**：通过 [`adapters/step_witness_adapter.py`](adapters/step_witness_adapter.py) 同时接入 v1 与 v2（`cadparts-witness 0.2.0`）协议，严格区分适配器预筛、域内精度、全量错件检出率与去体积纯孔归因。

---

## 基线实测对照表（`public_dev_v0.1`，32 组对抗与等价配对）

以下数字全部由 `brep-witness-bench 0.2.0` 本机实跑生成（`reports/baselines_results.json`，Windows 11，Python 3.11.9，`cadquery-ocp 8.0.1.1.0`，`cadparts-witness 0.2.0`）：

| 评测基线 / 验证器 | 适配器预筛 | 实际执行 | 工具拒识 (`unsupported`) | 可评分 (`In-Scope/32`) | TP | FP | TN | FN | NV | 域内 P / R / F1 | 全量错件检出 (`TP/27`) | 耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **朴素体积检查器（Volume-Only）** | 0 | 32 | 0 | 32 / 32 (100%) | 13 | 0 | 5 | 14 | 0 | 1.0 / 0.4815 / **0.6500** | 48.15% | 1.73 s *(共享读取)* |
| **体积 + 包围盒（Volume+BBox）** | 0 | 32 | 0 | 32 / 32 (100%) | 15 | 0 | 5 | 12 | 0 | 1.0 / 0.5556 / **0.7143** | 55.56% | 1.73 s *(共享读取)* |
| **STEP Witness（`cadparts-witness 0.2.0`，schema v1）** | 11 *(8 无孔, 2 盲孔, 1 阶梯孔)* | 21 | 4 | 17 / 32 (53.1%) | 14 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 51.85% | 3.82 s |
| **STEP Witness（`cadparts-witness 0.2.0`，schema v2）** | 8 *(8 无孔)* | 24 | 4 | 20 / 32 (62.5%) | 17 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | **62.96%** | 3.58 s *(仅主批次)* |
| **BRep Witness Benchmark（全量 OCP 严格）** | 0 | 32 | 0 | 32 / 32 (100%) | **27** | **0** | **5** | **0** | **0** | **1.0 / 1.0 / 1.0000** | **100.00%** | 4.66 s |

结论解读：
- **朴素体积检查器**漏掉 **14 / 27（51.9%）** 个真实几何错误；加上包围盒后仍漏掉 **12 / 27（44.4%）**。
- **STEP Witness schema v2（`cadparts-witness 0.2.0`）**将可评分覆盖率从 **17/32（53.1%）** 提升至 **20/32（62.5%）**，全量错件检出率从 **51.85%** 提升至 **62.96%**（`17/17 TP, 3/3 TN, 0 FP, 0 FN`）；表中耗时（`3.58 s`）仅统计主 `verify-batch` 批次，不含可选的去体积归因重跑。关闭体积检查重跑（`holes_only_attribution`）依然保持 **`17/27（62.96%）`**（9 件纯孔项触发 + 8 件孔与体积共同触发，0 件纯体积触发）。
- **BRep Witness 全量引擎**在公开开发集上取得 **`27/27 TP, 5/5 TN, 0 FP, 0 FN, 0 NV`（`F1 = 1.0000`）**；该分数仅代表公开开发集表现，未知模型的泛化能力见下方盲测集结果。

---

## 私有盲集实测结果（`private_holdout_v0.2`，50 件未见过模型）

为防止阈值过拟合，在公开仓库之外独立构建并冻结了 50 件未见过模型（**30 件全新 SOLIDWORKS 2026 标准件**全部通过 `30/30` 三源真值仲裁 + **20 件盲测临界偏移/对抗/跨导出器配对**：14 件阳性错件 + 6 件阴性等价对照，覆盖 SOLIDWORKS 2026 Parasolid STEP AP214/AP203、FreeCAD 26.3.0 OCCT 8.0 STEP AP214 与 build123d 0.15.0 OCCT 8.0 STEP AP214），在**不回调任何冻结阈值**的前提下一次实跑完成（脱敏汇总证据：[`reports/holdout_v0.2_summary.json`](reports/holdout_v0.2_summary.json)）：

- **未见过标准件（`H01`–`H30`）**：**30 / 30 PASS**（0 失败，0 `NOT_VERIFIED`，`130/130` 清单 SHA-256 哈希 + `30/30` 解析/SW/OCP 三源真值全过）。
- **跨导出器与协议泛化（Parasolid AP214 参考 vs FreeCAD 26.3.0 / build123d 0.15.0 OCCT AP214 导出 + SW AP203 旋转等价对照）**：全部 6 组跨导出器/AP203 配对实现 **0 FP / 0 FN**（4 件等价负对照 `SymDiff = 0.0 mm³`，2 件跨导出器错件 `2/2 TP`；冻结原件 `HEQ06` 实测文件头为 `STEP AP203 / CONFIG_CONTROL_DESIGN`）。*注：本机构建环境未安装 ACIS/ASM 或 CGM 等第三几何内核，该类内核验证留待后续扩展。*

| 评测基线 / 验证器（`private_holdout_v0.2`，20 组盲测配对） | 适配器预筛 | 实际执行 | 可评分 (`In-Scope/20`) | TP | FP | TN | FN | NV | 域内 P / R / F1 | 全量错件检出 (`TP/14`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **朴素体积检查器（Volume-Only）** | 0 | 20 | 20 / 20 (100%) | 4 | 0 | 6 | 10 | 0 | 1.0 / 0.2857 / **0.4444** | 28.57% |
| **体积 + 包围盒（Volume+BBox）** | 0 | 20 | 20 / 20 (100%) | 4 | 0 | 6 | 10 | 0 | 1.0 / 0.2857 / **0.4444** | 28.57% |
| **STEP Witness（`cadparts-witness 0.2.0`，schema v1）** | 9 | 11 | 11 / 20 (55.0%) | 7 | 0 | 4 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 50.00% |
| **STEP Witness（`cadparts-witness 0.2.0`，schema v2）** | 5 | 15 | 15 / 20 (75.0%) | 10 | 0 | 5 | 0 | 0 | **1.0 / 1.0 / 1.0000** | **71.43%** *(去体积仍 71.43%)* |
| **BRep Witness Benchmark（全量 OCP 严格）** | 0 | 20 | 20 / 20 (100%) | **14** | **1** | **5** | **0** | **0** | 0.9333 / **1.0** / **0.9655** | **100.00%** |

> **盲测如实披露（临界样件 `HEQ01` 暴露 1 例过严 FP）**：在不回调 `0.1.0` 冻结阈值的前提下，BRep Witness Strict 取得 `100%` 错件召回（`14/14 TP, 0 FN`），并准确区分了精密档临界对（`+0.003 mm` TN vs `+0.008 mm` TP，相对 `0.005 mm` 容差），但**在标准档临界负对照 `HEQ01` 上触发 1 例 FP**（`Ø12 × 16 mm` 通孔偏移 `+0.04 mm`，在 `hole_center_mm = 0.05 mm` 与 `surface_distance_mm = 0.05 mm` 容差内）：虽然孔心误差（`0.04 mm`）与表面采样距离（`0.04 mm`）均通过，但布尔对称差 `~ 2·D·T·δ = 15.36 mm³` 超过了按体积缩放的固定上限 `max(1.0, 1e-4·V) = 10.47 mm³`。反观直接按孔位/孔径/深度公差判定的 STEP Witness v2（`cadparts-witness 0.2.0`），在域内 15 件上取得 `10/10 TP, 5/5 TN (0 FP)`，精准分离 `+0.04` vs `+0.06 mm` 及 `+0.003` vs `+0.008 mm`。机理详见 [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md)。

---

## 全项验收摘要（`v0.2.0`）

| 验收项 | 实测结果 | 证据文件 |
| :--- | :--- | :--- |
| 冻结 `public_dev_v0.1` 标准件（A–F 组 30 件） | **30 / 30 PASS**（0 失败，0 `NOT_VERIFIED`，全部 30 件 OCP 与解析理论体积偏差 `0.0000 mm³`） | `reports/benchmark_results.json` |
| 冻结 `public_dev_v0.1` 清单完整性与三源一致性 | **PASS**（`159/159` SHA-256 哈希 + `30/30` 解析/SW/OCP 三源校验，`protocol_version = 0.1.0` 未改动） | `benchmarks/dataset_manifest.json`, `brep-witness-bench verify-dataset` |
| 私有盲集 `private_holdout_v0.2`（50 件未见过模型） | 标准件 **30/30 PASS**；严格引擎 **14 TP / 1 FP / 5 TN / 0 FN**（`F1 = 0.9655`）；STEP Witness v2 域内 **10 TP / 5 TN**（`In-Scope F1 = 1.0`） | `reports/holdout_v0.2_summary.json` |
| 自动化测试与静态检查 | **pytest 65 / 65 PASS**（含 STEP Witness v2 适配器、薄底/隔板阶梯孔拆分、路径限根、盲集清单双向对账/防重/防伪/null 与类型/大整数溢出/空列表与类别校验/内嵌 POSIX 路径脱敏合并分桶与失败码贯通、sdist `.tar.gz` 隐私、封闭内腔、三态基线与 Python 3.10 兼容），**Ruff 0 错误** | `tests/`, `.github/workflows/ci.yml` |
| 发布资产隐私与元数据审计（中性 STEP/PNG/HTML/Wheel/sdist/源码 ZIP） | **CLEAN（0 本地隐私告警）**；原生 `.sldprt` **不随任何公开包发布** | `src/brep_witness_bench/privacy.py`, `.github/workflows/ci.yml` |
| CI 矩阵（editable）与脱离源码树 Wheel 干净安装证据 | **远端 CI** 覆盖 Ubuntu/Windows × Python 3.10/3.11/3.12（editable 安装）；**独立 Wheel 干净安装**在源码树外临时环境验证 `verify-dataset`、`run --suite all`、`baselines --cadparts-bin --step-witness-schema both` 与 `pytest 65/65` | `.github/workflows/ci.yml`, `docs/REPRODUCE.md` |

---

## 快速上手

### 方式一：直接从 PyPI 安装 CLI（用于检查或比对你自己的 STEP 文件）

```powershell
python -m pip install brep-witness-bench
brep-witness-bench inspect path/to/your_part.step
brep-witness-bench compare path/to/ref.step path/to/candidate.step
```

> **代码包与数据集分流说明**：PyPI Wheel（约 `80 KB`）仅包含 Python 验证引擎与 CLI，**不包含**约 12 MB 的 `benchmarks/` 基准数据集。如需运行 `verify-dataset`、`run --suite all` 或 `baselines`，请克隆本仓库或从 [GitHub Releases](https://github.com/xqj0423/brep-witness-bench/releases) 下载解压 `brep-witness-bench-v0.2.0-source-and-dataset.zip`，并在命令中传入 `--benchmarks-dir <解压目录>/benchmarks`（或在仓库根目录执行）。

### 方式二：在源码仓库根目录复现全量 62 模型基准套件

```powershell
python -m pip install -e ".[dev]"

# Windows 中文/非 ASCII 目录提示：editable 安装可能出现安装成功但 CLI 无法导入包，请改用普通安装：
# uv pip install --python .venv/Scripts/python.exe ".[dev]"
# （或：python -m pip install ".[dev]"）

# 校验冻结公开集完整性（159 项 SHA-256 + 30 件三源真值）
brep-witness-bench verify-dataset --benchmarks-dir benchmarks

# 检查 / 校验 / 严格对比 STEP 模型
brep-witness-bench inspect benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step
brep-witness-bench validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step --spec benchmarks/holes/B01_single_through_hole/specification.json
brep-witness-bench compare benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step benchmarks/discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step

# 运行全量 62 模型套件并生成独立交互式 3D HTML 报告
brep-witness-bench run --suite all --output reports/benchmark_results.json
brep-witness-bench report --format html --input reports/benchmark_results.json --output reports/benchmark_report.html

# 运行基线对照（支持 --step-witness-schema both 同时实测 v1 与 v2）
brep-witness-bench baselines --cadparts-bin /path/to/cadparts --step-witness-schema both --output reports/baselines_results.json

# 校验并评测外部私有盲集目录（注：private_holdout_v0.2 因冻结 0.1.0 容差下存在已知 HEQ01 临界 FP，run-holdout 会按 fail-closed 规则返回退出码 1）
brep-witness-bench run-holdout --holdout-dir /path/to/private-holdout/v0.2 --cadparts-bin /path/to/cadparts --summary-output reports/holdout_v0.2_summary.json
```

---

## 许可证说明

- **源代码**（`src/`、`adapters/`、`builders/`、`tests/`、`examples/`、`scripts/`）：**Apache-2.0**（[`LICENSE`](LICENSE)）。
- **原创数据集与文档**（`benchmarks/`、`schemas/`、`docs/`、`README*.md`、`reports/`）：**CC-BY-4.0**（[`LICENSE-DATA`](LICENSE-DATA)）。
- **Dutchman #2092 CC0-1.0 单列说明**：本项目未复用 Dutchman #1975/#2092 的任何样件；后续如复用其中 14 件 CC0-1.0 样件，将继续单独标注 **CC0-1.0** 并单列清单，不重签为 CC-BY-4.0。第三方依赖与排除文件详见 [`docs/LICENSING.md`](docs/LICENSING.md)。
