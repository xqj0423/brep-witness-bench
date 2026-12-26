"""Tests for strict spec validation, strict vs rigid-aligned STEP comparison, and adversarial detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from brep_witness_bench.models import ToleranceSpec, Verdict
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def _require(rel: str) -> Path:
    p = BENCH / rel
    if not p.is_file():
        pytest.skip(f"Benchmark artifact not built yet: {rel}")
    return p


def test_validate_b01_passes() -> None:
    step = _require("holes/B01_single_through_hole/B01_single_through_hole.step")
    spec = _require("holes/B01_single_through_hole/specification.json")
    rep = validate_step_against_spec(step, spec)
    assert rep.verdict == Verdict.PASS
    assert rep.failed_checks == []


def test_equal_volume_hole_shift_caught_by_compare() -> None:
    ref = _require("discrimination/F01_same_vol_hole_pos/F01_same_vol_hole_pos.step")
    bad = _require("discrimination/F01_wrong_hole_pos/F01_wrong_hole_pos.step")
    cmp_rep = compare_step_files(ref, bad)
    assert cmp_rep.verdict == Verdict.FAIL
    assert cmp_rep.strict_pass is False
    # Volume difference is ~0, yet symmetric boolean diff is huge!
    assert cmp_rep.volume_diff_mm3 < 0.05
    assert cmp_rep.symmetric_diff_volume_mm3 is not None
    assert cmp_rep.symmetric_diff_volume_mm3 > 1000.0


def test_coord_rotation_strict_fail_but_rigid_aligned_pass() -> None:
    ref = _require("holes/B05_asymmetric_multi_hole_plate/B05_asymmetric_multi_hole_plate.step")
    rot = _require("adversarial/ADV15_coord_rotation_90z/ADV15_coord_rotation_90z.step")
    strict_rep = compare_step_files(ref, rot, allow_rigid_alignment=False)
    assert strict_rep.verdict == Verdict.FAIL
    assert strict_rep.strict_pass is False

    aligned_rep = compare_step_files(ref, rot, allow_rigid_alignment=True)
    assert aligned_rep.strict_pass is False
    assert aligned_rep.aligned_pass is True
    assert abs(aligned_rep.alignment.rotation_deg - 90.0) < 1.0


def test_equivalent_models_have_zero_false_positives() -> None:
    pairs = [
        ("primitives/A01_rect_block/A01_rect_block.step", "adversarial/EQ01_block_two_extrudes_merged/EQ01_block_two_extrudes_merged.step"),
        ("primitives/A02_cylinder/A02_cylinder.step", "adversarial/EQ02_cylinder_revolve_vs_extrude/EQ02_cylinder_revolve_vs_extrude.step"),
        ("patterns/D02_linear_pattern_2d/D02_linear_pattern_2d.step", "adversarial/EQ03_holes_individual_vs_batch/EQ03_holes_individual_vs_batch.step"),
        ("fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step", "adversarial/EQ04_fillet_in_sketch_vs_feature/EQ04_fillet_in_sketch_vs_feature.step"),
        ("holes/B01_single_through_hole/B01_single_through_hole.step", "adversarial/EQ05_step_ap242_vs_ap214/EQ05_step_ap242_vs_ap214.step"),
    ]
    for r_rel, e_rel in pairs:
        r_p = _require(r_rel)
        e_p = _require(e_rel)
        rep = compare_step_files(r_p, e_p, tolerances=ToleranceSpec(hole_center_mm=0.005))
        assert rep.verdict == Verdict.PASS, f"False positive on {e_rel}: {rep.reasons}"
