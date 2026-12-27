# BRep Witness Benchmark (`brep-witness-bench`)

> A reproducible parametric CAD geometry benchmark and independent **Open CASCADE (OCP)** verification suite for CAD kernels, STEP translators, geometry validators, and AI CAD Agents.

[STEP Witness](https://github.com/xqj0423/cad_parts) checks Z-axis bores in STEP plates/solids against independent JSON specifications. The benchmark includes an adapter supporting both v1 (legacy through-bore) and v2 (Z-axis holes and opted-in exterior chamfers) schemas alongside naive baselines. Install `brep-witness-bench[step-witness]` on Python 3.12+ for the optional `cadparts-witness>=0.3.0` baseline, or point the adapter to a separate STEP Witness environment.

[中文文档 (README.zh-CN.md)](README.zh-CN.md) · [Protocol & Split](docs/BENCHMARK_PROTOCOL.md) · [Architecture](docs/ARCHITECTURE.md) · [Limitations](docs/LIMITATIONS.md) · [Licensing](docs/LICENSING.md) · [Name Audit](docs/NAME_AUDIT.md) · [Reproduce](docs/REPRODUCE.md) · [Changelog](CHANGELOG.md)

## Why BRep Witness Benchmark?

In `public_dev_v0.1`, a **Volume-Only** check misses **14 / 27 (51.9%)** of the controlled errors, and adding a **Bounding Box** check still misses **12 / 27 (44.4%)**: two STEP solids can share the **exact same volume, surface area, bounding box, and hole count**, yet have shifted hole centers (`+0.01 / +0.1 / +1.0 mm`), swapped asymmetric chamfer directions, inverted counterbores, unmerged bodies, wrong mirror planes, or rotated coordinate frames. On the unseen 50-model **`private_holdout_v0.2`** blind split, both Volume-Only and Volume+BBox miss **10 / 14 (71.4%)** errors (`F1 = 0.4444`).

**BRep Witness Benchmark** (`brep-witness-bench`) provides an offline, cross-platform benchmark and independent B-Rep verification engine:

1. **Three-Source Separated Ground Truth** — Analytical closed-form math (`math_truth.py`), SOLIDWORKS 2026 measurements, and independent Open CASCADE 8.0 readings are strictly separated with explicit conflict arbitration rules ([`docs/BENCHMARK_PROTOCOL.md`](docs/BENCHMARK_PROTOCOL.md)).
2. **Independent Offline Open CASCADE Validator (`brep_witness_bench`)** — Runs on Windows and Linux without SOLIDWORKS (Python `3.10+`). Separates holes, cylindrical bosses, and internal/external fillet arcs via `BRepClass3d_SolidClassifier` (with multi-scale micro probing for thin-floor blind holes and solid-septum checks for coaxial bores), verifies `shell_count` (catching closed internal cavities), computes bidirectional Boolean symmetric difference (`BRepAlgoAPI_Cut`), and measures bidirectional on-surface sampled point-to-boundary-face distances (`BRepExtrema_DistShapeShape`, a sampling lower bound on continuous Hausdorff distance).
3. **Strict World-Coordinate Default** — `brep-witness-bench compare` checks models in native world coordinates by default; rigid alignment (`--allow-rigid-alignment`) is opt-in only and always reports `strict_pass` alongside `aligned_pass`.
4. **Controlled Adversarial Errors + Equivalent Negative Controls + Private Blind Holdout** — `public_dev_v0.1` provides 27 positive controlled error models + 5 equivalent negative controls; `private_holdout_v0.2` adds 30 unseen standard parts + 20 unseen boundary/adversarial/cross-exporter cases kept strictly outside the public tree to expose real generalization behavior (including threshold-boundary coupling).
5. **Companion Ecosystem with STEP Witness** — Independent repository linked via [`adapters/step_witness_adapter.py`](adapters/step_witness_adapter.py) supporting both v1 and v2 (`cadparts-witness>=0.3.0` for current scoring) contracts, reporting in-scope accuracy, coverage, full-suite error detection, and no-volume attribution side by side.

---

## Baseline Comparison Results (`public_dev_v0.1`, 32 Adversarial & Equivalent Pairs)

Historical results measured locally with `brep-witness-bench 0.2.0` (`reports/baselines_results.json`, Windows 11, Python 3.11.9, `cadquery-ocp 8.0.1.1.0`, `cadparts-witness 0.2.0`):

| Evaluator / Baseline | Pre-Filtered | Executed | Tool Unsupported | Scored (`In-Scope/32`) | TP | FP | TN | FN | NV | In-Scope P / R / F1 | Full-Suite Error Det (`TP/27`) | Runtime |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Naive Volume-Only Checker** | 0 | 32 | 0 | 32 / 32 (100%) | 13 | 0 | 5 | 14 | 0 | 1.0 / 0.4815 / **0.6500** | 48.15% | 1.73 s *(shared pass)* |
| **Naive Volume + BBox Checker** | 0 | 32 | 0 | 32 / 32 (100%) | 15 | 0 | 5 | 12 | 0 | 1.0 / 0.5556 / **0.7143** | 55.56% | 1.73 s *(shared pass)* |
| **STEP Witness (`cadparts-witness 0.2.0`, schema v1)** | 11 *(8 no-hole, 2 blind, 1 stepped)* | 21 | 4 | 17 / 32 (53.1%) | 14 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 51.85% | 3.82 s |
| **STEP Witness (`cadparts-witness 0.2.0`, schema v2)** | 8 *(8 no-hole)* | 24 | 4 | 20 / 32 (62.5%) | 17 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | **62.96%** | 3.58 s *(primary pass)* |
| **BRep Witness Benchmark (Full OCP Strict)** | 0 | 32 | 0 | 32 / 32 (100%) | **27** | **0** | **5** | **0** | **0** | **1.0 / 1.0 / 1.0000** | **100.00%** | 4.66 s |

Key takeaways on `public_dev_v0.1`:
- **Naive Volume-Only** misses **14 / 27 (51.9%)** errors; adding **BBox** still misses **12 / 27 (44.4%)**.
- **STEP Witness schema v2 (`cadparts-witness 0.2.0`)** expands scored coverage from **17/32 (53.1%)** to **20/32 (62.5%)** and full-suite error detection from **51.85%** to **62.96%** (`17/17 TP, 3/3 TN, 0 FP, 0 FN`). The reported runtime (`3.58 s`) covers the primary `verify-batch` pass only and excludes the optional no-volume attribution rerun. Re-running schema v2 with volume checks removed (`holes_only_attribution`) preserves **`17/27 (62.96%)`** (`9` detected by holes only, `8` by both holes and volume, `0` volume-only).
- **Full BRep Witness Engine** achieves **`27/27 TP, 5/5 TN, 0 FP, 0 FN, 0 NV`** (`F1 = 1.0000`) on the public dev set. Note that `F1 = 1.0` on `public_dev_v0.1` does not imply zero error on unseen models—see the blind holdout below.

---

## Private Blind Holdout Results (`private_holdout_v0.2`, 50 Unseen Models)

To guard against threshold overfitting, 50 unseen models (**30 unseen SOLIDWORKS 2026 standard parts** passing `30/30` three-source truth arbitration + **20 unseen boundary/adversarial/cross-exporter pairs**: 14 positive errors and 6 negative equivalents across SOLIDWORKS 2026 Parasolid STEP AP214/AP203, FreeCAD 26.3.0 OCCT 8.0 STEP AP214, and build123d 0.15.0 OCCT 8.0 STEP AP214) were built and evaluated strictly outside the public tree with **zero threshold retuning** (sanitized aggregate evidence: [`reports/holdout_v0.2_summary.json`](reports/holdout_v0.2_summary.json)):

- **Unseen Standard Parts (`H01`–`H30`)**: **30 / 30 PASS** (`0` fail, `0` `NOT_VERIFIED`, `130/130` manifest SHA-256 hashes, `30/30` three-source analytical/SW/OCP arbitration).
- **Cross-Exporter & Protocol Generalization (Parasolid AP214 ref vs FreeCAD 26.3.0 / build123d 0.15.0 OCCT AP214 exports + SW AP203 revolve control)**: **0 FP / 0 FN** across all 6 cross-exporter/AP203 pairs (`SymDiff = 0.0 mm³` on all 4 equivalent negative controls; `2/2 TP` on FreeCAD/build123d errors; note that frozen `HEQ06` carries actual header `STEP AP203 / CONFIG_CONTROL_DESIGN`). *(Non-Parasolid/non-OCCT kernels such as ACIS/ASM and CGM are not yet installed on the build host and remain planned for a later split.)*

| Evaluator / Baseline (`private_holdout_v0.2`, 20 Blind Pairs) | Pre-Filtered | Executed | Scored (`In-Scope/20`) | TP | FP | TN | FN | NV | In-Scope P / R / F1 | Full-Suite Error Det (`TP/14`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Naive Volume-Only Checker** | 0 | 20 | 20 / 20 (100%) | 4 | 0 | 6 | 10 | 0 | 1.0 / 0.2857 / **0.4444** | 28.57% |
| **Naive Volume + BBox Checker** | 0 | 20 | 20 / 20 (100%) | 4 | 0 | 6 | 10 | 0 | 1.0 / 0.2857 / **0.4444** | 28.57% |
| **STEP Witness (`cadparts-witness 0.2.0`, schema v1)** | 9 | 11 | 11 / 20 (55.0%) | 7 | 0 | 4 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 50.00% |
| **STEP Witness (`cadparts-witness 0.2.0`, schema v2)** | 5 | 15 | 15 / 20 (75.0%) | 10 | 0 | 5 | 0 | 0 | **1.0 / 1.0 / 1.0000** | **71.43%** *(no-vol: 71.43%)* |
| **BRep Witness Benchmark (Full OCP Strict)** | 0 | 20 | 20 / 20 (100%) | **14** | **1** | **5** | **0** | **0** | 0.9333 / **1.0** / **0.9655** | **100.00%** |

> **Honest Blind-Holdout Finding (`1 FP` on boundary case `HEQ01`)**: Under frozen `0.1.0` tolerances (not retuned after holdout evaluation), BRep Witness Strict achieves `100%` recall (`14/14 TP`, `0 FN`) and passes the precision-tier boundary pair (`+0.003 mm` TN vs `+0.008 mm` TP against `0.005 mm`), **but triggers 1 false positive** on standard-tier boundary case `HEQ01` (a `Ø12 × 16 mm` hole shifted `+0.04 mm`, within `hole_center_mm = 0.05 mm` and `surface_distance_mm = 0.05 mm`). Both hole-center (`0.04 mm`) and sampled surface distance (`0.04 mm`) pass, yet the Boolean symmetric difference (`~ 2·D·T·δ = 15.36 mm³`) exceeds the volume-scaled cap `max(1.0, 1e-4·V) = 10.47 mm³`. Meanwhile, STEP Witness v2 (`cadparts-witness 0.2.0`) evaluates hole position/diameter/depth tolerances directly and scores `10/10 TP, 5/5 TN (0 FP)` in scope, cleanly separating `+0.04` vs `+0.06 mm` and `+0.003` vs `+0.008 mm`. See [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

---

## Full Verification Summary (`v0.2.0`)

| Check | Measured Result | Evidence |
| :--- | :--- | :--- |
| Frozen `public_dev_v0.1` Standard Suite (`A01`–`F05`, 30 parts) | **30 / 30 PASS** (`0` fail, `0` `NOT_VERIFIED`, max \|OCP − Theory\| volume error `0.0000 mm³`) | `reports/benchmark_results.json` |
| Frozen `public_dev_v0.1` Manifest Integrity & Three-Source Consistency | **PASS** (`159/159` SHA-256 hashes + `30/30` analytical/SW/OCP cross-check, `protocol_version = 0.1.0` untouched) | `benchmarks/dataset_manifest.json`, `brep-witness-bench verify-dataset` |
| Private Blind Holdout (`private_holdout_v0.2`, 50 unseen models) | **30 / 30** standard PASS; **14 TP / 1 FP / 5 TN / 0 FN** (`F1 = 0.9655`) Strict; **10 TP / 5 TN** (`In-Scope F1 = 1.0`) STEP Witness v2 | `reports/holdout_v0.2_summary.json` |
| Automated Test Suite & Static Checks | **66 / 66 pytest PASS** (incl. v2 STEP Witness adapter, thin-floor/septum split, path confinement, holdout bidirectional manifest & tamper/dup/null/type/overflow/empty-list/category/strict-slash-allowlist-redaction/bucket-merge/failure-code gates, sdist `.tar.gz` privacy, closed cavity, tri-state baselines, Python 3.10 compatibility), **Ruff 0 errors** | `tests/`, `.github/workflows/ci.yml` |
| Published-Artifact Privacy Audit (Neutral STEP + PNG + HTML + Wheel + sdist + Source ZIP) | **CLEAN (`0` local leaks, `0` emails/tokens/hostnames)**; native `.sldprt` binaries are **withheld** | `src/brep_witness_bench/privacy.py`, `.github/workflows/ci.yml` |
| Editable CI Matrix vs Clean-Room Wheel Install Evidence | **CI matrix** runs editable install across Ubuntu/Windows × Python 3.10/3.11/3.12; **Clean-room wheel install** is verified outside the repo tree (`verify-dataset`, `run --suite all`, `baselines --cadparts-bin --step-witness-schema both`, `pytest 66/66`) | `.github/workflows/ci.yml`, `docs/REPRODUCE.md` |

---

## Dataset Splits & Protocol

- **`public_dev_v0.1` (62 models + 5 AI Agent tasks, frozen)** — 30 standard parts (Groups A–F), 5 Group F decoys, 22 controlled adversarial error models (`ADV01`–`ADV22`), 5 equivalent controls (`EQ01`–`EQ05`), plus 5 bilingual CN/EN AI CAD Agent tasks (`TASK01`–`TASK05`). Per-file SHA-256 hashes remain frozen in [`benchmarks/dataset_manifest.json`](benchmarks/dataset_manifest.json).
- **`synthetic_unit_regressions` (5 programmatic OCCT B-Rep counterexamples)** — Closed `1×1×1 mm` internal cavity, `0.10 mm` thin-floor blind hole, disjoint coaxial blind holes, `0.10 mm` solid septum opposing blind holes, and obfuscated unknown STEP units.
- **`private_holdout_v0.2` (50 unseen models, kept offline outside public repo)** — 30 unseen SOLIDWORKS 2026 standard parts + 20 unseen boundary/adversarial/cross-exporter pairs (FreeCAD 26.3.0 AP214, build123d 0.15.0 AP214, SOLIDWORKS AP203 revolve control). Only sanitized aggregate metrics are committed in [`reports/holdout_v0.2_summary.json`](reports/holdout_v0.2_summary.json).

---

## Quick Start

### Option A: Install the CLI from PyPI (for inspecting/comparing your own STEP files)

```bash
python -m pip install brep-witness-bench
brep-witness-bench inspect path/to/your_part.step
brep-witness-bench compare path/to/ref.step path/to/candidate.step
```

> **Dataset separation note:** The PyPI wheel (`~80 KB`) ships the Python verification engine and CLI only; it does **not** bundle the 12 MB `benchmarks/` dataset. To run `verify-dataset`, `run --suite all`, or `baselines`, clone this repository at the matching release tag and pass `--benchmarks-dir <unpacked>/benchmarks` (or run from the repository root).

### Option B: Run the full 62-model benchmark suite from a source checkout

```bash
# Install in a dedicated Python 3.10+ virtual environment from the repo root
python -m pip install -e ".[dev]"

# Windows non-ASCII / Chinese path note: editable installs may fail to import
# the package under non-ASCII paths; use a standard (non-editable) install instead:
# uv pip install --python .venv/Scripts/python.exe ".[dev]"
# (or: python -m pip install ".[dev]")

# Verify frozen public_dev_v0.1 integrity (159 SHA-256 hashes + 30 three-source truth checks)
brep-witness-bench verify-dataset --benchmarks-dir benchmarks

# Inspect / validate / compare STEP models (no SOLIDWORKS needed)
brep-witness-bench inspect benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step
brep-witness-bench validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step \
  --spec benchmarks/holes/B01_single_through_hole/specification.json
brep-witness-bench compare \
  benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step \
  benchmarks/discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step

# Run full 62-model benchmark suite & generate standalone interactive 3D HTML report
brep-witness-bench run --suite all --output reports/benchmark_results.json
brep-witness-bench report --format html --input reports/benchmark_results.json --output reports/benchmark_report.html

# Run baseline comparison (v1 & v2 STEP Witness schemas via --cadparts-bin)
brep-witness-bench baselines --cadparts-bin /path/to/cadparts --step-witness-schema both --output reports/baselines_results.json

# Verify & evaluate an external private holdout split
# (Note: on private_holdout_v0.2, `run-holdout` exits 1 fail-closed due to the known HEQ01 boundary FP under frozen 0.1.0 tolerances)
brep-witness-bench run-holdout --holdout-dir /path/to/private-holdout/v0.2 \
  --cadparts-bin /path/to/cadparts --summary-output reports/holdout_v0.2_summary.json

# Evaluate an AI CAD Agent candidate STEP file
brep-witness-bench evaluate benchmarks/fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step \
  --task benchmarks/agent_tasks/TASK01_mounting_plate_r3_4holes.json
```

---

## Licensing

- **Code** (`src/`, `adapters/`, `builders/`, `tests/`, `examples/`, `scripts/`): **Apache-2.0** ([`LICENSE`](LICENSE)).
- **Original Dataset & Documentation** (`benchmarks/`, `schemas/`, `docs/`, `README*.md`, `reports/`): **CC-BY-4.0** ([`LICENSE-DATA`](LICENSE-DATA)).
- **Dutchman #2092 CC0-1.0 Rule**: Zero specimens from Dutchman #1975/#2092 are included; if any of the 14 Dutchman #2092 CC0-1.0 specimens are reused in a future release, they will remain labeled **CC0-1.0** in a dedicated manifest. See [`docs/LICENSING.md`](docs/LICENSING.md) for complete third-party dependency boundaries and excluded files.
