# Architecture — BRep Witness Benchmark

## 1. Design Philosophy

BRep Witness Benchmark is built around **three strict engineering invariants**:

1. **Independence of Ground Truth (No Circular Validation)**:
   - Expected volume, surface area, centroid, exact bounding box, and hole specifications in `specification.json` come strictly from **closed-form analytical mathematics** (`src/brep_witness_bench/math_truth.py`), never from SOLIDWORKS or Open CASCADE.
   - `ground_truth.json` records four explicitly separated provenance buckets: `analytical_theory`, `solidworks_measured`, `ocp_independent`, and `reference_only`, plus an explicit `not_verified_fields` list.
2. **Strict World-Coordinate Default**:
   - `brep-witness-bench compare` compares two STEP models in their native world coordinates without translation or rotation.
   - Automatic rigid alignment is strictly opt-in (`--allow-rigid-alignment`) so coordinate shifts, rotated datums, and mirrored geometry are never silently hidden.
3. **Zero-Cheat Pure Geometric Evaluation**:
   - Neither `validate_step_against_spec` nor `compare_step_files` reads filenames, part IDs, directory names, or labels to decide PASS/FAIL.
   - Every verdict derives strictly from B-Rep topology (`BRepCheck_Analyzer`), mass/surface integrals (`BRepGProp`), exact optimal bounding boxes (`BRepBndLib.AddOptimal_s`), solid-membership-classified features (`BRepClass3d_SolidClassifier`), bidirectional Boolean difference (`BRepAlgoAPI_Cut`), and surface point-cloud distances (`cKDTree`).

## 2. Clean Separation: Cross-Platform Core vs SOLIDWORKS Builders

```text
src/brep_witness_bench/        Cross-platform (Windows + Linux), offline, pure OCP/NumPy/SciPy
├── ocp_analyzer.py            B-Rep inspection, concavity-based hole/boss/fillet separation, Boolean diff, sampling, rigid alignment
├── validator.py               Spec validation + strict/aligned STEP-to-STEP comparison
├── math_truth.py              Independent analytical geometry formulas
├── runner.py                  Suite orchestrator + per-category TP/FP/TN/FN, Precision, Recall, F1
├── agent_eval.py              Bilingual AI CAD Agent task scorer + explicit STEP capability boundaries
├── renderer.py                Deterministic headless B-Rep preview PNG renderer
├── reporter.py                Standalone offline HTML report with embedded interactive 3D viewer
├── privacy.py                 Text/HTML/STEP, PNG chunk, archive (wheel/ZIP), and binary SLDPRT metadata sanitizer & auditor
└── cli.py                     `brep-witness-bench` CLI entrypoint

builders/solidworks/           Windows-only SOLIDWORKS 2026 COM builders (optional dependency)
├── sw_core.py                 Safe COM connection, MMGS templates, fully-defined sketches, STEP AP214/AP242
├── catalog.py                 30 standard parametric parts (Groups A-F) + 5 Group F decoys + 22 error + 5 equivalent models
├── build_benchmark.py         Batch/single-part build, reopen verification, and artifact emitter
└── rebuild_stability.py       Native SLDPRT parametric dimension modification & rebuild stability harness
```

## 3. Hole vs Boss vs Fillet Classification Pipeline

Naively treating every `GeomAbs_Cylinder` face as a hole fails on shafts, tubes, split cylindrical faces, and fillets. `ocp_analyzer.py` solves this in four stages:

1. **Exact Solid Membership Probing**: Evaluates a mid-surface point on each cylindrical face and probes radially inward and outward with `BRepClass3d_SolidClassifier` to distinguish `concave` (material outside, void inside) from `convex` (material inside, void outside).
2. **Coaxial Split-Face Merging**: Merges cylindrical faces sharing canonical axis, radius, concavity, and overlapping/adjacent axial intervals (handling kernels such as Parasolid/SOLIDWORKS that split 360° cylinders into two 180° faces).
3. **Angular Span Filtering**:
   - `concave` + `>= 355°` → **Hole** (`HoleFeature`)
   - `convex` + `>= 355°` → **Cylindrical Boss / Shaft** (`CylindricalBossFeature`)
   - `< 355°` → **Fillet / Partial Cylindrical Arc** (`FilletArcFeature`, tagged `concave_internal` or `convex_external`)
4. **Through vs Blind vs Stepped Classification**: Probes along the hole axis just beyond `axial_min` and `axial_max` with `BRepClass3d_SolidClassifier`:
   - `OUT` on both ends → `through`
   - `IN` on one end, `OUT` on the other → `blind`
   - Coaxial adjacent holes with distinct diameters → `stepped_segment`
