"""Unit and regression tests for v0.2.0 features (STEP Witness v2 adapter, holdout gate, path safety, sdist audit)."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path
from unittest.mock import patch

from brep_witness_bench import __version__
from brep_witness_bench.adapters import step_witness_adapter as sw_mod
from brep_witness_bench.adapters.step_witness_adapter import (
    run_step_witness_adapter,
    translate_spec_for_step_witness,
)
from brep_witness_bench.baselines import run_naive_baselines
from brep_witness_bench.models import (
    BoundingBoxMm,
    ExpectedHoleSpec,
    PartSpecification,
    ToleranceSpec,
)
from brep_witness_bench.privacy import audit_archive_privacy
from brep_witness_bench.runner import run_holdout_evaluation, verify_holdout_manifest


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
    spec_opp = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[40.0, 30.0, 16.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=8.0, hole_kind="blind"),
            ExpectedHoleSpec(center_mm=[40.0, 30.0, 4.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=8.0, hole_kind="blind"),
        ]
    )
    sw_opp, err = translate_spec_for_step_witness(spec_opp, schema_version=2)
    assert err is None and sw_opp is not None
    assert len(sw_opp["holes"]) == 2
    assert sorted(h["opening"] for h in sw_opp["holes"]) == ["+Z", "-Z"]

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


def test_step_witness_v2_thin_floor_stepped_blind_not_misclassified_as_through():
    # 0.10 mm thin floor at bottom (Z in [0.10, 20.0]) MUST stay blind/stepped, NOT through=True!
    spec_thin = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 17.0], axis=[0.0, 0.0, 1.0], diameter_mm=18.0, depth_mm=6.0, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 7.05], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=13.9, hole_kind="stepped_segment"),
        ],
        bbox_z=(0.0, 20.0),
    )
    sw_thin, err = translate_spec_for_step_witness(spec_thin, schema_version=2)
    assert err is None and sw_thin is not None
    assert len(sw_thin["holes"]) == 1
    h = sw_thin["holes"][0]
    assert h["through"] is False
    assert h["type"] == "stepped"
    assert h["opening"] == "+Z"
    assert h["z"] == 20.0


def test_step_witness_v2_opposing_stepped_holes_with_septum_not_merged():
    # Two coaxial opposing stepped blind holes separated by a 0.10 mm solid septum (Z in [9.95, 10.05])
    spec_sep = _make_spec(
        [
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 18.0], axis=[0.0, 0.0, 1.0], diameter_mm=16.0, depth_mm=4.0, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 13.025], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=5.95, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 6.975], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=5.95, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[50.0, 30.0, 2.0], axis=[0.0, 0.0, 1.0], diameter_mm=16.0, depth_mm=4.0, hole_kind="stepped_segment"),
        ],
        bbox_z=(0.0, 20.0),
    )
    sw_sep, err = translate_spec_for_step_witness(spec_sep, schema_version=2)
    assert err is None and sw_sep is not None
    assert len(sw_sep["holes"]) == 2
    by_open = {h["opening"]: h for h in sw_sep["holes"]}
    assert set(by_open.keys()) == {"+Z", "-Z"}
    assert by_open["+Z"]["through"] is False
    assert by_open["-Z"]["through"] is False
    assert by_open["+Z"]["stages"][0]["diameter"] == 16.0
    assert by_open["-Z"]["stages"][0]["diameter"] == 16.0


def test_step_witness_v2_prefilters_non_z_axis():
    spec_x = _make_spec(
        [ExpectedHoleSpec(center_mm=[40.0, 20.0, 10.0], axis=[1.0, 0.0, 0.0], diameter_mm=10.0, depth_mm=80.0, hole_kind="through")]
    )
    sw_x, reason = translate_spec_for_step_witness(spec_x, schema_version=2)
    assert sw_x is None
    assert reason is not None and reason.startswith("reference_hole_axis_not_z")


def test_adapter_and_baselines_confine_paths_and_sanitize_case_id(tmp_path: Path):
    # Create root with an adversarial case that tries path traversal in reference_step_relpath
    root = tmp_path / "bench"
    cdir = root / "adversarial" / "BAD01"
    cdir.mkdir(parents=True)
    (cdir / "cand.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    (cdir / "case_meta.json").write_text(
        json.dumps(
            {
                "case_id": "../../escape_attempt",
                "error_category": "test",
                "expected_is_error": True,
                "candidate_step": "cand.step",
                "reference_step_relpath": "../../outside.step",
            }
        ),
        encoding="utf-8",
    )
    fake_bin = tmp_path / "cadparts.exe"
    fake_bin.write_text("", encoding="utf-8")

    # Baselines must fail closed (NOT_VERIFIED) without reading outside root
    bres = run_naive_baselines(root)
    assert bres["brep_witness_full"]["metrics"]["not_verified"] == 1

    # Adapter must reject traversal at path_validation stage
    ares = run_step_witness_adapter(root, cadparts_bin=str(fake_bin), schema_version=2)
    assert ares["error_cases"] == 1
    assert ares["records"][0]["stage"] == "path_validation"


def test_adapter_v2_holes_only_failure_not_fabricated_as_zero(tmp_path: Path):
    root = tmp_path / "bench"
    rdir = root / "holes" / "P1"
    cdir = root / "adversarial" / "C1"
    rdir.mkdir(parents=True)
    cdir.mkdir(parents=True)
    (rdir / "P1.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    spec = _make_spec(
        [ExpectedHoleSpec(center_mm=[50.0, 30.0, 10.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=20.0, hole_kind="through")]
    )
    (rdir / "specification.json").write_text(spec.model_dump_json(), encoding="utf-8")
    (cdir / "C1.step").write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    (cdir / "case_meta.json").write_text(
        json.dumps(
            {
                "case_id": "C1",
                "error_category": "hole_pos",
                "expected_is_error": True,
                "candidate_step": "C1.step",
                "reference_step_relpath": "holes/P1/P1.step",
            }
        ),
        encoding="utf-8",
    )
    fake_bin = tmp_path / "cadparts.exe"
    fake_bin.write_text("", encoding="utf-8")

    calls = [
        ({"C1": {"status": "fail", "issues": [{"kind": "missing_hole"}]}}, 12.0, None),
        (None, 5.0, "simulated no-volume subprocess failure"),
    ]
    with patch.object(sw_mod, "_run_verify_batch_cli", side_effect=calls):
        res = run_step_witness_adapter(root, cadparts_bin=str(fake_bin), schema_version=2, include_holes_only=True)
    assert res["holes_only_attribution"]["status"] == "error"
    assert res["holes_only_attribution"]["no_volume_full_error_detection_rate"] is None
    assert "error" in res


def test_verify_holdout_manifest_bidirectional_and_blocks_scoring(tmp_path: Path):
    # 1. Missing manifest -> must NOT raise KeyError in run_holdout_evaluation, must block scoring
    empty_dir = tmp_path / "empty_holdout"
    empty_dir.mkdir()
    full_miss, summ_miss = run_holdout_evaluation(empty_dir)
    assert full_miss["status"] == "integrity_failed"
    assert summ_miss["status"] == "integrity_failed"
    assert summ_miss["holdout_integrity"]["ok"] is False
    assert summ_miss["holdout_integrity"]["standard_parts_count"] == 0
    assert full_miss["suite_results"] is None

    # 2. Valid holdout -> passes
    hdir = tmp_path / "holdout"
    pdir = hdir / "primitives" / "H01"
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
    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_holdout",
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 0,
            "positive_error_count": 0,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [
            {
                "part_id": "H01",
                "step_relpath": "primitives/H01/H01.step",
                "step_sha256": hashlib.sha256(step.read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest(),
                "ground_truth_sha256": hashlib.sha256(gt.read_bytes()).hexdigest(),
            }
        ],
        "adversarial_cases": [],
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    ok_res = verify_holdout_manifest(hdir)
    assert ok_res["ok"] is True
    assert ok_res["checked_hashes"] == 3

    # 3. Unlisted extra file on disk MUST fail bidirectional parity!
    extra = hdir / "adversarial" / "UNLISTED"
    extra.mkdir(parents=True)
    (extra / "case_meta.json").write_text("{}", encoding="utf-8")
    unlisted_res = verify_holdout_manifest(hdir)
    assert unlisted_res["ok"] is False
    assert any("unlisted_disk_adversarial_case" in e for e in unlisted_res["errors"])
    (extra / "case_meta.json").unlink()

    # 4. Tampered STEP hash MUST block run_holdout_evaluation scoring
    step.write_text("ISO-10303-21;\nTAMPERED\nEND-ISO-10303-21;\n", encoding="utf-8")
    full_bad, summ_bad = run_holdout_evaluation(hdir)
    assert full_bad["status"] == "integrity_failed"
    assert full_bad["suite_results"] is None
    assert summ_bad["baselines_summary"] == {}


def test_audit_archive_privacy_scans_sdist_tar_gz(tmp_path: Path):
    sdist = tmp_path / "pkg-0.2.0.tar.gz"
    with tarfile.open(sdist, "w:gz") as tf:
        data = b"clean content only\n"
        ti = tarfile.TarInfo("pkg-0.2.0/README.md")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    clean_res = audit_archive_privacy(sdist)
    assert clean_res["clean"] is True
    assert clean_res["text_members_scanned"] == 1

    dirty = tmp_path / "dirty-0.2.0.tar.gz"
    with tarfile.open(dirty, "w:gz") as tf:
        leak = b"leaked path C:\\Users\\someone\\secret\\file.py\n"
        ti = tarfile.TarInfo("dirty-0.2.0/src/leak.py")
        ti.size = len(leak)
        tf.addfile(ti, io.BytesIO(leak))
    dirty_res = audit_archive_privacy(dirty)
    assert dirty_res["clean"] is False
    assert dirty_res["flagged_count"] == 1
