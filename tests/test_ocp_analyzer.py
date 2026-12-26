"""Tests for Open CASCADE (OCP) geometry inspection and hole vs boss vs fillet separation."""

from __future__ import annotations

from pathlib import Path

import pytest

from brep_witness_bench.ocp_analyzer import inspect_step_file

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def _require(rel: str) -> Path:
    p = BENCH / rel
    if not p.is_file():
        pytest.skip(f"Benchmark artifact not built yet: {rel}")
    return p


def test_inspect_rect_block() -> None:
    p = _require("primitives/A01_rect_block/A01_rect_block.step")
    insp = inspect_step_file(p)
    assert insp.topology_valid
    assert insp.is_closed
    assert insp.solid_count == 1
    assert abs(insp.volume_mm3 - 80000.0) < 0.05
    assert abs(insp.surface_area_mm2 - 13200.0) < 0.1
    assert len(insp.holes) == 0


def test_cylinder_boss_is_not_classified_as_hole() -> None:
    p = _require("primitives/A02_cylinder/A02_cylinder.step")
    insp = inspect_step_file(p)
    assert len(insp.holes) == 0
    assert len(insp.bosses) == 1
    assert abs(insp.bosses[0].diameter_mm - 40.0) < 0.02


def test_hollow_tube_separates_boss_and_hole() -> None:
    p = _require("primitives/A05_hollow_tube/A05_hollow_tube.step")
    insp = inspect_step_file(p)
    assert len(insp.bosses) == 1
    assert len(insp.holes) == 1
    assert abs(insp.bosses[0].diameter_mm - 50.0) < 0.02
    assert abs(insp.holes[0].diameter_mm - 30.0) < 0.02
    assert insp.holes[0].hole_kind == "through"


def test_blind_vs_through_hole_classification() -> None:
    p_th = _require("holes/B01_single_through_hole/B01_single_through_hole.step")
    i_th = inspect_step_file(p_th)
    assert len(i_th.holes) == 1
    assert i_th.holes[0].hole_kind == "through"

    p_bl = _require("holes/B02_blind_hole/B02_blind_hole.step")
    i_bl = inspect_step_file(p_bl)
    assert len(i_bl.holes) == 1
    assert i_bl.holes[0].hole_kind == "blind"
    assert abs(i_bl.holes[0].depth_mm - 15.0) < 0.05


def test_fillets_are_not_counted_as_holes() -> None:
    p = _require("fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step")
    insp = inspect_step_file(p)
    assert len(insp.holes) == 4
    assert len(insp.fillet_arcs) >= 4
    assert all(abs(f.radius_mm - 3.0) < 0.05 for f in insp.fillet_arcs)
