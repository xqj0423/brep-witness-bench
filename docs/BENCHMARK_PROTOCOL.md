# BRep Witness Benchmark — Protocol, Ground-Truth Provenance & Distribution Policy (`v0.1.0`)

This document freezes the evaluation protocol, public/holdout dataset split, three-source ground-truth arbitration rules, and binary/report distribution policy for **`brep-witness-bench v0.1.0`**.

---

## 1. Three-Source Ground-Truth Provenance & Conflict Arbitration Rules (`P0-05`)

Every standard benchmark part (`benchmarks/<category>/<part_id>/`) stores a `ground_truth.json` with four strictly separated provenance buckets and a `not_verified_fields` register:

| Source Bucket | Authoritative Generator | Independent Of | Role |
| :--- | :--- | :--- | :--- |
| `analytical_theory` | Closed-form geometry formulas in `src/brep_witness_bench/math_truth.py` | SOLIDWORKS / Parasolid & Open CASCADE / OCP | **Primary normative oracle** (`specification.json` expected values) |
| `solidworks_measured` | Reopened native `.sldprt` via SOLIDWORKS 2026 SP03.2 COM (`CreateMassProperty2`, `GetBodyBox`, `GetBodies2`, `GetErrorCode`) | Open CASCADE / OCP | Authoring-kernel witness (confirms native model built & rebuilt cleanly before STEP export) |
| `ocp_independent` | Exported STEP read independently by `cadquery-ocp 8.0.1.1.0` (`BRepGProp`, `BRepBndLib.AddOptimal_s`, `BRepClass3d_SolidClassifier`) | SOLIDWORKS / Parasolid | Cross-kernel STEP fidelity witness |
| `reference_only` / `NOT_VERIFIED` | Explicitly marked when no closed-form formula exists or a check cannot converge | — | Never allowed to silently produce `PASS` |

### Dependency & Anti-Circularity Contract
1. **Shared Parametric Inputs Only**: `math_truth.py` and `builders/solidworks/catalog.py` share only the declarative parameter dictionary (`design_parameters`). No CAD kernel API output is ever copied into `specification.json` expected values.
2. **Conflict Arbitration Hierarchy** (when any two sources disagree beyond tolerance):
   - **Rule A — `analytical_theory` vs `solidworks_measured` disagree (`|SW - Theory| > tol`)**: Assume a modeling script bug or formula error. Halt build, inspect the closed-form derivation and the native SOLIDWORKS feature tree; fix before accepting the specimen. Never override `analytical_theory` with SOLIDWORKS output.
   - **Rule B — `solidworks_measured == analytical_theory`, but `ocp_independent` disagrees (`|OCP - Theory| > tol`)**: Indicates a **STEP translation or kernel import defect** (e.g., unit scaling, trimmed-face loss, self-intersecting surface, open shell). Flag as `FAIL` and investigate STEP export/import settings rather than loosening tolerances.
   - **Rule C — `analytical_theory` unavailable (`NOT_VERIFIED`)**: Any metric lacking a closed-form derivation must be listed in `not_verified_fields`; automated validation must not emit `PASS` on unverified required criteria.

---

## 2. Public vs Holdout Dataset Split (`P0-07`)

To prevent overfitting or silent threshold tuning while keeping `v0.1.0` 100% reproducible offline:

| Split | Scope in `v0.1.0` | Contents | Purpose |
| :--- | :--- | :--- | :--- |
| **`public_dev_v0.1` (Released in `v0.1.0`)** | 62 real SOLIDWORKS/OCCT models + 5 bilingual AI Agent tasks | 30 standard parts (`A01`–`F05`), 5 Group F discrimination decoys (`F01`–`F05`), 22 controlled error models (`ADV01`–`ADV22`), 5 equivalent controls (`EQ01`–`EQ05`) | Open reproducible development, baseline comparison, CI regression, and community auditing |
| **`synthetic_unit_regressions` (Released in `tests/`)** | 5 programmatic OCCT B-Rep counterexamples | Closed internal `1×1×1 mm` cavity, `0.10 mm` thin-floor blind hole, disjoint coaxial blind holes, `0.10 mm` solid septum opposing blind holes, obfuscated unknown STEP unit | Guards edge-case geometry bugs independent of commercial CAD files |
| **`private_holdout_v0.2` (Frozen offline / Kept outside public repo)** | 30 unseen SOLIDWORKS 2026 standard parts (`H01`–`H30`, 30/30 three-source verified) + 20 unseen boundary/adversarial/cross-exporter pairs (`+0.04 / +0.06 mm` standard & `+0.003 / +0.008 mm` precision boundary stress pairs, FreeCAD 26.3.0 & build123d 0.15.0 OCCT AP214 exports, SOLIDWORKS AP203 revolve control) | Kept strictly outside the public Git tree & PyPI/Release archives; sanitized aggregate metrics published in [`reports/holdout_v0.2_summary.json`](../reports/holdout_v0.2_summary.json) | Prevents threshold overfitting and validates unseen cross-exporter generalization (exposed `HEQ01` `SymDiff` coupling FP under frozen `0.1.0` rules without retuning). Non-Parasolid/non-OCCT kernels (ACIS/CGM) remain planned for a future holdout split. |

Machine-readable manifest: [`benchmarks/dataset_manifest.json`](../benchmarks/dataset_manifest.json).

---

## 3. Frozen Scoring & Tolerance Rules (`v0.1.0`)

### 3.1 Classification Polarity (Strict)
- **Positive (`expected_is_error = True`)**: Controlled geometric/topological/unit/coordinate error model (`27` cases in `public_dev_v0.1`).
- **Negative (`expected_is_error = False`)**: Geometrically equivalent model produced by different feature history, construction method, or STEP protocol (`5` cases in `public_dev_v0.1`).
- **Metrics**: `TP`, `FP`, `TN`, `FN`, `NOT_VERIFIED`, `Precision = TP/(TP+FP)`, `Recall = TP/(TP+FN)`, `F1 = 2PR/(P+R)` reported **both overall and per error category**.
- **External Adapters with Partial Scope (e.g., STEP Witness)**: Must NEVER have out-of-scope refusals (`unsupported`) silently counted as `TP` or `TN`. Adapters report **both**:
  1. **In-Scope Metrics** (`TP / FP / TN / FN / Precision / Recall / F1` on supported cases only), AND
  2. **Coverage Ratio** (`in_scope / total`) and **Full-Suite Error Detection Rate** (`TP / total_positive_errors`).

### 3.2 Frozen Tolerance Tiers
| Tier | Applies To | Hole Center (`mm`) | Hole Dia / Depth (`mm`) | Surface Hausdorff (`mm`) | Volume (`mm³`) | SymDiff (`mm³`) |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- |
| **`standard` (Default)** | All parts except `B01`, and default CLI `compare` | `0.05` | `0.05` | `0.05` | `max(1.0, 1e-3 * V)` | `max(1.0, 1e-4 * V)` |
| **`precision`** | `B01_single_through_hole` (testing `ADV01` `+0.01 mm` micro shift) | `0.005` | `0.05` | `0.05` | `max(1.0, 1e-3 * V)` | `max(0.5, 1e-4 * V)` |

### 3.3 Strict Fail-Closed Exit Codes
- `brep-witness-bench validate`: returns `0` ONLY on `Verdict.PASS`; `FAIL` and `NOT_VERIFIED` both return `1`.
- `brep-witness-bench compare`: defaults strictly to **world coordinates** (no alignment); `--allow-rigid-alignment` is explicit opt-in and still preserves `strict_pass`. Any `FAIL` or `NOT_VERIFIED` (including unknown STEP unit, failed `BRepAlgoAPI_Cut`, or missing face triangulation) returns `1`.
- `brep-witness-bench run`: returns `0` ONLY when `executed > 0` AND `std.fail == std.not_verified == adv.fp == adv.fn == adv.not_verified == 0`.

---

## 4. Distribution Policy for `.sldprt` & `benchmark_report.html` (`P0-05`)

| Artifact | Size (`v0.1.0`) | Included in Git Repo? | Included in PyPI Wheel? | Recommended Distribution Channel & Technical Rationale |
| :--- | ---: | :---: | :---: | :--- |
| Python source + CLI + packaged adapters + licenses | ~0.2 MB (`~70 KB` `.whl`) | **Yes** | **Yes** (code, packaged `adapters/`, `LICENSE`, `LICENSE-DATA`) | Lightweight, pure-Python wheel (`~70 KB`), zero binary bloat, works completely outside source tree including `brep-witness-bench baselines --cadparts-bin`. |
| 62 neutral STEP files + `specification.json` + `ground_truth.json` + `case_meta.json` + `recipe.md` + `preview.png` + sanitized JSON reports + `dataset_manifest.json` | ~11.8 MB zip | **Yes** | No (repo / source-and-dataset ZIP) | Neutral ISO 10303 ASCII STEP files are compact (`6–54 KB` each), diff-friendly, free of personal metadata (`0` privacy hits), and let Linux/Windows CI run the full 62-model suite + integrity checks out-of-the-box without SOLIDWORKS. |
| 62 native SOLIDWORKS `.sldprt` files | ~5.8 MB | **No** (`.gitignore`) | **No** | **NOT distributed in `v0.1.0`**. Independent deep container inspection (`cadmpeg`) confirmed that SOLIDWORKS OLE/chunked-deflate streams (`docProps/core.xml`, `_MO_VERSION_19000/Biography`, `Contents/Definition`, `Header2`) embed Windows saver identity and local user path history even when `SummaryInfo` is cleared. Native `.sldprt` files are withheld from all `v0.1.0` public artifacts and will only be considered in a future release if rebuilt under a neutral account and audited via full container decoding. |
| `reports/benchmark_report.html` (with embedded 3D meshes, 62 PNGs, and Apache-2.0 / CC-BY-4.0 attribution footer) | **11.6 MB** | **No** (`.gitignore`) | **No** | **GitHub Release Asset (`benchmark_report_v0.1.0.html`) + On-Demand Local Generation**. Committing an 11.6 MB base64 HTML blob into Git degrades clone speed and pollutes diffs; anyone can regenerate it identically offline in `< 8 s` via `brep-witness-bench report --format html`, or open the prebuilt Release HTML directly in any browser. |
