# BRep Witness Benchmark (`brep-witness-bench`)

> A reproducible parametric CAD geometry benchmark and independent **Open CASCADE (OCP)** verification suite for CAD kernels, STEP translators, geometry validators, and AI CAD Agents.

[STEP Witness](https://github.com/xqj0423/cad_parts) checks plate bores against independent JSON specifications. The benchmark includes an adapter for running it as a baseline on supported cases.

[中文文档 (README.zh-CN.md)](README.zh-CN.md) · [Protocol & Split](docs/BENCHMARK_PROTOCOL.md) · [Architecture](docs/ARCHITECTURE.md) · [Limitations](docs/LIMITATIONS.md) · [Licensing](docs/LICENSING.md) · [Name Audit](docs/NAME_AUDIT.md) · [Reproduce](docs/REPRODUCE.md)

## Why BRep Witness Benchmark?

Naive checks (file existence, bounding box, or volume matching) miss **14 / 27 (51.9%)** of the controlled errors in `public_dev_v0.1`: two STEP solids can share the **exact same volume, surface area, bounding box, and hole count**, yet have shifted hole centers (`+0.01 / +0.1 / +1.0 mm`), swapped asymmetric chamfer directions, inverted counterbores, unmerged bodies, wrong mirror planes, or rotated coordinate frames.

**BRep Witness Benchmark** (`brep-witness-bench`) provides an offline, cross-platform benchmark and independent B-Rep verification engine:

1. **Three-Source Separated Ground Truth** — Analytical closed-form math (`math_truth.py`), SOLIDWORKS 2026 measurements, and independent Open CASCADE 8.0 readings are strictly separated with explicit conflict arbitration rules ([`docs/BENCHMARK_PROTOCOL.md`](docs/BENCHMARK_PROTOCOL.md)).
2. **Independent Offline Open CASCADE Validator (`brep_witness_bench`)** — Runs on Windows and Linux without SOLIDWORKS. Separates holes, cylindrical bosses, and internal/external fillet arcs via `BRepClass3d_SolidClassifier` (with multi-scale micro probing for thin-floor blind holes and solid-septum checks for coaxial bores), verifies `shell_count` (catching closed internal cavities), computes bidirectional Boolean symmetric difference (`BRepAlgoAPI_Cut`), and measures exact point-to-boundary-face distances (`BRepExtrema_DistShapeShape`).
3. **Strict World-Coordinate Default** — `brep-witness-bench compare` checks models in native world coordinates by default; rigid alignment (`--allow-rigid-alignment`) is opt-in only and always reports `strict_pass` alongside `aligned_pass`.
4. **Controlled Adversarial Errors + Equivalent Negative Controls** — 27 positive controlled error models + 5 geometrically equivalent negative controls (different feature history, Revolve vs Extrude, 2D sketch fillet vs 3D fillet, OCCT STEP AP242 vs SOLIDWORKS AP214) to measure both **Recall** and **False Positive Rate**.
5. **Companion Ecosystem with STEP Witness** — Independent repository linked via [`adapters/step_witness_adapter.py`](adapters/step_witness_adapter.py) to benchmark **STEP Witness** (`cadparts-witness`) strictly within its documented Z-through-hole scope alongside naive baselines.

---

## Baseline Comparison Results (`public_dev_v0.1`, 32 Adversarial & Equivalent Pairs)

Measured live locally (`reports/baselines_results.json`, Windows 11, Python 3.11.9, `cadquery-ocp 8.0.1.1.0`, `cadparts-witness 0.1.0`):

| Evaluator / Baseline | Pre-Filtered | Executed | Tool Unsupported | Scored (`In-Scope/32`) | TP | FP | TN | FN | NV | In-Scope P / R / F1 | Full-Suite Error Det (`TP/27`) | Runtime |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Naive Volume-Only Checker** | 0 | 32 | 0 | 32 / 32 (100%) | 13 | 0 | 5 | 14 | 0 | 1.0 / 0.4815 / **0.6500** | 48.15% | 1.63 s *(shared pass)* |
| **Naive Volume + BBox Checker** | 0 | 32 | 0 | 32 / 32 (100%) | 15 | 0 | 5 | 12 | 0 | 1.0 / 0.5556 / **0.7143** | 55.56% | 1.63 s *(shared pass)* |
| **STEP Witness (`cadparts-witness 0.1.0` adapter)** | 11 *(8 no-hole, 2 blind, 1 stepped)* | 21 | 4 | 17 / 32 (53.1%) | 14 | 0 | 3 | 0 | 0 | **1.0 / 1.0 / 1.0000** | 51.85% | 3.85 s |
| **BRep Witness Benchmark (Full OCP Strict)** | 0 | 32 | 0 | 32 / 32 (100%) | **27** | **0** | **5** | **0** | **0** | **1.0 / 1.0 / 1.0000** | **100.00%** | 4.39 s |

Key takeaways:
- **Naive Volume-Only** misses **14 / 27** real errors (all hole shifts, equal-volume shape swap, inverted counterbore, chamfer direction flip, mirror error, unmerged bodies, 90° rotation, circular phase shift, wrong pattern skip). Adding **BBox** still misses **12 / 27**. Both naive baselines share one OCP load + mass/bbox pass.
- **STEP Witness** (`cadparts-witness 0.1.0`) is dispatched 21 cases whose reference specs contain Z-through holes (11 non-through/no-hole reference specs are pre-filtered by the adapter's documented rule); of the 21 executed cases, STEP Witness returns `unsupported` on 4 non-plate geometries (`ADV12`, `ADV13`, `ADV19`, `F05`) and achieves **`14/14 TP, 3/3 TN, 0 FP, 0 FN` (`In-Scope F1 = 1.0000`)** on all 17 scored Z-through-hole plate pairs. Note that In-Scope F1 measures accuracy within STEP Witness's target domain and is reported alongside Full-Suite Error Detection (`51.85%`).
- **Full BRep Witness Engine** achieves **`27/27 TP, 5/5 TN, 0 FP, 0 FN, 0 NV`** across all 32 pairs (`F1 = 1.0000`).

---

## Full Verification Summary (`public_dev_v0.1`)

| Check | Measured Result | Evidence |
| :--- | :--- | :--- |
| Standard Parametric Suite (`A01`–`F05`, 30 parts) | **30 / 30 PASS** (`0` fail, `0` `NOT_VERIFIED`, max \|OCP − Theory\| volume error `0.0000 mm³`) | `reports/benchmark_results.json` |
| Dataset Manifest Integrity & Three-Source Consistency | **PASS** (`159/159` SHA-256 hashes + `30/30` analytical/SW/OCP cross-check) | `benchmarks/dataset_manifest.json`, `brep-witness-bench verify-dataset` |
| Single-Model `validate` Error Sweep | **27 / 27** positive error models rejected against reference `specification.json` | `tests/test_codex_regressions.py` |
| Automated Test Suite & Static Checks | **41 / 41 pytest PASS** (incl. closed cavity, thin floor/septum, tri-state `NOT_VERIFIED` baselines, manifest tamper, PNG/HTML privacy, template discovery, and Python 3.10 compatibility), **Ruff 0 errors** | `tests/`, `.github/workflows/ci.yml` |
| Published-Artifact Privacy Audit (Neutral STEP + PNG + HTML + Wheel + Source ZIP) | **CLEAN (`0` local leaks, `0` emails/tokens/hostnames)**; native `.sldprt` binaries are **withheld from `v0.1.0`** | `src/brep_witness_bench/privacy.py`, `.github/workflows/ci.yml` |
| Clean-Room Wheel Install & Full CLI Verification (Outside Repo) | **Verified** in isolated temporary venv (`run --suite all`, `verify-dataset`, `baselines --cadparts-bin`, `pytest 41/41`) | `docs/REPRODUCE.md`, `.github/workflows/ci.yml` |

---

## Dataset Splits & Frozen Protocol (`v0.1.0`)

- **`public_dev_v0.1` (62 models + 5 AI Agent tasks)** — 30 standard parts (Groups A–F), 5 Group F decoys, 22 controlled adversarial error models (`ADV01`–`ADV22`), 5 equivalent controls (`EQ01`–`EQ05`), plus 5 bilingual CN/EN AI CAD Agent tasks (`TASK01`–`TASK05`). Per-file SHA-256 hashes are frozen in [`benchmarks/dataset_manifest.json`](benchmarks/dataset_manifest.json).
- **`synthetic_unit_regressions` (5 programmatic OCCT B-Rep counterexamples)** — Closed `1×1×1 mm` internal cavity, `0.10 mm` thin-floor blind hole, disjoint coaxial blind holes, `0.10 mm` solid septum opposing blind holes, and obfuscated unknown STEP units.
- **`private_holdout_v0.2` (reserved)** — Planned 30 unseen standard parts + 20 unseen adversarial & cross-kernel equivalents (FreeCAD/CadQuery/build123d) kept outside `v0.1.0` to prevent threshold overfitting.

---

## Quick Start

### Option A: Install the CLI from PyPI (for inspecting/comparing your own STEP files)

```bash
python -m pip install brep-witness-bench
brep-witness-bench inspect path/to/your_part.step
brep-witness-bench compare path/to/ref.step path/to/candidate.step
```

> **Dataset separation note:** The PyPI wheel (`~77 KB`) ships the Python verification engine and CLI only; it does **not** bundle the 12 MB `benchmarks/` dataset. To run `verify-dataset`, `run --suite all`, or `baselines`, either clone this repository or unpack `brep-witness-bench-v0.1.0-source-and-dataset.zip` from [GitHub Releases](https://github.com/xqj0423/brep-witness-bench/releases) and pass `--benchmarks-dir <unpacked>/benchmarks` (or run from the repository root).

### Option B: Run the full 62-model benchmark suite from a source checkout

```bash
# Install in a dedicated Python 3.10+ virtual environment from the repo root
python -m pip install -e ".[dev]"

# Windows non-ASCII / Chinese path note: editable installs may fail to import
# the package under non-ASCII paths; use a standard (non-editable) install instead:
# uv pip install --python .venv/Scripts/python.exe ".[dev]"
# (or: python -m pip install ".[dev]")

# Verify dataset integrity (159 SHA-256 hashes + 30 three-source truth checks)
brep-witness-bench verify-dataset --benchmarks-dir benchmarks

# Inspect a STEP model (no SOLIDWORKS needed)
brep-witness-bench inspect benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step

# Validate against independent analytical specification.json
brep-witness-bench validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step \
  --spec benchmarks/holes/B01_single_through_hole/specification.json

# Strict world-coordinate comparison of an equal-volume shifted-hole pair
brep-witness-bench compare \
  benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step \
  benchmarks/discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step

# Run full 62-model benchmark suite & generate standalone interactive 3D HTML report
brep-witness-bench run --suite all --output reports/benchmark_results.json
brep-witness-bench report --format html --input reports/benchmark_results.json --output reports/benchmark_report.html

# Run baseline comparison (add --cadparts-bin /path/to/cadparts to include STEP Witness)
brep-witness-bench baselines --output reports/baselines_results.json

# Evaluate an AI CAD Agent candidate STEP file
brep-witness-bench evaluate benchmarks/fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step \
  --task benchmarks/agent_tasks/TASK01_mounting_plate_r3_4holes.json
```

---

## Licensing

- **Code** (`src/`, `adapters/`, `builders/`, `tests/`, `examples/`, `scripts/`): **Apache-2.0** ([`LICENSE`](LICENSE)).
- **Original Dataset & Documentation** (`benchmarks/`, `schemas/`, `docs/`, `README*.md`): **CC-BY-4.0** ([`LICENSE-DATA`](LICENSE-DATA)).
- **Dutchman #2092 CC0-1.0 Rule**: Zero specimens from Dutchman #1975/#2092 are included in `v0.1.0`; if any of the 14 Dutchman #2092 CC0-1.0 specimens are reused in a future release, they will remain labeled **CC0-1.0** in a dedicated manifest. See [`docs/LICENSING.md`](docs/LICENSING.md) for complete third-party dependency boundaries and excluded files.
