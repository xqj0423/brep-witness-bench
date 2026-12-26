"""Orchestrator to build parametric benchmark parts & adversarial models in SOLIDWORKS 2026,
compute independent analytical ground truth, verify with Open CASCADE (OCP), and emit
standardized deliverables (SLDPRT, STEP, specification.json, ground_truth.json, recipe.md, preview.png).
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from brep_witness_bench.math_truth import compute_analytical_truth
from brep_witness_bench.models import (
    GroundTruthDocument,
    PartSpecification,
    ProvenanceKind,
    ToleranceSpec,
    ValueRecord,
)
from brep_witness_bench.ocp_analyzer import inspect_step_file
from brep_witness_bench.renderer import render_step_preview_png
from builders.solidworks import catalog
from builders.solidworks import sw_core as sw

BENCHMARKS_DIR = PROJECT_ROOT / "benchmarks"

MINIMAL_STANDARD_IDS = [
    "A01_rect_block",
    "B01_single_through_hole",
    "D02_linear_pattern_2d",
    "C02_multi_edge_fillet",
    "F01_same_vol_hole_pos",
]
MINIMAL_ADVERSARIAL_IDS = ["F01_wrong_hole_pos"]


def _precision_tolerances(part_id: str) -> ToleranceSpec:
    # B01 uses precision 0.005 mm hole center tolerance so ADV01 (0.01 mm shift) is strictly testable
    if part_id == "B01_single_through_hole":
        return ToleranceSpec(hole_center_mm=0.005, symmetric_diff_mm3=0.5)
    return ToleranceSpec()


def _write_recipe_md(
    part_dir: Path,
    part_id: str,
    name: str,
    category: str,
    purpose: str,
    params: dict[str, Any],
    sw_meas: dict[str, Any],
    step_header: dict[str, Any],
) -> None:
    lines = [
        f"# {part_id} — {name}",
        "",
        f"- **Category**: `{category}`",
        f"- **Test Purpose**: {purpose}",
        "- **Units**: `mm` (SOLIDWORKS MMGS)",
        f"- **STEP Protocol**: `{step_header.get('schema', 'unknown')}`",
        f"- **Rebuild Errors**: `{len(sw_meas.get('rebuild_errors', []))}`",
        f"- **Solid Count**: `{sw_meas.get('solid_count')}`",
        "",
        "## Design Parameters",
        "",
        "```json",
        json.dumps(params, indent=2, ensure_ascii=False),
        "```",
        "",
        "## Reproduce",
        "",
        "```powershell",
        f"python builders/solidworks/build_benchmark.py --part {part_id}",
        f"cadbench validate benchmarks/{category}/{part_id}/{part_id}.step --spec benchmarks/{category}/{part_id}/specification.json",
        "```",
        "",
    ]
    (part_dir / "recipe.md").write_text("\n".join(lines), encoding="utf-8")


def build_standard_part(app: Any, item: dict[str, Any]) -> dict[str, Any]:
    part_id = item["part_id"]
    cat = item["category"]
    params = item["params"]
    part_dir = BENCHMARKS_DIR / cat / part_id
    part_dir.mkdir(parents=True, exist_ok=True)

    sldprt = part_dir / f"{part_id}.sldprt"
    step = part_dir / f"{part_id}.step"
    sw_preview = part_dir / "preview_sw.png"
    preview = part_dir / "preview.png"

    doc = sw.new_mmgs_part(app)
    try:
        item["builder"](doc, params)
        build_res = sw.save_verify_and_close(app, doc, sldprt, step, preview_path=sw_preview, step_ap=214)
    except Exception:
        try:
            app.CloseDoc(str(sw.com_val(doc, "GetTitle")))
        except Exception:
            pass
        raise

    sw_meas = build_res["sw_measured"]
    # Render deterministic real-geometry preview directly from STEP (and keep SW native preview too)
    render_step_preview_png(step, preview, title=f"{part_id} — {item['name']}")

    # 1. Independent analytical theory (NEVER uses SW or OCP!)
    math_res = compute_analytical_truth(part_id, params)
    sf = math_res["spec_fields"]
    tol = _precision_tolerances(part_id)

    spec = PartSpecification(
        part_id=part_id,
        name=item["name"],
        category=cat,
        test_purpose=item["test_purpose"],
        units="mm",
        design_parameters=params,
        expected_solid_count=1,
        expected_volume_mm3=sf.get("expected_volume_mm3"),
        expected_surface_area_mm2=sf.get("expected_surface_area_mm2"),
        expected_centroid_mm=sf.get("expected_centroid_mm"),
        expected_bbox_mm=sf.get("expected_bbox_mm"),
        expected_holes=sf.get("expected_holes"),
        expected_fillet_radii_mm=sf.get("expected_fillet_radii_mm"),
        expected_chamfer_sizes_mm=sf.get("expected_chamfer_sizes_mm"),
        tolerances=tol,
        provenance_notes={
            "expected_values_source": "analytical_theory (brep_witness_bench.math_truth) — strictly independent of SOLIDWORKS and Open CASCADE",
        },
    )
    (part_dir / "specification.json").write_text(spec.model_dump_json(indent=2), encoding="utf-8")

    # 2. Independent OCP measurement on exported STEP
    ocp_insp = inspect_step_file(step)

    # 3. Three-way provenance ground_truth.json
    sw_records = {
        "volume_mm3": ValueRecord(value=sw_meas["volume_mm3"], unit="mm^3", provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="ISldWorks::CreateMassProperty2.Volume"),
        "surface_area_mm2": ValueRecord(value=sw_meas["surface_area_mm2"], unit="mm^2", provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="ISldWorks::CreateMassProperty2.SurfaceArea"),
        "centroid_mm": ValueRecord(value=sw_meas["centroid_mm"], unit="mm", provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="ISldWorks::CreateMassProperty2.CenterOfMass"),
        "bbox_mm": ValueRecord(value=sw_meas["bbox_mm"], unit="mm", provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="IBody2::GetBodyBox"),
        "solid_count": ValueRecord(value=sw_meas["solid_count"], unit="count", provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="IPartDoc::GetBodies2(0, True)"),
        "rebuild_errors": ValueRecord(value=sw_meas["rebuild_errors"], unit=None, provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="IFeature::GetErrorCode"),
        "sketches": ValueRecord(value=sw_meas["sketches"], unit=None, provenance=ProvenanceKind.SOLIDWORKS_MEASURED, formula_or_method="ISketch::GetConstrainedStatus"),
    }
    ocp_records = {
        "topology_valid": ValueRecord(value=ocp_insp.topology_valid, unit=None, provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="BRepCheck_Analyzer::IsValid"),
        "volume_mm3": ValueRecord(value=ocp_insp.volume_mm3, unit="mm^3", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="BRepGProp::VolumeProperties_s"),
        "surface_area_mm2": ValueRecord(value=ocp_insp.surface_area_mm2, unit="mm^2", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="BRepGProp::SurfaceProperties_s"),
        "centroid_mm": ValueRecord(value=ocp_insp.centroid_mm, unit="mm", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="GProp_GProps::CentreOfMass"),
        "bbox_mm": ValueRecord(value=ocp_insp.bbox_mm.model_dump(), unit="mm", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="BRepBndLib::AddOptimal_s"),
        "solid_count": ValueRecord(value=ocp_insp.solid_count, unit="count", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="TopExp_Explorer(TopAbs_SOLID)"),
        "holes": ValueRecord(value=[h.model_dump() for h in ocp_insp.holes], unit="mm", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="BRepAdaptor_Surface + BRepClass3d_SolidClassifier"),
        "fillet_arcs": ValueRecord(value=[f.model_dump() for f in ocp_insp.fillet_arcs], unit="mm", provenance=ProvenanceKind.OCP_INDEPENDENT, formula_or_method="Partial cylindrical face classifier"),
    }
    gt = GroundTruthDocument(
        part_id=part_id,
        name=item["name"],
        category=cat,
        units="mm",
        coordinate_system=spec.coordinate_system,
        design_parameters=params,
        design_intent=item["test_purpose"],
        tolerances=tol,
        analytical_theory=math_res["analytical_theory"],
        solidworks_measured=sw_records,
        ocp_independent=ocp_records,
        reference_only={},
        not_verified_fields=math_res["not_verified_fields"],
    )
    (part_dir / "ground_truth.json").write_text(gt.model_dump_json(indent=2), encoding="utf-8")
    _write_recipe_md(part_dir, part_id, item["name"], cat, item["test_purpose"], params, sw_meas, build_res["step_header"])

    th_vol = sf.get("expected_volume_mm3")
    vol_err = round(ocp_insp.volume_mm3 - th_vol, 4) if th_vol is not None else None
    # Enforce Rule A & Rule B conflict arbitration (docs/BENCHMARK_PROTOCOL.md)
    if th_vol is not None:
        v_tol = max(tol.volume_abs_mm3, abs(th_vol) * tol.volume_rel)
        if abs(sw_meas["volume_mm3"] - th_vol) > v_tol:
            raise RuntimeError(
                f"Rule A conflict on {part_id}: SW volume {sw_meas['volume_mm3']} vs theory {th_vol} (tol={v_tol})"
            )
        if abs(ocp_insp.volume_mm3 - th_vol) > v_tol:
            raise RuntimeError(
                f"Rule B conflict on {part_id}: OCP volume {ocp_insp.volume_mm3} vs theory {th_vol} (tol={v_tol})"
            )
    print(
        f"[STD] {part_id:34s} | Th={th_vol:10.2f} | SW={sw_meas['volume_mm3']:10.2f} | "
        f"OCP={ocp_insp.volume_mm3:10.2f} | dV={vol_err:+.4f} | H={len(ocp_insp.holes)} | Err={len(sw_meas['rebuild_errors'])}"
    )
    return {
        "part_id": part_id,
        "status": "ok",
        "theory_vol": th_vol,
        "sw_vol": sw_meas["volume_mm3"],
        "ocp_vol": ocp_insp.volume_mm3,
        "vol_err": vol_err,
        "rebuild_errors": sw_meas["rebuild_errors"],
    }


def _reexport_step_via_ocp(step_path: Path, schema: str | None = None, unit: str | None = None) -> None:
    """Re-export a STEP file through Open CASCADE when testing AP242 or INCH STEP headers."""
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    from brep_witness_bench.ocp_analyzer import load_step_shape
    from brep_witness_bench.privacy import sanitize_step_header

    shape = load_step_shape(step_path)
    _ = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.schema", schema or "AP214CD")
    Interface_Static.SetCVal_s("write.step.unit", unit or "MM")
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(step_path))
    sanitize_step_header(step_path)
    # Restore defaults
    Interface_Static.SetCVal_s("write.step.schema", "AP214CD")
    Interface_Static.SetCVal_s("write.step.unit", "MM")


def build_adversarial_case(app: Any, item: dict[str, Any]) -> dict[str, Any]:
    case_id = item["case_id"]
    ref_id = item["reference_part_id"]
    ref_cat = catalog.STANDARD_BY_ID[ref_id]["category"]
    case_dir = BENCHMARKS_DIR / item["subdir"] / case_id
    case_dir.mkdir(parents=True, exist_ok=True)

    sldprt = case_dir / f"{case_id}.sldprt"
    step = case_dir / f"{case_id}.step"
    preview = case_dir / "preview.png"
    step_ap = item.get("step_ap", 214)

    doc = sw.new_mmgs_part(app)
    try:
        item["builder"](doc, item)
        # Export base AP214 STEP from SOLIDWORKS; for true AP242 or INCH STEP headers, re-export via OCCT
        build_res = sw.save_verify_and_close(app, doc, sldprt, step, preview_path=None, step_ap=214)
    except Exception:
        try:
            app.CloseDoc(str(sw.com_val(doc, "GetTitle")))
        except Exception:
            pass
        raise

    if step_ap == 242:
        _reexport_step_via_ocp(step, schema="AP242DIS", unit="MM")
    elif case_id == "ADV14_wrong_unit_inch":
        _reexport_step_via_ocp(step, schema="AP214CD", unit="INCH")

    ocp_check = inspect_step_file(step)
    if step_ap == 242 and not (ocp_check.step_schema and "AP242" in ocp_check.step_schema.upper()):
        raise RuntimeError(f"Expected AP242 STEP schema for {case_id}, got {ocp_check.step_schema!r}")
    if case_id == "ADV14_wrong_unit_inch" and ocp_check.step_length_unit != "inch":
        raise RuntimeError(f"Expected INCH STEP unit for {case_id}, got {ocp_check.step_length_unit!r}")

    face_rgb = (0.82, 0.34, 0.32) if item["expected_is_error"] else (0.28, 0.68, 0.48)
    render_step_preview_png(step, preview, title=f"{case_id} ({'ERROR' if item['expected_is_error'] else 'EQUIV'})", face_rgb=face_rgb)

    meta = {
        "case_id": case_id,
        "name": item["name"],
        "suite_group": item["suite_group"],
        "error_category": item["error_category"],
        "expected_is_error": item["expected_is_error"],
        "description": item["description"],
        "reference_part_id": ref_id,
        "reference_step_relpath": f"{ref_cat}/{ref_id}/{ref_id}.step",
        "candidate_step": f"{case_id}.step",
        "step_ap": step_ap,
        "verified_step_schema": ocp_check.step_schema,
        "verified_step_length_unit": ocp_check.step_length_unit,
        "sw_measured": build_res["sw_measured"],
    }
    (case_dir / "case_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[ADV] {case_id:34s} | err={str(item['expected_is_error']):5s} | "
        f"SW_vol={build_res['sw_measured']['volume_mm3']:12.2f} | bodies={build_res['sw_measured']['solid_count']}"
    )
    return {"case_id": case_id, "status": "ok"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build BRep Witness Benchmark specimens in SOLIDWORKS 2026.")
    parser.add_argument("--batch", choices=["minimal", "standard", "adversarial", "all"], default="minimal")
    parser.add_argument("--part", default=None, help="Build a single part_id or case_id.")
    parser.add_argument("--skip-existing", action="store_true", help="Skip parts whose STEP & ground_truth already exist.")
    args = parser.parse_args()

    app, started = sw.connect_solidworks(start_if_needed=True)
    env = sw.sw_env_info(app)
    print(f"Connected to SOLIDWORKS: {env} (started_by_us={started})")

    std_targets: list[dict[str, Any]] = []
    adv_targets: list[dict[str, Any]] = []

    if args.part:
        std_targets = [x for x in catalog.STANDARD_CATALOG if x["part_id"] == args.part]
        adv_targets = [x for x in catalog.ADVERSARIAL_CATALOG if x["case_id"] == args.part]
        if not std_targets and not adv_targets:
            print(f"Unknown part/case ID: {args.part}", file=sys.stderr)
            return 2
    elif args.batch == "minimal":
        std_targets = [x for x in catalog.STANDARD_CATALOG if x["part_id"] in MINIMAL_STANDARD_IDS]
        adv_targets = [x for x in catalog.ADVERSARIAL_CATALOG if x["case_id"] in MINIMAL_ADVERSARIAL_IDS]
    elif args.batch == "standard":
        std_targets = list(catalog.STANDARD_CATALOG)
    elif args.batch == "adversarial":
        adv_targets = list(catalog.ADVERSARIAL_CATALOG)
    elif args.batch == "all":
        std_targets = list(catalog.STANDARD_CATALOG)
        adv_targets = list(catalog.ADVERSARIAL_CATALOG)

    failures = []
    for item in std_targets:
        pdir = BENCHMARKS_DIR / item["category"] / item["part_id"]
        if args.skip_existing and (pdir / f"{item['part_id']}.step").is_file() and (pdir / "ground_truth.json").is_file():
            print(f"[SKIP] {item['part_id']}")
            continue
        try:
            build_standard_part(app, item)
        except Exception as exc:
            failures.append((item["part_id"], str(exc)))
            print(f"[FAIL] {item['part_id']}: {exc}", file=sys.stderr)
            traceback.print_exc()

    for item in adv_targets:
        cdir = BENCHMARKS_DIR / item["subdir"] / item["case_id"]
        if args.skip_existing and (cdir / f"{item['case_id']}.step").is_file() and (cdir / "case_meta.json").is_file():
            print(f"[SKIP] {item['case_id']}")
            continue
        try:
            build_adversarial_case(app, item)
        except Exception as exc:
            failures.append((item["case_id"], str(exc)))
            print(f"[FAIL] {item['case_id']}: {exc}", file=sys.stderr)
            traceback.print_exc()

    print(f"\nDone: std={len(std_targets)}, adv={len(adv_targets)}, failures={len(failures)}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
