"""Regression tests capturing every P0 and P1 finding from the Codex independent audit."""

from __future__ import annotations

from pathlib import Path

import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from brep_witness_bench.models import ToleranceSpec, Verdict
from brep_witness_bench.ocp_analyzer import inspect_step_file
from brep_witness_bench.runner import run_benchmark_suite
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def _write_step(shape, path: Path) -> Path:
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    writer.Write(str(path))
    return path


def test_closed_internal_cavity_detected_strict(tmp_path: Path) -> None:
    """P0 regression: 80x50x20 block vs identical block with 1x1x1 mm internal closed cavity MUST FAIL."""
    outer = BRepPrimAPI_MakeBox(80.0, 50.0, 20.0).Shape()
    cavity = BRepPrimAPI_MakeBox(gp_Pnt(39.5, 24.5, 9.5), 1.0, 1.0, 1.0).Shape()
    hollow = BRepAlgoAPI_Cut(outer, cavity).Shape()

    p_ref = _write_step(outer, tmp_path / "outer.step")
    p_cav = _write_step(hollow, tmp_path / "cavity.step")

    cmp_rep = compare_step_files(p_ref, p_cav, tolerances=ToleranceSpec())
    assert cmp_rep.verdict == Verdict.FAIL
    assert cmp_rep.strict_pass is False
    # True boundary-to-boundary distance from inner cavity to outer surface is >= 9.5 mm!
    assert cmp_rep.hausdorff_distance_mm is not None
    assert cmp_rep.hausdorff_distance_mm >= 9.0
    assert cmp_rep.expected_inspection.shell_count == 1
    assert cmp_rep.actual_inspection.shell_count == 2


def test_thin_floor_blind_hole_0p1mm_classified_blind(tmp_path: Path) -> None:
    """P1 regression: 20 mm block with D8 blind hole leaving 0.10 mm floor MUST be classified blind."""
    block = BRepPrimAPI_MakeBox(40.0, 40.0, 20.0).Shape()
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, 0.10), gp_Dir(0.0, 0.0, 1.0)), 4.0, 25.0).Shape()
    part = BRepAlgoAPI_Cut(block, cyl).Shape()

    p_step = _write_step(part, tmp_path / "thin_floor_blind.step")
    insp = inspect_step_file(p_step)
    assert len(insp.holes) == 1
    assert insp.holes[0].hole_kind == "blind"
    assert abs(insp.holes[0].depth_mm - 19.90) < 0.05


def test_disjoint_coaxial_holes_not_marked_stepped(tmp_path: Path) -> None:
    """P1 regression: coaxial blind holes separated by solid wall MUST NOT be flagged stepped_segment."""
    block = BRepPrimAPI_MakeBox(40.0, 40.0, 30.0).Shape()
    top_hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, 22.0), gp_Dir(0.0, 0.0, 1.0)), 6.0, 10.0).Shape()
    bot_hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 4.0, 10.0).Shape()
    part = BRepAlgoAPI_Cut(BRepAlgoAPI_Cut(block, top_hole).Shape(), bot_hole).Shape()

    p_step = _write_step(part, tmp_path / "disjoint_coaxial.step")
    insp = inspect_step_file(p_step)
    assert len(insp.holes) == 2
    assert all(not h.is_stepped_member for h in insp.holes)
    assert all(h.hole_kind == "blind" for h in insp.holes)


def test_adv09_chamfer_direction_fails_c05_validate() -> None:
    """P1 regression: ADV09 (4x8 mm chamfer) MUST FAIL validation against C05 (8x4 mm) spec."""
    adv09 = BENCH / "adversarial/ADV09_chamfer_direction_wrong/ADV09_chamfer_direction_wrong.step"
    c05_spec = BENCH / "fillets/C05_asymmetric_chamfer/specification.json"
    rep = validate_step_against_spec(adv09, c05_spec)
    assert rep.verdict == Verdict.FAIL
    assert "chamfer_faces" in rep.failed_checks


def test_unknown_step_unit_cannot_pass_validate(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1 regression: STEP file with unparseable length unit MUST NOT silently PASS validate."""
    import brep_witness_bench.ocp_analyzer as amod

    monkeypatch.setattr(amod, "parse_step_metadata", lambda _p: ("AUTOMOTIVE_DESIGN", None))
    step = BENCH / "primitives/A01_rect_block/A01_rect_block.step"
    spec = BENCH / "primitives/A01_rect_block/specification.json"
    rep = validate_step_against_spec(step, spec)
    assert rep.verdict == Verdict.NOT_VERIFIED
    assert "step_length_unit" in rep.not_verified_checks


def test_boolean_failure_cannot_return_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1 regression: if BRepAlgoAPI_Cut fails, compare MUST NOT return PASS."""
    import brep_witness_bench.validator as vmod

    monkeypatch.setattr(
        vmod,
        "compute_boolean_symmetric_diff",
        lambda _a, _b: {"status": "CUT_AB_FAILED", "a_minus_b": None, "b_minus_a": None, "sym_diff": None, "iou": None},
    )
    p = BENCH / "primitives/A01_rect_block/A01_rect_block.step"
    rep = vmod.compare_step_files(p, p)
    assert rep.verdict == Verdict.NOT_VERIFIED
    assert rep.strict_pass is False


def test_runner_does_not_silently_skip_missing_step(tmp_path: Path) -> None:
    """P1 regression: missing STEP referenced by specification/case_meta MUST be reported, not skipped."""
    pdir = tmp_path / "primitives" / "MISSING01"
    pdir.mkdir(parents=True)
    (pdir / "specification.json").write_text(
        (BENCH / "primitives/A01_rect_block/specification.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    res = run_benchmark_suite(tmp_path, suite="standard")
    assert res["standard_summary"]["total"] == 1
    assert res["standard_summary"]["fail"] == 1


def test_thin_septum_0p1mm_between_opposing_blind_holes_not_stepped(tmp_path: Path) -> None:
    """P1 regression: D8 and D12 opposing coaxial blind holes separated by 0.10 mm solid septum MUST NOT be stepped."""
    block = BRepPrimAPI_MakeBox(40.0, 40.0, 30.0).Shape()
    # Top hole: Z in [15.05, 30.0] (D12); Bottom hole: Z in [0.0, 14.95] (D8) -> 0.10 mm solid septum at Z in [14.95, 15.05]
    top_hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, 15.05), gp_Dir(0.0, 0.0, 1.0)), 6.0, 20.0).Shape()
    bot_hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 20.0, -5.0), gp_Dir(0.0, 0.0, 1.0)), 4.0, 19.95).Shape()
    part = BRepAlgoAPI_Cut(BRepAlgoAPI_Cut(block, top_hole).Shape(), bot_hole).Shape()

    p_step = _write_step(part, tmp_path / "thin_septum_coaxial.step")
    insp = inspect_step_file(p_step)
    assert len(insp.holes) == 2
    assert all(h.hole_kind == "blind" for h in insp.holes)
    assert all(not h.is_stepped_member for h in insp.holes)


def test_compare_unknown_step_unit_single_and_both_sides_not_verified(tmp_path: Path) -> None:
    """P1 regression: unknown STEP unit on one or both sides MUST return NOT_VERIFIED in compare, never PASS."""
    src_path = BENCH / "primitives/A01_rect_block/A01_rect_block.step"
    raw = src_path.read_text(encoding="latin-1")
    # Insert STEP comment inside SI_UNIT ( so OCCT still reads valid geometry while regex unit parser returns None
    obfuscated = raw.replace("SI_UNIT (", "SI_UNIT /* unit */ (").replace("SI_UNIT(", "SI_UNIT /* unit */ (")
    assert obfuscated != raw
    p_unk = tmp_path / "a01_unknown_unit.step"
    p_unk.write_text(obfuscated, encoding="latin-1")
    assert inspect_step_file(p_unk).step_length_unit is None

    # One side unknown
    rep_one = compare_step_files(src_path, p_unk)
    assert rep_one.verdict == Verdict.NOT_VERIFIED
    assert rep_one.strict_pass is False

    # Both sides unknown
    rep_both = compare_step_files(p_unk, p_unk)
    assert rep_both.verdict == Verdict.NOT_VERIFIED
    assert rep_both.strict_pass is False


def test_cli_run_returns_nonzero_when_adversarial_has_not_verified(tmp_path: Path) -> None:
    """P1 regression: missing adversarial STEP yields NV=1 and CLI run MUST return non-zero exit code."""
    from brep_witness_bench.cli import main as cli_main

    cdir = tmp_path / "adversarial" / "ADV01_hole_shift_0p01mm"
    cdir.mkdir(parents=True)
    (cdir / "case_meta.json").write_text(
        (BENCH / "adversarial/ADV01_hole_shift_0p01mm/case_meta.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    out_json = tmp_path / "out.json"
    rc = cli_main(["run", "--suite", "adversarial", "--benchmarks-dir", str(tmp_path), "--output", str(out_json)])
    assert rc != 0


def test_cli_run_empty_dir_returns_nonzero(tmp_path: Path) -> None:
    """Caveat fix: running cadbench run on an empty benchmarks dir MUST return non-zero (never 0/0 PASS)."""
    from brep_witness_bench.cli import main as cli_main

    out_json = tmp_path / "empty_out.json"
    rc = cli_main(["run", "--suite", "all", "--benchmarks-dir", str(tmp_path), "--output", str(out_json)])
    assert rc != 0


def test_eq05_true_ap242_and_adv14_true_inch_header() -> None:
    """P1 regression: EQ05 STEP schema must genuinely be AP242 and ADV14 must genuinely declare INCH unit."""
    eq05 = inspect_step_file(BENCH / "adversarial/EQ05_step_ap242_vs_ap214/EQ05_step_ap242_vs_ap214.step")
    assert eq05.step_schema is not None and "AP242" in eq05.step_schema.upper()

    adv14 = inspect_step_file(BENCH / "adversarial/ADV14_wrong_unit_inch/ADV14_wrong_unit_inch.step")
    assert adv14.step_length_unit == "inch"
