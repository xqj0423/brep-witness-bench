"""AI CAD Agent evaluation harness for natural-language-to-STEP benchmarks."""

from __future__ import annotations

import json
import time
from pathlib import Path

from brep_witness_bench.models import AgentEvalReport, AgentTaskSpec, Verdict
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec

DEFAULT_STEP_VERIFIABLE = [
    "B-Rep topology validity & closed solid manifoldness",
    "Solid body count (merged vs unmerged bodies)",
    "Global dimensions: volume (mm^3), surface area (mm^2), centroid (mm), exact bounding box (mm)",
    "Cylindrical hole count, center position (mm), diameter (mm), depth (mm), axis direction, through vs blind classification",
    "Analytic fillet radii and oblique planar chamfer faces",
    "Strict world-coordinate 3D geometric consistency via bidirectional Boolean symmetric difference and surface distance",
]

DEFAULT_STEP_UNVERIFIABLE = [
    "Native CAD feature tree ordering and feature names (e.g., Extrude vs Revolve vs Mirror history)",
    "Sketch constraint state (Fully Defined vs Under Defined) and parametric driving dimensions/equations",
    "Parametric rebuild stability when design parameters are edited in native CAD",
    "Design intent metadata, material assignment, GD&T annotations (unless AP242 PMI present), and assembly mates",
]


def evaluate_agent_submission(
    candidate_step: Path | str,
    task_path: Path | str,
    benchmarks_root: Path | str | None = None,
) -> AgentEvalReport:
    """Score an AI CAD Agent's generated STEP file against a bilingual AgentTaskSpec."""
    t0 = time.perf_counter()
    p_task = Path(task_path).resolve()
    task = AgentTaskSpec.model_validate(json.loads(p_task.read_text(encoding="utf-8")))

    val = validate_step_against_spec(candidate_step, task.specification)

    # Locate reference STEP if available
    ref_path: Path | None = None
    if task.reference_step_relpath:
        base = Path(benchmarks_root).resolve() if benchmarks_root else p_task.parent.parent
        cand_ref = (base / task.reference_step_relpath).resolve()
        if cand_ref.is_file():
            ref_path = cand_ref

    cmp_rep = None
    if ref_path is not None:
        cmp_rep = compare_step_files(
            ref_path, candidate_step, tolerances=task.tolerances, allow_rigid_alignment=False
        )

    check_map = {c.name: c for c in val.checks}

    # 1. Geometry validity (0..1)
    topo_ok = check_map.get("topology_valid") and check_map["topology_valid"].status == Verdict.PASS
    solid_ok = check_map.get("solid_count") and check_map["solid_count"].status == Verdict.PASS
    unit_chk = check_map.get("step_length_unit")
    unit_ok = (unit_chk is None) or (unit_chk.status != Verdict.FAIL)
    s_validity = (0.5 if topo_ok else 0.0) + (0.35 if solid_ok else 0.0) + (0.15 if unit_ok else 0.0)

    # 2. Dimensional accuracy (volume, surface area, bbox, centroid)
    dim_keys = [k for k in ("volume_mm3", "surface_area_mm2", "bbox_mm", "centroid_mm") if k in check_map]
    if dim_keys:
        s_dim = sum(1.0 for k in dim_keys if check_map[k].status == Verdict.PASS) / len(dim_keys)
    else:
        s_dim = 1.0

    # 3. Feature completeness (holes, fillets, chamfers)
    feat_keys = [k for k in ("holes", "fillet_radii_mm", "chamfer_faces") if k in check_map]
    if feat_keys:
        s_feat = sum(1.0 for k in feat_keys if check_map[k].status == Verdict.PASS) / len(feat_keys)
    else:
        s_feat = 1.0

    # 4. Geometric consistency (Boolean IoU + symmetric diff against reference STEP)
    if cmp_rep is not None and cmp_rep.boolean_iou is not None:
        s_geom = 1.0 if cmp_rep.strict_pass else max(0.0, min(0.95, float(cmp_rep.boolean_iou)))
    elif cmp_rep is not None:
        s_geom = 1.0 if cmp_rep.strict_pass else 0.0
    else:
        s_geom = s_dim

    # 5. Parameter satisfaction (overall pass fraction across all verifiable checks)
    verifiable = [c for c in val.checks if c.status != Verdict.NOT_VERIFIED]
    s_param = (
        sum(1.0 for c in verifiable if c.status == Verdict.PASS) / len(verifiable)
        if verifiable
        else 0.0
    )

    subscores = {
        "geometry_validity": round(s_validity * 100.0, 2),
        "dimensional_accuracy": round(s_dim * 100.0, 2),
        "feature_completeness": round(s_feat * 100.0, 2),
        "geometric_consistency": round(s_geom * 100.0, 2),
        "parameter_satisfaction": round(s_param * 100.0, 2),
    }

    w = task.scoring_weights
    w_sum = sum(w.values()) or 1.0
    total = sum(subscores[k] * (w.get(k, 0.0) / w_sum) for k in subscores)

    passed = (val.verdict == Verdict.PASS) and (cmp_rep is None or cmp_rep.strict_pass)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return AgentEvalReport(
        task_id=task.task_id,
        candidate_step=str(candidate_step),
        reference_step=str(ref_path) if ref_path else None,
        verdict=Verdict.PASS if passed else Verdict.FAIL,
        total_score=round(total, 2),
        subscores=subscores,
        validation=val,
        comparison=cmp_rep,
        step_verifiable_scope=task.step_verifiable_scope or DEFAULT_STEP_VERIFIABLE,
        step_unverifiable_scope=task.step_unverifiable_scope or DEFAULT_STEP_UNVERIFIABLE,
        elapsed_ms=elapsed_ms,
    )
