"""Unit and regression tests for v0.2.0 features (STEP Witness v2 adapter, holdout gate, path safety, sdist audit)."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path
from unittest.mock import patch

from brep_witness_bench import __version__, cli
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
from brep_witness_bench.runner import (
    run_benchmark_suite,
    run_holdout_evaluation,
    verify_holdout_manifest,
)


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
    assert __version__ == "0.3.0"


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
    spec.write_text(json.dumps({"part_id": "H01"}), encoding="utf-8")
    gt.write_text(
        json.dumps(
            {
                "part_id": "H01",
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
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)"],
        "exporters_not_yet_covered": ["ACIS/ASM"],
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
        fake_win_path = "".join(["C", ":", "\\", "Users", "\\", "someone", "\\", "secret", "\\", "file.py"])
        leak = f"leaked path {fake_win_path}\n".encode()
        ti = tarfile.TarInfo("dirty-0.2.0/src/leak.py")
        ti.size = len(leak)
        tf.addfile(ti, io.BytesIO(leak))
    dirty_res = audit_archive_privacy(dirty)
    assert dirty_res["clean"] is False
    assert dirty_res["flagged_count"] == 1


def _build_minimal_holdout(hdir: Path) -> tuple[Path, dict]:
    pdir = hdir / "primitives" / "H01"
    pdir.mkdir(parents=True)
    step = pdir / "H01.step"
    spec = pdir / "specification.json"
    gt = pdir / "ground_truth.json"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    spec.write_text(json.dumps({"part_id": "H01"}), encoding="utf-8")
    gt.write_text(
        json.dumps(
            {
                "part_id": "H01",
                "analytical_theory": {"volume_mm3": {"value": 1000.0}},
                "solidworks_measured": {"volume_mm3": {"value": 1000.0}},
                "ocp_independent": {"volume_mm3": {"value": 1000.0}},
            }
        ),
        encoding="utf-8",
    )
    entry = {
        "part_id": "H01",
        "step_relpath": "primitives/H01/H01.step",
        "step_sha256": hashlib.sha256(step.read_bytes()).hexdigest(),
        "spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest(),
        "ground_truth_sha256": hashlib.sha256(gt.read_bytes()).hexdigest(),
    }
    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_holdout",
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)"],
        "exporters_not_yet_covered": ["ACIS/ASM"],
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 0,
            "positive_error_count": 0,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [entry],
        "adversarial_cases": [],
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return pdir, manifest


def test_verify_holdout_manifest_rejects_missing_counts_forged_id_and_duplicate_path(tmp_path: Path):
    hdir = tmp_path / "h1"
    _, manifest = _build_minimal_holdout(hdir)

    # 1. Missing counts object must fail
    m_nocounts = {k: v for k, v in manifest.items() if k != "counts"}
    (hdir / "holdout_manifest.json").write_text(json.dumps(m_nocounts), encoding="utf-8")
    res_nc = verify_holdout_manifest(hdir)
    assert res_nc["ok"] is False
    assert "missing_or_invalid_counts_object" in res_nc["errors"]

    # 2. Forged standard part_id must fail spec/step binding
    m_forged = json.loads(json.dumps(manifest))
    m_forged["standard_parts"][0]["part_id"] = "FORGED_ID"
    (hdir / "holdout_manifest.json").write_text(json.dumps(m_forged), encoding="utf-8")
    res_fg = verify_holdout_manifest(hdir)
    assert res_fg["ok"] is False
    assert any("std_spec_part_id_mismatch" in e for e in res_fg["errors"])

    # 3. Same physical STEP path registered twice under two different IDs must fail and not double-count hashes
    m_dup = json.loads(json.dumps(manifest))
    dup_entry = dict(m_dup["standard_parts"][0], part_id="H01_ALIAS")
    m_dup["standard_parts"].append(dup_entry)
    m_dup["counts"]["standard_parts_count"] = 2
    (hdir / "holdout_manifest.json").write_text(json.dumps(m_dup), encoding="utf-8")
    res_dup = verify_holdout_manifest(hdir)
    assert res_dup["ok"] is False
    assert res_dup["checked_hashes"] == 3
    assert any("duplicate_std_step_path" in e for e in res_dup["errors"])


def test_verify_holdout_manifest_catches_corrupt_json_without_crashing(tmp_path: Path):
    hdir = tmp_path / "h_corrupt"
    pdir, manifest = _build_minimal_holdout(hdir)
    gt = pdir / "ground_truth.json"
    gt.write_text("{corrupt json", encoding="utf-8")
    manifest["standard_parts"][0]["ground_truth_sha256"] = hashlib.sha256(gt.read_bytes()).hexdigest()
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    res = verify_holdout_manifest(hdir)
    assert res["ok"] is False
    assert any("std_invalid_gt_json" in e for e in res["errors"])


def test_runner_confines_standard_part_id_within_root(tmp_path: Path):
    # Create an outside .step file and verify specification.json with traversal part_id cannot probe it
    outside = tmp_path / "secret.step"
    outside.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    bench = tmp_path / "bench"
    pdir = bench / "primitives" / "P1"
    pdir.mkdir(parents=True)
    (pdir / "specification.json").write_text(json.dumps({"part_id": "../../../secret"}), encoding="utf-8")
    res = run_benchmark_suite(bench, suite="standard")
    assert res["standard_summary"]["not_verified"] == 1
    assert res["standard_results"][0]["verdict"] == "NOT_VERIFIED"
    assert any("traversal_path_rejected" in c for c in res["standard_results"][0]["not_verified_checks"])


def test_holdout_redacted_summary_strips_raw_paths_and_stderr(tmp_path: Path):
    hdir = tmp_path / "h_secret_path_test"
    _, manifest = _build_minimal_holdout(hdir)
    manifest["standard_parts"][0]["step_relpath"] = "../../" + "".join(["C", ":", "/Users/secret/outside.step"])
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    _, summ = run_holdout_evaluation(hdir)
    raw = json.dumps(summ)
    assert "secret" not in raw
    assert "outside.step" not in raw
    assert summ["status"] == "integrity_failed"
    assert "std_missing_step" in summ["holdout_integrity"]["error_codes"]


def test_run_holdout_cli_exits_nonzero_when_holes_only_fails_even_if_main_green(tmp_path: Path):
    hdir = tmp_path / "h_green_main"
    hdir.mkdir()
    green_integrity = {
        "ok": True,
        "split_name": "synthetic_holdout",
        "protocol_version": "0.2.0",
        "standard_parts_count": 1,
        "adversarial_cases_count": 1,
        "checked_hashes": 5,
        "checked_three_source_parts": 1,
        "exporters_covered": [],
        "exporters_not_yet_covered": [],
        "error_count": 0,
        "errors": [],
    }
    green_suite = {
        "environment": {"bwb_version": "0.2.0"},
        "standard_summary": {"total": 1, "pass": 1, "fail": 0, "not_verified": 0, "pass_rate": 1.0, "avg_elapsed_ms": 1.0},
        "adversarial_summary": {
            "overall": {"tp": 1, "fp": 0, "tn": 0, "fn": 0, "precision": 1.0, "recall": 1.0, "f1_score": 1.0, "not_verified": 0, "total_cases": 1, "avg_elapsed_ms": 1.0},
            "by_category": {},
        },
        "standard_results": [],
        "adversarial_results": [],
    }
    green_naive = {
        k: {"baseline": k, "total_cases": 1, "elapsed_ms": 1.0, "metrics": {"tp": 1, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0}, "missed_error_cases": []}
        for k in ("naive_volume_only", "naive_volume_plus_bbox", "brep_witness_full")
    }
    fake_stderr = "".join(["C", ":", "\\", "Users", "\\", "secret", "\\", "stderr details"])
    bad_sw_v2 = {
        "tool": "STEP Witness (cadparts-witness schema v2)",
        "schema_version": 2,
        "cadparts_version": "0.2.0",
        "available": True,
        "total_cases": 1,
        "adapter_prefiltered_cases": 0,
        "adapter_prefilter_breakdown": {},
        "tool_executed_cases": 1,
        "tool_unsupported_cases": 0,
        "error_cases": 0,
        "scored_in_scope_cases": 1,
        "scored_coverage_ratio": 1.0,
        "in_scope_metrics": {"tp": 1, "fp": 0, "tn": 0, "fn": 0, "precision": 1.0, "recall": 1.0, "f1_score": 1.0},
        "full_suite_error_detection_rate": 1.0,
        "batch_elapsed_ms": 5.0,
        "error": f"holes_only rerun failed: {fake_stderr}",
        "holes_only_attribution": {
            "status": "error",
            "error": fake_stderr,
            "rerun_elapsed_ms": 2.0,
            "no_volume_metrics": None,
            "no_volume_full_error_detection_rate": None,
            "tp_detected_by": None,
        },
    }
    good_sw_v1 = {k: v for k, v in bad_sw_v2.items() if k not in ("error", "holes_only_attribution")}
    good_sw_v1["schema_version"] = 1

    summ_out = tmp_path / "summary.json"
    with (
        patch("brep_witness_bench.runner.verify_holdout_manifest", return_value=green_integrity),
        patch("brep_witness_bench.runner.run_benchmark_suite", return_value=green_suite),
        patch("brep_witness_bench.baselines.run_naive_baselines", return_value=green_naive),
        patch("brep_witness_bench.adapters.step_witness_adapter.resolve_cadparts_bin", return_value="fake_cadparts"),
        patch(
            "brep_witness_bench.adapters.step_witness_adapter.run_step_witness_adapter",
            side_effect=[good_sw_v1, bad_sw_v2],
        ),
    ):
        rc = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--cadparts-bin", "fake_cadparts", "--summary-output", str(summ_out)])

    assert rc == 1
    summ_data = json.loads(summ_out.read_text(encoding="utf-8"))
    assert summ_data["status"] == "baseline_error"
    assert "secret" not in summ_out.read_text(encoding="utf-8")
    assert summ_data["baselines_summary"]["step_witness_v2"]["holes_only_attribution"]["error_code"] == "holes_only_rerun_failed"


def test_verify_holdout_manifest_rejects_missing_gt_part_id_null_gt_and_nested_null(tmp_path: Path):
    hdir = tmp_path / "h_gt_edge"
    pdir, manifest = _build_minimal_holdout(hdir)
    gt_p = pdir / "ground_truth.json"

    def _sync_and_check(gt_text: str) -> dict:
        gt_p.write_text(gt_text, encoding="utf-8")
        manifest["standard_parts"][0]["ground_truth_sha256"] = hashlib.sha256(gt_p.read_bytes()).hexdigest()
        (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return verify_holdout_manifest(hdir)

    # 1. Missing part_id in ground_truth.json
    res_no_id = _sync_and_check(
        json.dumps(
            {
                "analytical_theory": {"volume_mm3": {"value": 1000.0}},
                "solidworks_measured": {"volume_mm3": {"value": 1000.0}},
                "ocp_independent": {"volume_mm3": {"value": 1000.0}},
            }
        )
    )
    assert res_no_id["ok"] is False
    assert any("std_gt_part_id_mismatch" in e for e in res_no_id["errors"])

    # 2. JSON null root in ground_truth.json
    res_null = _sync_and_check("null")
    assert res_null["ok"] is False
    assert any("std_invalid_gt_root" in e for e in res_null["errors"])
    assert any("three_source_count_mismatch" in e for e in res_null["errors"])

    # 3. Nested null in ground_truth.json (must NOT raise AttributeError)
    res_nested = _sync_and_check(
        json.dumps(
            {
                "part_id": "H01",
                "analytical_theory": None,
                "solidworks_measured": {"volume_mm3": None},
                "ocp_independent": {"volume_mm3": {"value": True}},
            }
        )
    )
    assert res_nested["ok"] is False
    assert any("std_incomplete_three_source" in e for e in res_nested["errors"])


def test_verify_holdout_manifest_rejects_null_case_meta_and_string_labels(tmp_path: Path):
    hdir = tmp_path / "h_adv_edge"
    _, manifest = _build_minimal_holdout(hdir)
    adir = hdir / "adversarial" / "A1"
    adir.mkdir(parents=True)
    astep = adir / "A1.step"
    ameta = adir / "case_meta.json"
    astep.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")

    # 1. null case_meta.json
    ameta.write_text("null", encoding="utf-8")
    manifest["adversarial_cases"] = [
        {
            "case_id": "A1",
            "expected_is_error": True,
            "step_relpath": "adversarial/A1/A1.step",
            "step_sha256": hashlib.sha256(astep.read_bytes()).hexdigest(),
            "meta_sha256": hashlib.sha256(ameta.read_bytes()).hexdigest(),
        }
    ]
    manifest["counts"]["adversarial_and_paired_count"] = 1
    manifest["counts"]["positive_error_count"] = 1
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    res_null = verify_holdout_manifest(hdir)
    assert res_null["ok"] is False
    assert any("adv_invalid_meta_root" in e for e in res_null["errors"])

    # 2. String "false" fake label instead of bool
    ameta.write_text(
        json.dumps(
            {
                "case_id": "A1",
                "expected_is_error": "false",
                "candidate_step": "A1.step",
                "reference_step_relpath": "primitives/H01/H01.step",
            }
        ),
        encoding="utf-8",
    )
    manifest["adversarial_cases"][0]["meta_sha256"] = hashlib.sha256(ameta.read_bytes()).hexdigest()
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    res_str = verify_holdout_manifest(hdir)
    assert res_str["ok"] is False
    assert any("adv_meta_invalid_expected_is_error" in e for e in res_str["errors"])


def test_holdout_redacted_summary_filters_path_like_split_name_and_exporters(tmp_path: Path):
    hdir = tmp_path / "h_meta_redact"
    _, manifest = _build_minimal_holdout(hdir)
    sim_path = "".join(["C", ":", "\\", "Users", "\\", "secret_user", "\\", "private_split"])
    manifest["split_name"] = sim_path
    manifest["exporters_covered"] = [sim_path, "FreeCAD 26.3.0"]
    manifest["exporters_not_yet_covered"] = "not-a-list"
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    _, summ = run_holdout_evaluation(hdir)
    raw = json.dumps(summ)
    assert "secret_user" not in raw
    assert "private_split" not in raw
    assert summ["split_name"] == "private_holdout"
    assert summ["holdout_integrity"]["exporters_covered"] == ["[redacted]", "FreeCAD 26.3.0"]
    assert "invalid_exporters_not_yet_covered" in summ["holdout_integrity"]["error_codes"]


def test_run_holdout_explicit_missing_cadparts_bin_fails_closed(tmp_path: Path):
    hdir = tmp_path / "h_missing_cli"
    hdir.mkdir()
    green_integrity = {
        "ok": True,
        "split_name": "synthetic_holdout",
        "protocol_version": "0.2.0",
        "standard_parts_count": 1,
        "adversarial_cases_count": 0,
        "checked_hashes": 3,
        "checked_three_source_parts": 1,
        "exporters_covered": [],
        "exporters_not_yet_covered": [],
        "error_count": 0,
        "errors": [],
    }
    green_suite = {
        "environment": {"bwb_version": "0.2.0"},
        "standard_summary": {"total": 1, "pass": 1, "fail": 0, "not_verified": 0, "pass_rate": 1.0, "avg_elapsed_ms": 1.0},
        "adversarial_summary": {
            "overall": {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "precision": None, "recall": None, "f1_score": None, "not_verified": 0, "total_cases": 0, "avg_elapsed_ms": 0.0},
            "by_category": {},
        },
        "standard_results": [],
        "adversarial_results": [],
    }
    green_naive = {
        k: {"baseline": k, "total_cases": 0, "elapsed_ms": 1.0, "metrics": {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0}, "missed_error_cases": []}
        for k in ("naive_volume_only", "naive_volume_plus_bbox", "brep_witness_full")
    }
    missing_bin = str(tmp_path / "does_not_exist_cadparts.exe")
    summ_out = tmp_path / "summary.json"
    with (
        patch("brep_witness_bench.runner.verify_holdout_manifest", return_value=green_integrity),
        patch("brep_witness_bench.runner.run_benchmark_suite", return_value=green_suite),
        patch("brep_witness_bench.baselines.run_naive_baselines", return_value=green_naive),
    ):
        rc = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--cadparts-bin", missing_bin, "--summary-output", str(summ_out)])

    assert rc == 1
    summ = json.loads(summ_out.read_text(encoding="utf-8"))
    assert summ["status"] == "baseline_error"
    assert "step_witness_v1_unavailable_or_failed" in summ["baseline_error_codes"]
    assert "does_not_exist_cadparts" not in summ_out.read_text(encoding="utf-8")


def test_verify_holdout_manifest_rejects_missing_or_empty_exporters_and_huge_int_overflow(tmp_path: Path):
    hdir = tmp_path / "h_exp_overflow"
    pdir, manifest = _build_minimal_holdout(hdir)

    # 1. Missing exporters_covered and empty exporters_not_yet_covered must both fail
    m_missing = {k: v for k, v in manifest.items() if k != "exporters_covered"}
    m_missing["exporters_not_yet_covered"] = []
    (hdir / "holdout_manifest.json").write_text(json.dumps(m_missing), encoding="utf-8")
    res_me = verify_holdout_manifest(hdir)
    assert res_me["ok"] is False
    assert "invalid_exporters_covered" in res_me["errors"]
    assert "invalid_exporters_not_yet_covered" in res_me["errors"]

    # 2. Empty exporters_covered and missing exporters_not_yet_covered must both fail
    m_empty = {k: v for k, v in manifest.items() if k != "exporters_not_yet_covered"}
    m_empty["exporters_covered"] = []
    (hdir / "holdout_manifest.json").write_text(json.dumps(m_empty), encoding="utf-8")
    res_em = verify_holdout_manifest(hdir)
    assert res_em["ok"] is False
    assert "invalid_exporters_covered" in res_em["errors"]
    assert "invalid_exporters_not_yet_covered" in res_em["errors"]

    # 3. Huge integer (10**400) in ground_truth volume must NOT raise OverflowError
    gt_p = pdir / "ground_truth.json"
    gt_p.write_text(
        json.dumps(
            {
                "part_id": "H01",
                "analytical_theory": {"volume_mm3": {"value": 10**400}},
                "solidworks_measured": {"volume_mm3": {"value": 1000.0}},
                "ocp_independent": {"volume_mm3": {"value": 1000.0}},
            }
        ),
        encoding="utf-8",
    )
    manifest["standard_parts"][0]["ground_truth_sha256"] = hashlib.sha256(gt_p.read_bytes()).hexdigest()
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    res_ovf = verify_holdout_manifest(hdir)
    assert res_ovf["ok"] is False
    assert any("std_incomplete_three_source" in e for e in res_ovf["errors"])


def test_run_holdout_completed_e2e_redacts_notices_categories_and_merges_colliding_buckets(tmp_path: Path):
    """End-to-end real OCP holdout run returning exit 0 (completed) with two colliding path-like exporters & categories."""
    import shutil

    repo_root = Path(__file__).resolve().parents[1]
    bench_root = repo_root / "benchmarks"
    b01_dir = bench_root / "holes" / "B01_single_through_hole"
    adv01_dir = bench_root / "adversarial" / "ADV02_hole_shift_0p1mm"
    adv02_dir = bench_root / "adversarial" / "ADV03_hole_shift_1p0mm"

    hdir = tmp_path / "synthetic_e2e_holdout"
    std_dir = hdir / "holes" / "B01_single_through_hole"
    std_dir.mkdir(parents=True)
    for fn in ("B01_single_through_hole.step", "specification.json", "ground_truth.json"):
        shutil.copy2(b01_dir / fn, std_dir / fn)

    path_exp_1 = "".join(["C", ":", "\\", "Users", "\\", "secret_alpha", "\\", "cad AP242"])
    path_exp_2 = "".join(["D", ":", "\\", "Users", "\\", "secret_beta", "\\", "cad"])
    path_cat_1 = "".join(["C", ":", "\\", "Users", "\\", "secret_cat1", "\\", "shift"])
    path_cat_2 = "".join(["D", ":", "\\", "Users", "\\", "secret_cat2", "\\", "shift"])

    adv_entries = []
    for cid, src_dir, exp_label, cat_label in (
        ("SYN_ADV1", adv01_dir, path_exp_1, path_cat_1),
        ("SYN_ADV2", adv02_dir, path_exp_2, path_cat_2),
    ):
        src_meta = json.loads((src_dir / "case_meta.json").read_text(encoding="utf-8"))
        dst_dir = hdir / "adversarial" / cid
        dst_dir.mkdir(parents=True)
        step_name = f"{cid}.step"
        shutil.copy2(src_dir / src_meta["candidate_step"], dst_dir / step_name)
        meta_obj = {
            "case_id": cid,
            "expected_is_error": True,
            "error_category": cat_label,
            "exporter": exp_label,
            "candidate_step": step_name,
            "reference_step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
            "tolerance_tier": "standard",
        }
        meta_path = dst_dir / "case_meta.json"
        meta_path.write_text(json.dumps(meta_obj), encoding="utf-8")
        adv_entries.append(
            {
                "case_id": cid,
                "expected_is_error": True,
                "step_relpath": f"adversarial/{cid}/{step_name}",
                "step_sha256": hashlib.sha256((dst_dir / step_name).read_bytes()).hexdigest(),
                "meta_sha256": hashlib.sha256(meta_path.read_bytes()).hexdigest(),
            }
        )

    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_e2e",
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)"],
        "exporters_not_yet_covered": ["ACIS/ASM"],
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 2,
            "positive_error_count": 2,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [
            {
                "part_id": "B01_single_through_hole",
                "step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
                "step_sha256": hashlib.sha256((std_dir / "B01_single_through_hole.step").read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256((std_dir / "specification.json").read_bytes()).hexdigest(),
                "ground_truth_sha256": hashlib.sha256((std_dir / "ground_truth.json").read_bytes()).hexdigest(),
            }
        ],
        "adversarial_cases": adv_entries,
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    summ_out = tmp_path / "e2e_summary.json"
    with patch("brep_witness_bench.adapters.step_witness_adapter.resolve_cadparts_bin", return_value=None):
        rc = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_out)])

    assert rc == 0
    raw_text = summ_out.read_text(encoding="utf-8")
    for token in ("secret_alpha", "secret_beta", "secret_cat1", "secret_cat2"):
        assert token not in raw_text

    summ = json.loads(raw_text)
    assert summ["status"] == "completed"
    assert summ["standard_summary"]["pass"] == 1
    assert summ["adversarial_summary"]["overall"]["tp"] == 2
    assert len(summ["step_schema_notices"]) == 1
    assert "[redacted]" in summ["step_schema_notices"][0]
    assert summ["adversarial_summary"]["by_category"]["[redacted]"]["tp"] == 2
    assert summ["adversarial_summary"]["by_category"]["[redacted]"]["count"] == 2
    assert summ["by_exporter"]["[redacted]"]["tp"] == 2
    assert summ["by_exporter"]["[redacted]"]["total"] == 2


def test_run_holdout_redacts_embedded_posix_paths_in_success_and_failure_summaries(tmp_path: Path):
    """Embedded POSIX absolute paths (e.g. source=/home/... or (/srv/...)) must be redacted in both completed and failed summaries."""
    import shutil

    repo_root = Path(__file__).resolve().parents[1]
    bench_root = repo_root / "benchmarks"
    b01_dir = bench_root / "holes" / "B01_single_through_hole"
    adv02_dir = bench_root / "adversarial" / "ADV02_hole_shift_0p1mm"
    adv03_dir = bench_root / "adversarial" / "ADV03_hole_shift_1p0mm"

    hdir = tmp_path / "synthetic_posix_e2e"
    std_dir = hdir / "holes" / "B01_single_through_hole"
    std_dir.mkdir(parents=True)
    for fn in ("B01_single_through_hole.step", "specification.json", "ground_truth.json"):
        shutil.copy2(b01_dir / fn, std_dir / fn)

    posix_home = "/".join(["", "home", "QA_MARKER", "parts"])
    posix_srv = "/".join(["", "srv", "QA_MARKER", "parts"])
    posix_opt = "/".join(["", "opt", "QA_MARKER", "cat"])
    posix_data = "/".join(["", "data", "QA_MARKER", "cat2"])

    exp_1 = f"FreeCAD (source={posix_home}) AP242"
    exp_2 = f"FreeCAD ({posix_srv})"
    cat_1 = f"cat ({posix_opt})"
    cat_2 = f"cat (dir={posix_data})"

    adv_entries = []
    for cid, src_dir, exp_label, cat_label in (
        ("POSIX_ADV1", adv02_dir, exp_1, cat_1),
        ("POSIX_ADV2", adv03_dir, exp_2, cat_2),
    ):
        src_meta = json.loads((src_dir / "case_meta.json").read_text(encoding="utf-8"))
        dst_dir = hdir / "adversarial" / cid
        dst_dir.mkdir(parents=True)
        step_name = f"{cid}.step"
        shutil.copy2(src_dir / src_meta["candidate_step"], dst_dir / step_name)
        meta_obj = {
            "case_id": cid,
            "expected_is_error": True,
            "error_category": cat_label,
            "exporter": exp_label,
            "candidate_step": step_name,
            "reference_step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
            "tolerance_tier": "standard",
        }
        meta_path = dst_dir / "case_meta.json"
        meta_path.write_text(json.dumps(meta_obj), encoding="utf-8")
        adv_entries.append(
            {
                "case_id": cid,
                "expected_is_error": True,
                "step_relpath": f"adversarial/{cid}/{step_name}",
                "step_sha256": hashlib.sha256((dst_dir / step_name).read_bytes()).hexdigest(),
                "meta_sha256": hashlib.sha256(meta_path.read_bytes()).hexdigest(),
            }
        )

    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_posix_e2e",
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)", "FreeCAD 26.3.0 (OCCT 8.0)"],
        "exporters_not_yet_covered": ["ACIS / ASM", "CGM"],
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 2,
            "positive_error_count": 2,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [
            {
                "part_id": "B01_single_through_hole",
                "step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
                "step_sha256": hashlib.sha256((std_dir / "B01_single_through_hole.step").read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256((std_dir / "specification.json").read_bytes()).hexdigest(),
                "ground_truth_sha256": hashlib.sha256((std_dir / "ground_truth.json").read_bytes()).hexdigest(),
            }
        ],
        "adversarial_cases": adv_entries,
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # 1. Completed (exit 0) path must redact all embedded POSIX paths and preserve merged counts
    summ_ok = tmp_path / "posix_ok_summary.json"
    with patch("brep_witness_bench.adapters.step_witness_adapter.resolve_cadparts_bin", return_value=None):
        rc_ok = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_ok)])
    assert rc_ok == 0
    raw_ok = summ_ok.read_text(encoding="utf-8")
    assert "QA_MARKER" not in raw_ok
    data_ok = json.loads(raw_ok)
    assert data_ok["status"] == "completed"
    assert len(data_ok["step_schema_notices"]) == 1
    assert "[redacted]" in data_ok["step_schema_notices"][0]
    assert data_ok["by_exporter"]["[redacted]"]["tp"] == 2
    assert data_ok["by_exporter"]["[redacted]"]["total"] == 2
    assert data_ok["adversarial_summary"]["by_category"]["[redacted]"]["tp"] == 2
    assert data_ok["adversarial_summary"]["by_category"]["[redacted]"]["count"] == 2
    assert data_ok["holdout_integrity"]["exporters_not_yet_covered"] == ["ACIS / ASM", "CGM"]

    # 2. Failure (integrity_failed) path must also redact embedded POSIX paths in split_name / exporters_covered
    manifest_fail = json.loads(json.dumps(manifest))
    manifest_fail["split_name"] = f"split (source={posix_home})"
    manifest_fail["exporters_covered"] = [f"FreeCAD ({posix_srv})", "ACIS/ASM"]
    manifest_fail["exporters_not_yet_covered"] = []
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest_fail), encoding="utf-8")
    summ_fail = tmp_path / "posix_fail_summary.json"
    rc_fail = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_fail)])
    assert rc_fail == 1
    raw_fail = summ_fail.read_text(encoding="utf-8")
    assert "QA_MARKER" not in raw_fail
    data_fail = json.loads(raw_fail)
    assert data_fail["status"] == "integrity_failed"
    assert data_fail["split_name"] == "private_holdout"
    assert data_fail["holdout_integrity"]["exporters_covered"] == ["[redacted]", "ACIS/ASM"]


def test_verify_holdout_manifest_rejects_missing_null_or_list_error_category(tmp_path: Path):
    """Missing, null, blank, or non-string error_category must fail integrity check instead of crashing CLI with KeyError/TypeError."""
    hdir = tmp_path / "h_bad_cat"
    _, manifest = _build_minimal_holdout(hdir)
    adir = hdir / "adversarial" / "A1"
    adir.mkdir(parents=True)
    astep = adir / "A1.step"
    ameta = adir / "case_meta.json"
    astep.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    manifest["adversarial_cases"] = [
        {
            "case_id": "A1",
            "expected_is_error": True,
            "step_relpath": "adversarial/A1/A1.step",
            "step_sha256": hashlib.sha256(astep.read_bytes()).hexdigest(),
            "meta_sha256": "",
        }
    ]
    manifest["counts"]["adversarial_and_paired_count"] = 1
    manifest["counts"]["positive_error_count"] = 1

    base_meta = {
        "case_id": "A1",
        "expected_is_error": True,
        "candidate_step": "A1.step",
        "reference_step_relpath": "primitives/H01/H01.step",
    }
    bad_variants = [
        dict(base_meta),  # missing error_category
        dict(base_meta, error_category=None),
        dict(base_meta, error_category=["shift"]),
        dict(base_meta, error_category="   "),
    ]
    for idx, meta_obj in enumerate(bad_variants):
        ameta.write_text(json.dumps(meta_obj), encoding="utf-8")
        manifest["adversarial_cases"][0]["meta_sha256"] = hashlib.sha256(ameta.read_bytes()).hexdigest()
        (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        res = verify_holdout_manifest(hdir)
        assert res["ok"] is False, f"variant {idx} should fail"
        assert any("adv_meta_invalid_error_category:A1" in e for e in res["errors"])
        summ_out = tmp_path / f"bad_cat_{idx}.json"
        rc = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_out)])
        assert rc == 1
        assert json.loads(summ_out.read_text(encoding="utf-8"))["status"] == "integrity_failed"


def test_run_holdout_redacts_single_segment_and_spaced_posix_paths_in_summary_and_stdout(
    tmp_path: Path, capsys
):
    """Single-segment (/QA_MARKER.step) and quoted space-containing ("/CAD Projects/QA_MARKER/parts") POSIX paths must be redacted in both completed and failed summaries AND stdout."""
    import shutil

    repo_root = Path(__file__).resolve().parents[1]
    bench_root = repo_root / "benchmarks"
    b01_dir = bench_root / "holes" / "B01_single_through_hole"
    adv02_dir = bench_root / "adversarial" / "ADV02_hole_shift_0p1mm"
    adv03_dir = bench_root / "adversarial" / "ADV03_hole_shift_1p0mm"

    hdir = tmp_path / "synthetic_spaced_posix"
    std_dir = hdir / "holes" / "B01_single_through_hole"
    std_dir.mkdir(parents=True)
    for fn in ("B01_single_through_hole.step", "specification.json", "ground_truth.json"):
        shutil.copy2(b01_dir / fn, std_dir / fn)

    single_seg = "/".join(["", "QA_MARKER.step"])
    spaced_posix = "/".join(["", "CAD Projects", "QA_MARKER", "parts"])

    exp_1 = f"FreeCAD (source={single_seg}) AP242"
    exp_2 = f'FreeCAD (source="{spaced_posix}")'

    adv_entries = []
    for cid, src_dir, exp_label in (
        ("SPACED_ADV1", adv02_dir, exp_1),
        ("SPACED_ADV2", adv03_dir, exp_2),
    ):
        src_meta = json.loads((src_dir / "case_meta.json").read_text(encoding="utf-8"))
        dst_dir = hdir / "adversarial" / cid
        dst_dir.mkdir(parents=True)
        step_name = f"{cid}.step"
        shutil.copy2(src_dir / src_meta["candidate_step"], dst_dir / step_name)
        meta_obj = {
            "case_id": cid,
            "expected_is_error": True,
            "error_category": "hole_position_error",
            "exporter": exp_label,
            "candidate_step": step_name,
            "reference_step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
            "tolerance_tier": "standard",
        }
        meta_path = dst_dir / "case_meta.json"
        meta_path.write_text(json.dumps(meta_obj), encoding="utf-8")
        adv_entries.append(
            {
                "case_id": cid,
                "expected_is_error": True,
                "step_relpath": f"adversarial/{cid}/{step_name}",
                "step_sha256": hashlib.sha256((dst_dir / step_name).read_bytes()).hexdigest(),
                "meta_sha256": hashlib.sha256(meta_path.read_bytes()).hexdigest(),
            }
        )

    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_spaced_posix",
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)", "ACIS/ASM"],
        "exporters_not_yet_covered": ["ACIS / ASM", "CGM"],
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 2,
            "positive_error_count": 2,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [
            {
                "part_id": "B01_single_through_hole",
                "step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
                "step_sha256": hashlib.sha256((std_dir / "B01_single_through_hole.step").read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256((std_dir / "specification.json").read_bytes()).hexdigest(),
                "ground_truth_sha256": hashlib.sha256((std_dir / "ground_truth.json").read_bytes()).hexdigest(),
            }
        ],
        "adversarial_cases": adv_entries,
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # 1. Completed (exit 0) path
    summ_ok = tmp_path / "spaced_ok.json"
    with patch("brep_witness_bench.adapters.step_witness_adapter.resolve_cadparts_bin", return_value=None):
        rc_ok = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_ok)])
    out_ok = capsys.readouterr().out
    assert rc_ok == 0
    raw_ok = summ_ok.read_text(encoding="utf-8")
    assert "QA_MARKER" not in raw_ok
    assert "CAD Projects" not in raw_ok
    assert "QA_MARKER" not in out_ok
    data_ok = json.loads(raw_ok)
    assert data_ok["status"] == "completed"
    assert len(data_ok["step_schema_notices"]) == 1
    assert "[redacted]" in data_ok["step_schema_notices"][0]
    assert data_ok["by_exporter"]["[redacted]"]["tp"] == 2
    assert data_ok["by_exporter"]["[redacted]"]["total"] == 2
    assert data_ok["holdout_integrity"]["exporters_covered"] == ["SOLIDWORKS 2026 (Parasolid)", "ACIS/ASM"]
    assert data_ok["holdout_integrity"]["exporters_not_yet_covered"] == ["ACIS / ASM", "CGM"]

    # 2. Failure (integrity_failed) path with spaced POSIX path in split_name -> neither summary nor stdout leaks it
    manifest_fail = json.loads(json.dumps(manifest))
    manifest_fail["split_name"] = f'split (source="{spaced_posix}")'
    manifest_fail["exporters_not_yet_covered"] = []
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest_fail), encoding="utf-8")
    summ_fail = tmp_path / "spaced_fail.json"
    rc_fail = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_fail)])
    out_fail = capsys.readouterr().out
    assert rc_fail == 1
    raw_fail = summ_fail.read_text(encoding="utf-8")
    assert "QA_MARKER" not in raw_fail
    assert "CAD Projects" not in raw_fail
    assert "QA_MARKER" not in out_fail
    assert "CAD Projects" not in out_fail
    assert json.loads(raw_fail)["split_name"] == "private_holdout"


def test_run_holdout_slash_allowlist_redacts_relative_spaced_step_paths_in_summary_and_stdout(
    tmp_path: Path, capsys
):
    """Any slash-containing label outside the strict allowlist (e.g. relative spaced STEP path) must be redacted in both completed/failed summaries and stdout."""
    import shutil

    repo_root = Path(__file__).resolve().parents[1]
    bench_root = repo_root / "benchmarks"
    b01_dir = bench_root / "holes" / "B01_single_through_hole"
    adv02_dir = bench_root / "adversarial" / "ADV02_hole_shift_0p1mm"
    adv03_dir = bench_root / "adversarial" / "ADV03_hole_shift_1p0mm"

    hdir = tmp_path / "synthetic_rel_spaced"
    std_dir = hdir / "holes" / "B01_single_through_hole"
    std_dir.mkdir(parents=True)
    for fn in ("B01_single_through_hole.step", "specification.json", "ground_truth.json"):
        shutil.copy2(b01_dir / fn, std_dir / fn)

    rel_spaced = "/".join(["CAD Projects", "QA_MARKER-1", "part 001.step"])
    exp_1 = f'FreeCAD (source="{rel_spaced}") AP242'
    exp_2 = f'build123d (src="{rel_spaced}")'

    adv_entries = []
    for cid, src_dir, exp_label in (
        ("REL_ADV1", adv02_dir, exp_1),
        ("REL_ADV2", adv03_dir, exp_2),
    ):
        src_meta = json.loads((src_dir / "case_meta.json").read_text(encoding="utf-8"))
        dst_dir = hdir / "adversarial" / cid
        dst_dir.mkdir(parents=True)
        step_name = f"{cid}.step"
        shutil.copy2(src_dir / src_meta["candidate_step"], dst_dir / step_name)
        meta_obj = {
            "case_id": cid,
            "expected_is_error": True,
            "error_category": "hole_position_error",
            "exporter": exp_label,
            "candidate_step": step_name,
            "reference_step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
            "tolerance_tier": "standard",
        }
        meta_path = dst_dir / "case_meta.json"
        meta_path.write_text(json.dumps(meta_obj), encoding="utf-8")
        adv_entries.append(
            {
                "case_id": cid,
                "expected_is_error": True,
                "step_relpath": f"adversarial/{cid}/{step_name}",
                "step_sha256": hashlib.sha256((dst_dir / step_name).read_bytes()).hexdigest(),
                "meta_sha256": hashlib.sha256(meta_path.read_bytes()).hexdigest(),
            }
        )

    manifest = {
        "protocol_version": "0.2.0",
        "split_name": "synthetic_rel_spaced",
        "exporters_covered": ["SOLIDWORKS 2026 (Parasolid)", "ACIS/ASM"],
        "exporters_not_yet_covered": ["ACIS / ASM", "CGM"],
        "counts": {
            "standard_parts_count": 1,
            "adversarial_and_paired_count": 2,
            "positive_error_count": 2,
            "negative_equivalent_count": 0,
        },
        "standard_parts": [
            {
                "part_id": "B01_single_through_hole",
                "step_relpath": "holes/B01_single_through_hole/B01_single_through_hole.step",
                "step_sha256": hashlib.sha256((std_dir / "B01_single_through_hole.step").read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256((std_dir / "specification.json").read_bytes()).hexdigest(),
                "ground_truth_sha256": hashlib.sha256((std_dir / "ground_truth.json").read_bytes()).hexdigest(),
            }
        ],
        "adversarial_cases": adv_entries,
    }
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    # 1. Completed (exit 0) path
    summ_ok = tmp_path / "rel_ok.json"
    with patch("brep_witness_bench.adapters.step_witness_adapter.resolve_cadparts_bin", return_value=None):
        rc_ok = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_ok)])
    out_ok = capsys.readouterr().out
    assert rc_ok == 0
    raw_ok = summ_ok.read_text(encoding="utf-8")
    for leak_tok in ("QA_MARKER", "CAD Projects", "part 001.step"):
        assert leak_tok not in raw_ok
        assert leak_tok not in out_ok
    data_ok = json.loads(raw_ok)
    assert data_ok["status"] == "completed"
    assert len(data_ok["step_schema_notices"]) == 1
    assert "[redacted]" in data_ok["step_schema_notices"][0]
    assert data_ok["by_exporter"]["[redacted]"]["tp"] == 2
    assert data_ok["by_exporter"]["[redacted]"]["total"] == 2
    assert data_ok["holdout_integrity"]["exporters_covered"] == ["SOLIDWORKS 2026 (Parasolid)", "ACIS/ASM"]
    assert data_ok["holdout_integrity"]["exporters_not_yet_covered"] == ["ACIS / ASM", "CGM"]

    # 2. Failure (integrity_failed) path with relative spaced STEP path in split_name -> neither summary nor stdout leaks it
    manifest_fail = json.loads(json.dumps(manifest))
    manifest_fail["split_name"] = f'split (source="{rel_spaced}")'
    manifest_fail["exporters_not_yet_covered"] = []
    (hdir / "holdout_manifest.json").write_text(json.dumps(manifest_fail), encoding="utf-8")
    summ_fail = tmp_path / "rel_fail.json"
    rc_fail = cli.main(["run-holdout", "--holdout-dir", str(hdir), "--summary-output", str(summ_fail)])
    out_fail = capsys.readouterr().out
    assert rc_fail == 1
    raw_fail = summ_fail.read_text(encoding="utf-8")
    for leak_tok in ("QA_MARKER", "CAD Projects", "part 001.step"):
        assert leak_tok not in raw_fail
        assert leak_tok not in out_fail
    assert json.loads(raw_fail)["split_name"] == "private_holdout"





