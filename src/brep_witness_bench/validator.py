"""Pure geometric validation and STEP-to-STEP comparison engine.

Design invariants:
- NEVER inspects filenames, part IDs, or ground-truth labels to infer pass/fail.
- Default comparison mode is STRICT world-coordinate comparison so coordinate
  shifts, rotations, mirror errors, and unit mistakes are never masked.
- Rigid alignment is opt-in only and always reports strict_pass alongside aligned_pass.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from brep_witness_bench.models import (
    AlignmentInfo,
    CheckItem,
    CompareReport,
    ExpectedHoleSpec,
    GeometryInspection,
    HoleFeature,
    PartSpecification,
    ToleranceSpec,
    ValidationReport,
    Verdict,
)
from brep_witness_bench.ocp_analyzer import (
    compute_boolean_symmetric_diff,
    compute_exact_brep_surface_distances,
    estimate_rigid_alignment,
    inspect_step_file,
    load_step_shape,
)


def _axis_angle_deg(a: list[float], b: list[float]) -> float:
    va = np.asarray(a, dtype=float)
    vb = np.asarray(b, dtype=float)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na < 1e-12 or nb < 1e-12:
        return 180.0
    # Hole axes are undirected lines (parallel and antiparallel are equivalent)
    dot = min(1.0, abs(float(np.dot(va, vb)) / (na * nb)))
    return math.degrees(math.acos(dot))


def _point_to_line_distance_mm(pt: list[float], line_pt: list[float], line_dir: list[float]) -> float:
    p = np.asarray(pt, dtype=float)
    o = np.asarray(line_pt, dtype=float)
    d = np.asarray(line_dir, dtype=float)
    dn = float(np.linalg.norm(d))
    if dn < 1e-12:
        return float(np.linalg.norm(p - o))
    d = d / dn
    v = p - o
    perp = v - float(np.dot(v, d)) * d
    return float(np.linalg.norm(perp))


def _match_holes_to_expected(
    expected: list[ExpectedHoleSpec],
    actual: list[HoleFeature],
    tol: ToleranceSpec,
) -> tuple[bool, dict[str, Any]]:
    """Optimal minimum-cost bipartite matching between expected holes and detected OCP holes."""
    if len(expected) != len(actual):
        return False, {
            "count_match": False,
            "expected_count": len(expected),
            "actual_count": len(actual),
            "max_center_err_mm": None,
            "max_diameter_err_mm": None,
            "max_depth_err_mm": None,
            "max_axis_err_deg": None,
            "kind_mismatches": [],
            "pairs": [],
        }
    if not expected:
        return True, {
            "count_match": True,
            "expected_count": 0,
            "actual_count": 0,
            "max_center_err_mm": 0.0,
            "max_diameter_err_mm": 0.0,
            "max_depth_err_mm": 0.0,
            "max_axis_err_deg": 0.0,
            "kind_mismatches": [],
            "pairs": [],
        }

    n = len(expected)
    cost = np.zeros((n, n), dtype=float)
    for i, eh in enumerate(expected):
        for j, ah in enumerate(actual):
            # Radial center distance perpendicular to axis + axial midpoint penalty (if depth specified)
            c_dist = float(np.linalg.norm(np.asarray(eh.center_mm) - np.asarray(ah.center_mm)))
            r_dist = _point_to_line_distance_mm(ah.center_mm, eh.center_mm, eh.axis)
            d_err = abs(eh.diameter_mm - ah.diameter_mm)
            ax_err = _axis_angle_deg(eh.axis, ah.axis)
            cost[i, j] = c_dist + 2.0 * r_dist + 5.0 * d_err + 0.5 * ax_err

    row_ind, col_ind = linear_sum_assignment(cost)
    max_c_err = 0.0
    max_d_err = 0.0
    max_depth_err = 0.0
    max_ax_err = 0.0
    kind_mismatches: list[str] = []
    pairs: list[dict[str, Any]] = []

    for i, j in zip(row_ind, col_ind, strict=True):
        eh = expected[i]
        ah = actual[j]
        # For through holes where spec may give Z at top or midplane, compare perpendicular axis distance
        # AND 3D distance if both have full center coordinates; spec centers are exact midpoints of hole axis!
        c_err_3d = float(np.linalg.norm(np.asarray(eh.center_mm) - np.asarray(ah.center_mm)))
        c_err_axis = _point_to_line_distance_mm(ah.center_mm, eh.center_mm, eh.axis)
        c_err = c_err_3d if eh.depth_mm is not None else c_err_axis
        d_err = abs(eh.diameter_mm - ah.diameter_mm)
        ax_err = _axis_angle_deg(eh.axis, ah.axis)
        depth_err = abs(eh.depth_mm - ah.depth_mm) if eh.depth_mm is not None else 0.0

        max_c_err = max(max_c_err, c_err)
        max_d_err = max(max_d_err, d_err)
        max_depth_err = max(max_depth_err, depth_err)
        max_ax_err = max(max_ax_err, ax_err)

        if eh.hole_kind and ah.hole_kind != eh.hole_kind:
            # Allow stepped_segment to match expected stepped_segment or through
            if not (eh.hole_kind == "stepped_segment" and ah.hole_kind in ("stepped_segment", "through")):
                kind_mismatches.append(f"hole[{i}]: expected={eh.hole_kind}, actual={ah.hole_kind}")

        pairs.append(
            {
                "expected_center_mm": eh.center_mm,
                "actual_center_mm": ah.center_mm,
                "center_err_mm": round(c_err, 6),
                "expected_diameter_mm": eh.diameter_mm,
                "actual_diameter_mm": ah.diameter_mm,
                "diameter_err_mm": round(d_err, 6),
                "expected_depth_mm": eh.depth_mm,
                "actual_depth_mm": ah.depth_mm,
                "depth_err_mm": round(depth_err, 6),
                "axis_err_deg": round(ax_err, 4),
                "expected_kind": eh.hole_kind,
                "actual_kind": ah.hole_kind,
            }
        )

    ok = (
        max_c_err <= tol.hole_center_mm
        and max_d_err <= tol.hole_diameter_mm
        and max_depth_err <= tol.hole_depth_mm
        and max_ax_err <= tol.hole_axis_deg
        and not kind_mismatches
    )
    return ok, {
        "count_match": True,
        "expected_count": n,
        "actual_count": n,
        "max_center_err_mm": round(max_c_err, 6),
        "max_diameter_err_mm": round(max_d_err, 6),
        "max_depth_err_mm": round(max_depth_err, 6),
        "max_axis_err_deg": round(max_ax_err, 4),
        "kind_mismatches": kind_mismatches,
        "pairs": pairs,
    }


def _match_hole_lists(
    h_exp: list[HoleFeature], h_act: list[HoleFeature], tol: ToleranceSpec
) -> tuple[bool, float | None, float | None, list[str]]:
    """Compare two detected HoleFeature lists directly."""
    if len(h_exp) != len(h_act):
        return False, None, None, [f"hole_count_mismatch: expected={len(h_exp)}, actual={len(h_act)}"]
    if not h_exp:
        return True, 0.0, 0.0, []

    n = len(h_exp)
    cost = np.zeros((n, n), dtype=float)
    for i, a in enumerate(h_exp):
        for j, b in enumerate(h_act):
            c_dist = float(np.linalg.norm(np.asarray(a.center_mm) - np.asarray(b.center_mm)))
            d_err = abs(a.diameter_mm - b.diameter_mm)
            ax_err = _axis_angle_deg(a.axis, b.axis)
            cost[i, j] = c_dist + 5.0 * d_err + 0.5 * ax_err

    ri, ci = linear_sum_assignment(cost)
    max_c, max_d, max_depth, max_ax = 0.0, 0.0, 0.0, 0.0
    reasons: list[str] = []
    for i, j in zip(ri, ci, strict=True):
        a, b = h_exp[i], h_act[j]
        c_err = float(np.linalg.norm(np.asarray(a.center_mm) - np.asarray(b.center_mm)))
        d_err = abs(a.diameter_mm - b.diameter_mm)
        depth_err = abs(a.depth_mm - b.depth_mm)
        ax_err = _axis_angle_deg(a.axis, b.axis)
        max_c = max(max_c, c_err)
        max_d = max(max_d, d_err)
        max_depth = max(max_depth, depth_err)
        max_ax = max(max_ax, ax_err)
        if a.hole_kind != b.hole_kind:
            reasons.append(f"hole_kind_mismatch[{i}]: expected={a.hole_kind}, actual={b.hole_kind}")

    if max_c > tol.hole_center_mm:
        reasons.append(f"hole_center_err={max_c:.5f}mm > tol={tol.hole_center_mm}mm")
    if max_d > tol.hole_diameter_mm:
        reasons.append(f"hole_diameter_err={max_d:.5f}mm > tol={tol.hole_diameter_mm}mm")
    if max_depth > tol.hole_depth_mm:
        reasons.append(f"hole_depth_err={max_depth:.5f}mm > tol={tol.hole_depth_mm}mm")
    if max_ax > tol.hole_axis_deg:
        reasons.append(f"hole_axis_err={max_ax:.4f}deg > tol={tol.hole_axis_deg}deg")

    return (len(reasons) == 0), round(max_c, 6), round(max_d, 6), reasons


def validate_step_against_spec(
    step_path: Path | str,
    spec: PartSpecification | Path | str,
) -> ValidationReport:
    """Validate a STEP file purely from its geometry against a PartSpecification."""
    t0 = time.perf_counter()
    spec_path_str: str | None = None
    if isinstance(spec, (str, Path)):
        spec_path_str = str(spec)
        spec_obj = PartSpecification.model_validate(
            json.loads(Path(spec).read_text(encoding="utf-8"))
        )
    else:
        spec_obj = spec

    insp = inspect_step_file(step_path)
    tol = spec_obj.tolerances
    checks: list[CheckItem] = []

    # 1. Topology validity
    checks.append(
        CheckItem(
            name="topology_valid",
            status=Verdict.PASS if (insp.topology_valid and insp.is_closed) else Verdict.FAIL,
            expected="valid closed solid(s)",
            actual=f"valid={insp.topology_valid}, closed={insp.is_closed}",
        )
    )

    # 2. STEP unit check (if detectable)
    if insp.step_length_unit is not None:
        unit_ok = insp.step_length_unit.lower() == spec_obj.units.lower()
        checks.append(
            CheckItem(
                name="step_length_unit",
                status=Verdict.PASS if unit_ok else Verdict.FAIL,
                expected=spec_obj.units,
                actual=insp.step_length_unit,
            )
        )
    else:
        checks.append(
            CheckItem(
                name="step_length_unit",
                status=Verdict.NOT_VERIFIED,
                expected=spec_obj.units,
                actual=None,
                detail="STEP header length unit could not be unambiguously parsed.",
            )
        )

    # 3. Solid count
    checks.append(
        CheckItem(
            name="solid_count",
            status=Verdict.PASS if insp.solid_count == spec_obj.expected_solid_count else Verdict.FAIL,
            expected=spec_obj.expected_solid_count,
            actual=insp.solid_count,
            delta=insp.solid_count - spec_obj.expected_solid_count,
            unit="count",
        )
    )

    # 4. Volume
    if spec_obj.expected_volume_mm3 is not None:
        v_tol = max(tol.volume_abs_mm3, abs(spec_obj.expected_volume_mm3) * tol.volume_rel)
        dv = insp.volume_mm3 - spec_obj.expected_volume_mm3
        checks.append(
            CheckItem(
                name="volume_mm3",
                status=Verdict.PASS if abs(dv) <= v_tol else Verdict.FAIL,
                expected=round(spec_obj.expected_volume_mm3, 4),
                actual=round(insp.volume_mm3, 4),
                delta=round(dv, 5),
                tolerance=round(v_tol, 5),
                unit="mm^3",
            )
        )
    else:
        checks.append(
            CheckItem(
                name="volume_mm3",
                status=Verdict.NOT_VERIFIED,
                actual=round(insp.volume_mm3, 4),
                unit="mm^3",
                detail="No expected_volume_mm3 supplied in specification.",
            )
        )

    # 5. Surface area
    if spec_obj.expected_surface_area_mm2 is not None:
        a_tol = max(tol.surface_area_abs_mm2, abs(spec_obj.expected_surface_area_mm2) * tol.surface_area_rel)
        da = insp.surface_area_mm2 - spec_obj.expected_surface_area_mm2
        checks.append(
            CheckItem(
                name="surface_area_mm2",
                status=Verdict.PASS if abs(da) <= a_tol else Verdict.FAIL,
                expected=round(spec_obj.expected_surface_area_mm2, 4),
                actual=round(insp.surface_area_mm2, 4),
                delta=round(da, 5),
                tolerance=round(a_tol, 5),
                unit="mm^2",
            )
        )

    # 6. Centroid
    if spec_obj.expected_centroid_mm is not None:
        cdist = float(
            np.linalg.norm(np.asarray(insp.centroid_mm) - np.asarray(spec_obj.expected_centroid_mm))
        )
        checks.append(
            CheckItem(
                name="centroid_mm",
                status=Verdict.PASS if cdist <= tol.centroid_mm else Verdict.FAIL,
                expected=spec_obj.expected_centroid_mm,
                actual=insp.centroid_mm,
                delta=round(cdist, 6),
                tolerance=tol.centroid_mm,
                unit="mm",
            )
        )

    # 7. Exact Bounding Box
    if spec_obj.expected_bbox_mm is not None:
        eb = spec_obj.expected_bbox_mm
        ab = insp.bbox_mm
        diffs = [abs(ab.min_mm[i] - eb.min_mm[i]) for i in range(3)] + [
            abs(ab.max_mm[i] - eb.max_mm[i]) for i in range(3)
        ]
        max_bdiff = max(diffs)
        checks.append(
            CheckItem(
                name="bbox_mm",
                status=Verdict.PASS if max_bdiff <= tol.bbox_mm else Verdict.FAIL,
                expected={"min_mm": eb.min_mm, "max_mm": eb.max_mm},
                actual={"min_mm": ab.min_mm, "max_mm": ab.max_mm},
                delta=round(max_bdiff, 6),
                tolerance=tol.bbox_mm,
                unit="mm",
            )
        )

    # 8. Holes
    if spec_obj.expected_holes is not None:
        h_ok, h_info = _match_holes_to_expected(spec_obj.expected_holes, insp.holes, tol)
        checks.append(
            CheckItem(
                name="holes",
                status=Verdict.PASS if h_ok else Verdict.FAIL,
                expected=len(spec_obj.expected_holes),
                actual=len(insp.holes),
                delta=h_info.get("max_center_err_mm"),
                tolerance=tol.hole_center_mm,
                unit="mm",
                detail=json.dumps(
                    {
                        k: v
                        for k, v in h_info.items()
                        if k != "pairs"
                    }
                ),
            )
        )

    # 9. Fillet radii (if specified)
    if spec_obj.expected_fillet_radii_mm is not None:
        found_radii = sorted({round(f.radius_mm, 4) for f in insp.fillet_arcs})
        missing = [
            er
            for er in spec_obj.expected_fillet_radii_mm
            if not any(abs(fr - er) <= tol.fillet_radius_mm for fr in found_radii)
        ]
        checks.append(
            CheckItem(
                name="fillet_radii_mm",
                status=Verdict.PASS if not missing else Verdict.FAIL,
                expected=spec_obj.expected_fillet_radii_mm,
                actual=found_radii,
                delta=None if not missing else f"missing={missing}",
                tolerance=tol.fillet_radius_mm,
                unit="mm",
            )
        )

    # 10. Chamfer candidates (count + directional leg-length & plane-normal slope verification!)
    if spec_obj.expected_chamfer_sizes_mm is not None:
        exp_chamfers = spec_obj.expected_chamfer_sizes_mm
        cands = insp.chamfer_candidates
        chamfer_tol = max(tol.bbox_mm, 0.05)
        unmatched: list[str] = []
        used_idx: set[int] = set()
        for ci, ec in enumerate(exp_chamfers):
            axis_keys = [("d_x_mm", 0), ("d_y_mm", 1), ("d_z_mm", 2)]
            req_legs = [(idx, float(ec[k])) for k, idx in axis_keys if k in ec]
            found_match = False
            for j, cand in enumerate(cands):
                if j in used_idx:
                    continue
                if not req_legs:
                    used_idx.add(j)
                    found_match = True
                    break
                # Verify projected face extent along each constrained axis AND normal slope ratio
                legs_ok = all(
                    abs(cand.bbox_size_mm[ax] - leg_val) <= chamfer_tol
                    for ax, leg_val in req_legs
                )
                norm_ok = True
                if len(req_legs) == 2:
                    (ax1, d1), (ax2, d2) = req_legs
                    # Plane cutting d1 along ax1 and d2 along ax2 has |n[ax1]| : |n[ax2]| == d2 : d1
                    n1, n2 = abs(cand.normal[ax1]), abs(cand.normal[ax2])
                    exp_ang = math.degrees(math.atan2(d1, d2))
                    act_ang = math.degrees(math.atan2(n2, n1))
                    norm_ok = abs(act_ang - exp_ang) <= 1.0
                if legs_ok and norm_ok:
                    used_idx.add(j)
                    found_match = True
                    break
            if not found_match:
                unmatched.append(f"chamfer[{ci}]={ec}")

        checks.append(
            CheckItem(
                name="chamfer_faces",
                status=Verdict.PASS if not unmatched else Verdict.FAIL,
                expected=exp_chamfers,
                actual=[
                    {"normal": c.normal, "bbox_size_mm": c.bbox_size_mm, "angle_deg": c.angle_to_principal_deg}
                    for c in cands
                ],
                unit="mm",
                detail=(
                    f"Matched {len(exp_chamfers)}/{len(exp_chamfers)} chamfer direction/leg spec(s)."
                    if not unmatched
                    else f"Unmatched chamfer spec(s): {', '.join(unmatched)}"
                ),
            )
        )

    failed = [c.name for c in checks if c.status == Verdict.FAIL]
    not_ver = [c.name for c in checks if c.status == Verdict.NOT_VERIFIED]
    # Strict gating: unverified critical checks (such as unknown STEP unit) NEVER silently PASS!
    verdict = Verdict.FAIL if failed else (Verdict.NOT_VERIFIED if not_ver else Verdict.PASS)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return ValidationReport(
        model_path=str(step_path),
        spec_path=spec_path_str,
        verdict=verdict,
        checks=checks,
        inspection=insp,
        failed_checks=failed,
        not_verified_checks=not_ver,
        elapsed_ms=elapsed_ms,
    )


def _evaluate_pair_metrics(
    shape_exp: Any,
    shape_act: Any,
    insp_exp: GeometryInspection,
    insp_act: GeometryInspection,
    tol: ToleranceSpec,
    n_sample_points: int = 4000,
) -> dict[str, Any]:
    """Compute geometric difference metrics between two shapes in their current coordinate frames."""
    vol_diff = abs(insp_act.volume_mm3 - insp_exp.volume_mm3)
    area_diff = abs(insp_act.surface_area_mm2 - insp_exp.surface_area_mm2)
    centroid_dist = float(
        np.linalg.norm(np.asarray(insp_act.centroid_mm) - np.asarray(insp_exp.centroid_mm))
    )
    bbox_diffs = [abs(insp_act.bbox_mm.min_mm[i] - insp_exp.bbox_mm.min_mm[i]) for i in range(3)] + [
        abs(insp_act.bbox_mm.max_mm[i] - insp_exp.bbox_mm.max_mm[i]) for i in range(3)
    ]
    bbox_max_diff = max(bbox_diffs)

    solid_match = insp_exp.solid_count == insp_act.solid_count
    shell_match = insp_exp.shell_count == insp_act.shell_count
    holes_ok, max_hc, max_hd, hole_reasons = _match_hole_lists(insp_exp.holes, insp_act.holes, tol)

    # Bidirectional boolean symmetric difference
    bdiff = compute_boolean_symmetric_diff(shape_exp, shape_act)

    # Exact point-to-B-Rep surface distances (0.0000 mm on identical shapes regardless of face splits!)
    hausdorff, mean_d, p95_d = compute_exact_brep_surface_distances(
        shape_exp, shape_act, max_points=min(300, max(120, n_sample_points // 12))
    )

    checks: list[CheckItem] = []
    reasons: list[str] = []
    has_unverified = False

    # Topology
    topo_ok = insp_act.topology_valid and insp_act.is_closed
    checks.append(
        CheckItem(
            name="actual_topology_valid",
            status=Verdict.PASS if topo_ok else Verdict.FAIL,
            expected=True,
            actual=topo_ok,
        )
    )
    if not topo_ok:
        reasons.append("actual_topology_invalid")

    # Unit consistency (unknown unit on EITHER side is NOT_VERIFIED and blocks PASS!)
    if insp_exp.step_length_unit and insp_act.step_length_unit:
        u_ok = insp_exp.step_length_unit == insp_act.step_length_unit
        checks.append(
            CheckItem(
                name="step_unit_match",
                status=Verdict.PASS if u_ok else Verdict.FAIL,
                expected=insp_exp.step_length_unit,
                actual=insp_act.step_length_unit,
            )
        )
        if not u_ok:
            reasons.append(f"unit_mismatch:{insp_exp.step_length_unit}!={insp_act.step_length_unit}")
    else:
        has_unverified = True
        checks.append(
            CheckItem(
                name="step_unit_match",
                status=Verdict.NOT_VERIFIED,
                expected=insp_exp.step_length_unit,
                actual=insp_act.step_length_unit,
                detail="One or both STEP files lack a parseable length unit.",
            )
        )
        reasons.append(
            f"step_unit_not_verified:exp={insp_exp.step_length_unit},act={insp_act.step_length_unit}"
        )

    # Solid count
    checks.append(
        CheckItem(
            name="solid_count_match",
            status=Verdict.PASS if solid_match else Verdict.FAIL,
            expected=insp_exp.solid_count,
            actual=insp_act.solid_count,
            unit="count",
        )
    )
    if not solid_match:
        reasons.append(f"solid_count:{insp_act.solid_count}!={insp_exp.solid_count}")

    # Shell count (catches closed internal cavities that add inner shells without changing solid_count!)
    checks.append(
        CheckItem(
            name="shell_count_match",
            status=Verdict.PASS if shell_match else Verdict.FAIL,
            expected=insp_exp.shell_count,
            actual=insp_act.shell_count,
            unit="count",
        )
    )
    if not shell_match:
        reasons.append(f"shell_count:{insp_act.shell_count}!={insp_exp.shell_count}")

    # Volume
    v_tol = max(tol.volume_abs_mm3, abs(insp_exp.volume_mm3) * tol.volume_rel)
    v_ok = vol_diff <= v_tol
    checks.append(
        CheckItem(
            name="volume_diff_mm3",
            status=Verdict.PASS if v_ok else Verdict.FAIL,
            expected=round(insp_exp.volume_mm3, 4),
            actual=round(insp_act.volume_mm3, 4),
            delta=round(vol_diff, 5),
            tolerance=round(v_tol, 5),
            unit="mm^3",
        )
    )
    if not v_ok:
        reasons.append(f"volume_diff={vol_diff:.4f}mm3 > tol={v_tol:.4f}mm3")

    # Surface area
    a_tol = max(tol.surface_area_abs_mm2, abs(insp_exp.surface_area_mm2) * tol.surface_area_rel)
    a_ok = area_diff <= a_tol
    checks.append(
        CheckItem(
            name="surface_area_diff_mm2",
            status=Verdict.PASS if a_ok else Verdict.FAIL,
            expected=round(insp_exp.surface_area_mm2, 4),
            actual=round(insp_act.surface_area_mm2, 4),
            delta=round(area_diff, 5),
            tolerance=round(a_tol, 5),
            unit="mm^2",
        )
    )
    if not a_ok:
        reasons.append(f"surface_area_diff={area_diff:.4f}mm2 > tol={a_tol:.4f}mm2")

    # Centroid
    c_ok = centroid_dist <= tol.centroid_mm
    checks.append(
        CheckItem(
            name="centroid_distance_mm",
            status=Verdict.PASS if c_ok else Verdict.FAIL,
            expected=insp_exp.centroid_mm,
            actual=insp_act.centroid_mm,
            delta=round(centroid_dist, 6),
            tolerance=tol.centroid_mm,
            unit="mm",
        )
    )
    if not c_ok:
        reasons.append(f"centroid_dist={centroid_dist:.5f}mm > tol={tol.centroid_mm}mm")

    # Bounding box
    b_ok = bbox_max_diff <= tol.bbox_mm
    checks.append(
        CheckItem(
            name="bbox_max_diff_mm",
            status=Verdict.PASS if b_ok else Verdict.FAIL,
            expected={"min": insp_exp.bbox_mm.min_mm, "max": insp_exp.bbox_mm.max_mm},
            actual={"min": insp_act.bbox_mm.min_mm, "max": insp_act.bbox_mm.max_mm},
            delta=round(bbox_max_diff, 6),
            tolerance=tol.bbox_mm,
            unit="mm",
        )
    )
    if not b_ok:
        reasons.append(f"bbox_diff={bbox_max_diff:.5f}mm > tol={tol.bbox_mm}mm")

    # Holes
    checks.append(
        CheckItem(
            name="hole_features_match",
            status=Verdict.PASS if holes_ok else Verdict.FAIL,
            expected=len(insp_exp.holes),
            actual=len(insp_act.holes),
            delta=max_hc,
            tolerance=tol.hole_center_mm,
            unit="mm",
            detail="; ".join(hole_reasons) if hole_reasons else "all matched",
        )
    )
    reasons.extend(hole_reasons)

    # Boolean Symmetric Difference (THE gold standard for equal-volume / shifted-feature detection!)
    sym_tol = max(tol.symmetric_diff_mm3, abs(insp_exp.volume_mm3) * 1e-4)
    if bdiff["status"] == "OK" and bdiff["sym_diff"] is not None:
        sym_ok = bdiff["sym_diff"] <= sym_tol
        checks.append(
            CheckItem(
                name="boolean_symmetric_diff_mm3",
                status=Verdict.PASS if sym_ok else Verdict.FAIL,
                expected=0.0,
                actual=bdiff["sym_diff"],
                delta=bdiff["sym_diff"],
                tolerance=round(sym_tol, 5),
                unit="mm^3",
                detail=f"A\\B={bdiff['a_minus_b']} mm3, B\\A={bdiff['b_minus_a']} mm3, IoU={bdiff['iou']}",
            )
        )
        if not sym_ok:
            reasons.append(f"sym_diff={bdiff['sym_diff']:.4f}mm3 > tol={sym_tol:.4f}mm3")
    else:
        has_unverified = True
        checks.append(
            CheckItem(
                name="boolean_symmetric_diff_mm3",
                status=Verdict.NOT_VERIFIED,
                detail=f"Boolean diff unavailable: {bdiff['status']}",
            )
        )
        reasons.append(f"boolean_not_verified:{bdiff['status']}")

    # Exact B-Rep boundary-face surface distance check (Hausdorff max deviation)
    surf_tol = tol.surface_distance_mm
    if math.isfinite(hausdorff):
        surf_ok = hausdorff <= surf_tol
        checks.append(
            CheckItem(
                name="exact_brep_surface_distance_mm",
                status=Verdict.PASS if surf_ok else Verdict.FAIL,
                expected=0.0,
                actual=hausdorff,
                delta=hausdorff,
                tolerance=round(surf_tol, 5),
                unit="mm",
                detail=f"hausdorff={hausdorff} mm, mean={mean_d} mm, p95={p95_d} mm",
            )
        )
        if not surf_ok:
            reasons.append(f"surface_hausdorff={hausdorff:.5f}mm > tol={surf_tol:.5f}mm")
    else:
        has_unverified = True
        checks.append(
            CheckItem(
                name="exact_brep_surface_distance_mm",
                status=Verdict.NOT_VERIFIED,
                detail="BRepExtrema surface distance evaluation did not converge.",
            )
        )
        reasons.append("surface_distance_not_verified")

    has_fail = any(c.status == Verdict.FAIL for c in checks)
    verdict = Verdict.FAIL if has_fail else (Verdict.NOT_VERIFIED if has_unverified else Verdict.PASS)
    passed = verdict == Verdict.PASS
    return {
        "passed": passed,
        "verdict": verdict,
        "vol_diff": round(vol_diff, 6),
        "area_diff": round(area_diff, 6),
        "centroid_dist": round(centroid_dist, 6),
        "bbox_max_diff": round(bbox_max_diff, 6),
        "solid_match": solid_match,
        "shell_match": shell_match,
        "hole_count_match": len(insp_exp.holes) == len(insp_act.holes),
        "max_hc": max_hc,
        "max_hd": max_hd,
        "bdiff": bdiff,
        "hausdorff": hausdorff,
        "mean_d": mean_d,
        "p95_d": p95_d,
        "checks": checks,
        "reasons": reasons,
    }


def compare_step_files(
    expected_path: Path | str,
    actual_path: Path | str,
    tolerances: ToleranceSpec | None = None,
    allow_rigid_alignment: bool = False,
    n_sample_points: int = 4000,
) -> CompareReport:
    """Compare two STEP models. Defaults strictly to world coordinates without alignment."""
    t0 = time.perf_counter()
    tol = tolerances or ToleranceSpec()
    p_exp = Path(expected_path)
    p_act = Path(actual_path)

    insp_exp = inspect_step_file(p_exp)
    insp_act = inspect_step_file(p_act)
    shape_exp = load_step_shape(p_exp)
    shape_act = load_step_shape(p_act)

    strict_res = _evaluate_pair_metrics(
        shape_exp, shape_act, insp_exp, insp_act, tol, n_sample_points=n_sample_points
    )
    strict_pass = bool(strict_res["passed"])

    aligned_pass: bool | None = None
    alignment = AlignmentInfo(applied=False)
    active_res = strict_res
    mode = "strict"

    if allow_rigid_alignment and not strict_pass:
        mode = "rigid_aligned"
        aligned_shape, R_mat, t_vec, rot_deg = estimate_rigid_alignment(shape_exp, shape_act)
        # Re-inspect aligned shape in-memory by transforming metrics cleanly via temporary STEP or direct props
        from brep_witness_bench.ocp_analyzer import (
            _analyze_cylinders_and_features,
            _get_solids,
            compute_centroid_mm,
            compute_exact_bbox_mm,
            compute_surface_area_mm2,
            compute_volume_mm3,
        )

        solids_al = _get_solids(aligned_shape)
        _, holes_al, bosses_al, fillets_al, cones_al, spheres_al, chamfers_al = _analyze_cylinders_and_features(
            aligned_shape, solids_al
        )
        insp_aligned = insp_act.model_copy(
            update={
                "volume_mm3": round(compute_volume_mm3(aligned_shape), 6),
                "surface_area_mm2": round(compute_surface_area_mm2(aligned_shape), 6),
                "centroid_mm": compute_centroid_mm(aligned_shape),
                "bbox_mm": compute_exact_bbox_mm(aligned_shape),
                "holes": holes_al,
                "bosses": bosses_al,
                "fillet_arcs": fillets_al,
                "cones": cones_al,
                "spheres": spheres_al,
                "chamfer_candidates": chamfers_al,
            }
        )
        aligned_res = _evaluate_pair_metrics(
            shape_exp, aligned_shape, insp_exp, insp_aligned, tol, n_sample_points=n_sample_points
        )
        aligned_pass = bool(aligned_res["passed"])
        alignment = AlignmentInfo(
            applied=True,
            translation_mm=[round(float(v), 5) for v in t_vec],
            rotation_deg=rot_deg,
            rotation_matrix=[[round(float(x), 6) for x in row] for row in R_mat],
        )
        active_res = aligned_res
    elif allow_rigid_alignment and strict_pass:
        mode = "rigid_aligned"
        aligned_pass = True

    final_verdict = active_res["verdict"]
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return CompareReport(
        expected_path=str(p_exp),
        actual_path=str(p_act),
        mode=mode,
        verdict=final_verdict,
        strict_pass=strict_pass,
        aligned_pass=aligned_pass,
        volume_diff_mm3=active_res["vol_diff"],
        surface_area_diff_mm2=active_res["area_diff"],
        centroid_distance_mm=active_res["centroid_dist"],
        bbox_max_diff_mm=active_res["bbox_max_diff"],
        solid_count_match=active_res["solid_match"],
        shell_count_match=active_res["shell_match"],
        hole_count_match=active_res["hole_count_match"],
        max_hole_center_err_mm=active_res["max_hc"],
        max_hole_diameter_err_mm=active_res["max_hd"],
        vol_expected_minus_actual_mm3=active_res["bdiff"]["a_minus_b"],
        vol_actual_minus_expected_mm3=active_res["bdiff"]["b_minus_a"],
        symmetric_diff_volume_mm3=active_res["bdiff"]["sym_diff"],
        boolean_iou=active_res["bdiff"]["iou"],
        boolean_status=active_res["bdiff"]["status"],
        hausdorff_distance_mm=active_res["hausdorff"],
        mean_surface_distance_mm=active_res["mean_d"],
        p95_surface_distance_mm=active_res["p95_d"],
        alignment=alignment,
        checks=active_res["checks"],
        reasons=active_res["reasons"],
        expected_inspection=insp_exp,
        actual_inspection=insp_act,
        elapsed_ms=elapsed_ms,
    )
