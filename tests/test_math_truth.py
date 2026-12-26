"""Tests for independent analytical geometry formulas (brep_witness_bench.math_truth)."""

from __future__ import annotations

import math

from brep_witness_bench.math_truth import compute_analytical_truth


def test_rect_block_analytical() -> None:
    res = compute_analytical_truth("A01_rect_block", {"length_mm": 80.0, "width_mm": 50.0, "height_mm": 20.0})
    sf = res["spec_fields"]
    assert math.isclose(sf["expected_volume_mm3"], 80000.0, abs_tol=1e-6)
    assert math.isclose(sf["expected_surface_area_mm2"], 13200.0, abs_tol=1e-6)
    assert sf["expected_centroid_mm"] == [40.0, 25.0, 10.0]


def test_sphere_and_cylinder_analytical() -> None:
    s = compute_analytical_truth("A04_sphere", {"diameter_mm": 50.0})["spec_fields"]
    assert math.isclose(s["expected_volume_mm3"], (4.0 / 3.0) * math.pi * 25.0**3, abs_tol=1e-4)
    assert math.isclose(s["expected_surface_area_mm2"], 4.0 * math.pi * 25.0**2, abs_tol=1e-4)

    c = compute_analytical_truth("A02_cylinder", {"diameter_mm": 40.0, "height_mm": 60.0})["spec_fields"]
    assert math.isclose(c["expected_volume_mm3"], math.pi * 20.0**2 * 60.0, abs_tol=1e-4)


def test_single_fillet_analytical() -> None:
    f = compute_analytical_truth(
        "C01_single_edge_fillet",
        {"length_mm": 70.0, "width_mm": 50.0, "height_mm": 20.0, "fillet_radius_mm": 8.0},
    )["spec_fields"]
    exp_v = 70000.0 - 20.0 * 64.0 * (1.0 - math.pi / 4.0)
    assert math.isclose(f["expected_volume_mm3"], exp_v, abs_tol=1e-5)


def test_unknown_part_marks_not_verified() -> None:
    res = compute_analytical_truth("Z99_unknown_part", {})
    assert "volume_mm3" in res["not_verified_fields"]
