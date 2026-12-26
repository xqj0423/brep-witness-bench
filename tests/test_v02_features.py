"""Unit and regression tests for v0.2.0 features (STEP Witness v2 adapter, holdout manifest, version parity)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from brep_witness_bench import __version__
from brep_witness_bench.adapters.step_witness_adapter import translate_spec_for_step_witness
from brep_witness_bench.models import (
    BoundingBoxMm,
    ExpectedHoleSpec,
    PartSpecification,
    ToleranceSpec,
)
from brep_witness_bench.runner import verify_holdout_manifest


def _make_spec(
    holes: list[ExpectedHoleSpec],
    *,
    bbox_z: tuple[float, float] = (0.0, 20.0),
) -> PartSpecification:
    return PartSpecification(
        part_id="TEST_PART",
        name="Test Part",
        category="holes",
        test_purpose="unit test",
        expected_volume_mm3=50000.0,
        expected_bbox_mm=BoundingBoxMm(
            min_mm=[0.0, 0.0, bbox_z[0]],
            max_mm=[100.0, 60.0, bbox_z[1]],
            size_mm=[100.0, 60.0, bbox_z[1] - bbox_z[0]],
        ),
        expected_holes=holes,
        tolerances=ToleranceSpec(),
    )


def test_version_is_0_2_0():
    assert __version__ == "0.2.0"


def test_step_witness_v1_prefilters_blind_and_stepped():
    spec_blind = _make_spec(
        [ExpectedHoleSpec(center_mm=[50.0, 30.0, 14.0], axis=[0.0, 0.0, 1.0], diameter_mm=12.0, depth_mm=12.0, hole_kind="blind")]
    )
    sw1, reason1 = translate_spec_for_step_witness(spec_blind, schema_version=1)
    assert sw1 is None
    assert reason1 == "reference_hole_kind_out_of_scope:blind"

    sw2, reason2 = translate_spec_for_step_witness(spec_blind, schema_version=2)
    assert reason2 is None
    assert sw2 is not None
    assert sw2["version"] == 2
    assert len(sw2["holes"]) == 1
    assert sw2["holes"][0]["type"] == "blind"
    assert sw2["holes"][0]["opening"] == "+Z"
    assert sw2["holes"][0]["z"] == 20.0
    assert sw2["holes"][0]["through"] is False


def test_step_witness_v2_opposing_blind_and_counterbore_and_three_stage():
    # Opposing +Z and -Z blind holes separated by septum -> two distinct blind holes
    spec_opp = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[40.0, 30.0, 16.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=8.0, hole_kind="blind"),
            ExpectedHoleSpec(center_mm=[40.0, 30.0, 4.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=8.0, hole_kind="blind"),
        ]
    )
    sw_opp, err = translate_spec_for_step_witness(spec_opp, schema_version=2)
    assert err is None and sw_opp is not None
    assert len(sw_opp["holes"]) == 2
    openings = sorted(h["opening"] for h in sw_opp["holes"])
    assert openings == ["+Z", "-Z"]

    # 2-stage counterbore through-hole
    spec_cb = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 17.0], axis=[0.0, 0.0, 1.0], diameter_mm=18.0, depth_mm=6.0, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 7.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=14.0, hole_kind="stepped_segment"),
        ]
    )
    sw_cb, err = translate_spec_for_step_witness(spec_cb, schema_version=2)
    assert err is None and sw_cb is not None
    assert len(sw_cb["holes"]) == 1
    h = sw_cb["holes"][0]
    assert h["type"] == "counterbore"
    assert h["through"] is True
    assert h["opening"] == "+Z"
    assert h["z"] == 20.0
    assert h["stages"] == [{"diameter": 18.0, "depth": 6.0}, {"diameter": 10.0, "depth": 14.0}]

    # 3-stage stepped through-hole
    spec_st = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[45.0, 33.0, 23.0], axis=[0.0, 0.0, 1.0], diameter_mm=24.0, depth_mm=6.0, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[45.0, 33.0, 16.0], axis=[0.0, 0.0, 1.0], diameter_mm=16.0, depth_mm=8.0, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[45.0, 33.0, 6.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=12.0, hole_kind="stepped_segment"),
        ],
        bbox_z=(0.0, 26.0),
    )
    sw_st, err = translate_spec_for_step_witness(spec_st, schema_version=2, include_volume=False)
    assert err is None and sw_st is not None
    assert "volume_mm3" not in sw_st
    assert sw_st["holes"][0]["type"] == "stepped"
    assert len(sw_st["holes"][0]["stages"]) == 3


def test_step_witness_v2_prefilters_non_z_axis():
    spec_x = _make_spec(
        [ExpectedHoleSpec(center_mm=[40.0, 20.0, 10.0], axis=[1.0, 0.0, 0.0], diameter_mm=10.0, depth_mm=80.0, hole_kind="through")]
    )
    sw_x, reason = translate_spec_for_step_witness(spec_x, schema_version=2)
    assert sw_x is None
    assert reason is not None and reason.startswith("reference_hole_axis_not_z")


def test_verify_holdout_manifest_detects_tamper(tmp_path: Path):
    pdir = tmp_path / "primitives" / "H01"
    pdir.mkdir(parents=True)
    step = pdir / "H01.step"
    spec = pdir / "specification.json"
    gt = pdir / "ground_truth.json"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    spec.write_text("{}", encoding="utf-8")
    gt.write_text(
        json.dumps(
            {
                "analytical_theory": {"volume_mm3": {"value": 1000.0}},
                "solidworks_measured": {"volume_mm3": {"value": 1000.0}},
                "ocp_independent": {"volume_mm3": {"value": 1000.0}},
            }
        ),
        encoding="utf-8",
    )
    h_step = hashlib.sha256(step.read_bytes()).hexdigest()
    h_spec = hashlib.sha256(spec.read_bytes()).hexdigest()
    h_gt = hashlib.sha256(gt.read_bytes()).hexdigest()

    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_holdout",
        "standard_parts": [
            {
                "part_id": "H01",
                "step_relpath": "primitives/H01/H01.step",
                "step_sha256": h_step,
                "spec_sha256": h_spec,
                "ground_truth_sha256": h_gt,
            }
        ],
        "adversarial_cases": [],
    }
    (tmp_path / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    ok_res = verify_holdout_manifest(tmp_path)
    assert ok_res["ok"] is True
    assert ok_res["checked_hashes"] == 3
    assert ok_res["checked_three_source_parts"] == 1

    # Tamper STEP file -> must fail closed
    step.write_text("ISO-10303-21;\nTAMPERED\nEND-ISO-10303-21;\n", encoding="utf-8")
    bad_res = verify_holdout_manifest(tmp_path)
    assert bad_res["ok"] is False
    assert any("std_hash_mismatch:H01:step" in e for e in bad_res["errors"])
