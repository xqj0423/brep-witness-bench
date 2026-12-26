# Known Limitations & Scope Boundaries

This document explicitly records what `BRep Witness Benchmark` reliably verifies and where known geometric or format boundaries exist.

## 1. What STEP Geometry Verification CAN Prove

- Manifoldness and B-Rep validity (`BRepCheck_Analyzer`) and closed solid count (catches unmerged multi-body exports).
- Global mass/surface integrals (volume, surface area, centroid) and exact B-Rep bounding boxes.
- Analytic feature extraction: full-circle holes (diameter, depth, center, axis, through vs blind vs coaxial stepped), cylindrical bosses, partial fillet arcs (internal vs external), conical countersinks/frustums, spheres, and oblique planar chamfers.
- Strict world-coordinate 3D geometric equality via bidirectional Boolean difference (`A \ B`, `B \ A`, symmetric difference volume, Boolean IoU) and dense surface point sampling distances (Hausdorff / Chamfer / p95).
- Micro-scale positional deviations down to `0.01 mm` when tolerances are set appropriately (`0.005 mm` precision tolerance vs ~`1e-4 mm` STEP AP214 numerical floor).

## 2. What STEP Geometry Verification CANNOT Prove

Because STEP AP214/AP242 is a boundary-representation exchange format rather than a native parametric CAD history format, STEP inspection alone **cannot** verify:

- Native feature tree structure, feature ordering, or whether a feature was built via `Extrude`, `Revolve`, `LinearPattern`, or `Mirror`.
- Sketch constraint health (`FullyDefined` vs `UnderDefined` vs `OverDefined`) or parametric driving equations.
- Parametric rebuild stability when driving dimensions are edited (verified separately for native `.sldprt` models by `builders/solidworks/rebuild_stability.py`).
- Non-geometric metadata such as material specifications, tolerances/GD&T callouts (unless AP242 PMI entities are explicitly authored and parsed), or assembly mates.

## 3. Known Geometric Analyzer Limitations

- **Freeform / B-Spline Surfaces**: `ocp_analyzer.py` explicitly counts `GeomAbs_BSplineSurface` faces and logs a limitation notice when present; analytic hole/fillet extraction covers analytic surfaces (`Plane`, `Cylinder`, `Cone`, `Sphere`, `Torus`).
- **Variable-Radius & Corner-Blend Fillets**: Complex multi-edge fillet corners create toroidal or B-spline blend patches that are verified accurately via Boolean symmetric difference and mass properties, rather than single-radius cylinder fitting.
- **Oblique Chamfer Classification**: Chamfer detection identifies oblique planar faces (`10°..80°` relative to principal axes). Parts containing non-chamfer sloped walls (such as gusset ribs) will also report those sloped faces under `chamfer_candidates`; directional chamfer accuracy is verified rigorously via centroid shift and Boolean symmetric difference.
- **Exact Boundary-Face Distance Sampling**: `compare_step_files` measures exact point-to-boundary-face distance (`BRepExtrema_DistShapeShape` against a `TopoDS_Compound` of boundary `TopoDS_Face` entities, NOT solid interiors) with at least 3 exact on-surface vertices/centroids guaranteed on every face of both shapes, plus explicit `shell_count` equality checking. This reliably catches closed internal cavities as small as `1×1×1 mm` inside an `80×50×20 mm` block. However, because evaluation uses discrete on-surface points rather than continuous analytic surface-surface extremization, it remains a high-resolution sampling lower bound on true continuous Hausdorff distance and is paired with exact bidirectional Boolean symmetric difference (`BRepAlgoAPI_Cut`).
- **Tolerance Tiers (`standard` vs `precision`)**: Default `ToleranceSpec` uses `0.05 mm` for hole centers and surface distance (general machining tier). `B01_single_through_hole/specification.json` explicitly configures a tighter precision tier (`hole_center_mm = 0.005 mm`, `symmetric_diff_mm3 = 0.5 mm^3`) so that micro-shift test `ADV01` (`+0.01 mm`) is strictly evaluated; running `brep-witness-bench compare` with default `0.05 mm` tolerance treats a `0.01 mm` shift as within tolerance unless `--tol-center 0.005` is supplied.
- **D-Group Native Feature Tree vs STEP Geometry**: In `builders/solidworks/catalog.py`, `D01/D02/D03/D05` currently build the patterned hole sets via multi-circle sketches cut in one feature rather than native SOLIDWORKS `LinearPattern`/`CircularPattern` features. The resulting STEP B-Rep geometry and analytical truth are exact, while native SOLIDWORKS pattern feature-tree testing should be added as a separate native-CAD suite.
- **Privacy Audit Scope**: `brep-witness-bench privacy` (`audit_directory_privacy`) scans text/source/config files (`.step`, `.stp`, `.json`, `.md`, `.txt`, `.html`, `.toml`, `.py`, `.yml`, `.yaml`), binary CAD containers (`.sldprt`, `.sldasm`, raw + zlib-compressed streams), and preview `.png` images via `audit_png_privacy` (inspecting PIL `info`/EXIF metadata and raw PNG `tEXt`/`iTXt`/`zTXt` chunks). `audit_archive_privacy` additionally scans text and PNG members inside wheel/ZIP archives and flags any unscanned binary members. Remaining limitations: detection is regex/heuristic-based (local user paths, current `USERNAME`/`COMPUTERNAME`, emails, and common token prefixes), does not OCR pixel content inside images, and does not deeply decode non-PNG binary formats other than `.sldprt`/`.sldasm`.
- **Rigid Alignment on Symmetric Solids**: Optional `--allow-rigid-alignment` uses exact analytical volume principal inertia axes (`GProp_PrincipalProps`) + 24 proper axis/sign permutations (falling back to ICP only when residual > `0.05 mm`). For bodies with near-degenerate principal moments of inertia or continuous rotational symmetry (spheres, featureless cylinders), orientation around symmetry axes may be non-unique.
- **SOLIDWORKS Native Privacy**: Factory SOLIDWORKS `.prtdot` templates may contain Dassault Systèmes build-machine paths inside binary streams; our privacy auditor separates local user paths/hostnames/emails (strictly blocked) from upstream factory template strings.
