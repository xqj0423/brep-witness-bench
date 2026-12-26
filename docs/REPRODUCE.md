# Reproducibility & Independent Verification Guide

This document provides exact, self-contained commands so any engineer or AI reviewer (including Codex) can independently reproduce every test, metric, and report from any cloned checkout of this repository.

## 1. Environment Setup (Offline-Capable Core Verification)

No SOLIDWORKS installation is required to run the core Open CASCADE (OCP) verifier, full benchmark suite, AI Agent evaluation, privacy audit, or pytest suite on Windows or Linux.

```powershell
# Run from the repository root (any cloned directory, including non-ASCII/Chinese paths)
uv venv .venv --python 3.11
uv pip install --python .venv/Scripts/python.exe ".[dev]"
```

Optional SOLIDWORKS 2026 COM builder dependencies (Windows only):

```powershell
uv pip install --python .venv/Scripts/python.exe ".[solidworks]"
```

## 2. Independent Verification Commands (No SOLIDWORKS Required)

```powershell
# Run from the repository root (on Linux/macOS replace `.venv/Scripts/<tool>.exe` with `.venv/bin/<tool>`)

# 1. Verify frozen dataset manifest, 159 SHA-256 hashes, and 30 three-source truth records
.venv/Scripts/brep-witness-bench.exe verify-dataset --benchmarks-dir benchmarks

# 2. Inspect a single STEP model
.venv/Scripts/brep-witness-bench.exe inspect benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step

# 3. Validate against independent analytical specification.json
.venv/Scripts/brep-witness-bench.exe validate benchmarks/holes/B01_single_through_hole/B01_single_through_hole.step --spec benchmarks/holes/B01_single_through_hole/specification.json

# 4. Compare an equal-volume wrong-hole-position pair (strict coordinates; expected FAIL, exit 1)
.venv/Scripts/brep-witness-bench.exe compare benchmarks/discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step benchmarks/discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step

# 5. Compare a 90-deg rotated model: strict mode (expected FAIL, exit 1) vs explicit rigid-aligned diagnostic (aligned_pass=True)
.venv/Scripts/brep-witness-bench.exe compare benchmarks/holes/B05_asymmetric_multi_hole_plate/B05_asymmetric_multi_hole_plate.step benchmarks/adversarial/ADV15_coord_rotation_90z/ADV15_coord_rotation_90z.step
.venv/Scripts/brep-witness-bench.exe compare benchmarks/holes/B05_asymmetric_multi_hole_plate/B05_asymmetric_multi_hole_plate.step benchmarks/adversarial/ADV15_coord_rotation_90z/ADV15_coord_rotation_90z.step --allow-rigid-alignment

# 6. Run the complete 62-model benchmark suite (30 standard + 32 adversarial/discrimination/equivalent)
.venv/Scripts/brep-witness-bench.exe run --suite all --output reports/benchmark_results.json

# 7. Regenerate the standalone offline interactive HTML report (with embedded 3D B-Rep viewer)
.venv/Scripts/brep-witness-bench.exe report --format html --input reports/benchmark_results.json --output reports/benchmark_report.html

# 8. Evaluate AI CAD Agent task (valid candidate PASS exit 0 vs missing-hole candidate FAIL exit 1)
.venv/Scripts/brep-witness-bench.exe evaluate benchmarks/fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step --task benchmarks/agent_tasks/TASK01_mounting_plate_r3_4holes.json
.venv/Scripts/brep-witness-bench.exe evaluate benchmarks/adversarial/ADV05_missing_hole/ADV05_missing_hole.step --task benchmarks/agent_tasks/TASK01_mounting_plate_r3_4holes.json

# 9. Privacy & metadata audit across all benchmark STEP/JSON/MD/PNG artifacts
.venv/Scripts/brep-witness-bench.exe privacy benchmarks

# 10. Automated unit & integration tests + Ruff static analysis
.venv/Scripts/pytest.exe -v
.venv/Scripts/ruff.exe check src adapters builders tests examples scripts
```

## 3. Rebuilding Specimens in SOLIDWORKS 2026 (Windows Only)

```powershell
# Run from the repository root (optionally set $env:SOLIDWORKS_PART_TEMPLATE to a custom .prtdot file)
.venv/Scripts/python.exe -u builders/solidworks/build_benchmark.py --batch all
.venv/Scripts/python.exe -u builders/solidworks/rebuild_stability.py
```

## 4. Key Evidence Files for Independent Review

- `reports/benchmark_results.json` — Full machine-readable verification output for all 30 standard parts and 32 paired adversarial/discrimination/equivalent cases (committed in repo).
- `reports/baselines_results.json` — Full machine-readable baseline comparison output across Naive Volume, Naive Volume+BBox, STEP Witness, and BRep Witness (committed in repo).
- `reports/benchmark_report.html` — Standalone offline HTML visual report with real B-Rep preview images and interactive 3D rotatable meshes (generated locally by Step 7 above; not committed to Git).
- `reports/rebuild_stability.json` — Native SOLIDWORKS parametric dimension modification and rebuild stability output (generated locally on Windows by running `builders/solidworks/rebuild_stability.py` in Section 3 above; not committed to Git or bundled in the source ZIP).
- `benchmarks/<category>/<part_id>/ground_truth.json` — Three-way provenance records (`analytical_theory`, `solidworks_measured`, `ocp_independent`).
