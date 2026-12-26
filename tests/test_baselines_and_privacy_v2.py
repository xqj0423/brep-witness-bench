"""Tests for P0-06 baselines, STEP Witness spec translation, and P0-03 PNG/HTML privacy auditing."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, PngImagePlugin

from brep_witness_bench.adapters.step_witness_adapter import translate_spec_for_step_witness
from brep_witness_bench.baselines import run_naive_baselines
from brep_witness_bench.cli import main as cli_main
from brep_witness_bench.models import BoundingBoxMm, ExpectedHoleSpec, PartSpecification
from brep_witness_bench.privacy import (
    audit_directory_privacy,
    audit_png_privacy,
    audit_text_privacy,
)
from brep_witness_bench.runner import verify_dataset_integrity

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def test_naive_volume_only_misses_equal_volume_errors() -> None:
    """P0-06 proof: naive volume-only checker misses equal-volume errors that full BRep Witness catches."""
    res = run_naive_baselines(BENCH)
    vol_m = res["naive_volume_only"]["metrics"]
    full_m = res["brep_witness_full"]["metrics"]

    assert vol_m["fn"] >= 10
    assert "F01_wrong_hole_pos" in res["naive_volume_only"]["missed_error_cases"]
    assert "ADV09_chamfer_direction_wrong" in res["naive_volume_only"]["missed_error_cases"]
    assert "ADV16_equal_volume_shape_swap" in res["naive_volume_only"]["missed_error_cases"]

    assert full_m["tp"] == 27
    assert full_m["fp"] == 0
    assert full_m["tn"] == 5
    assert full_m["fn"] == 0
    assert full_m["f1_score"] == 1.0


def test_step_witness_spec_translation_respects_scope() -> None:
    """STEP Witness adapter accepts Z-through-hole plate specs and skips blind or non-Z specs."""
    good = PartSpecification(
        part_id="T_GOOD",
        name="Through plate",
        category="holes",
        test_purpose="test",
        expected_volume_mm3=50000.0,
        expected_bbox_mm=BoundingBoxMm(min_mm=[0, 0, 0], max_mm=[100, 50, 10], size_mm=[100, 50, 10]),
        expected_holes=[
            ExpectedHoleSpec(center_mm=[25.0, 25.0, 5.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=10.0, hole_kind="through")
        ],
    )
    sw_spec, reason = translate_spec_for_step_witness(good)
    assert reason is None
    assert sw_spec is not None
    assert sw_spec["units"] == "mm"
    assert len(sw_spec["holes"]) == 1

    blind = good.model_copy(
        update={
            "expected_holes": [
                ExpectedHoleSpec(center_mm=[25.0, 25.0, 7.0], axis=[0.0, 0.0, 1.0], diameter_mm=10.0, depth_mm=6.0, hole_kind="blind")
            ]
        }
    )
    sw_blind, reason_blind = translate_spec_for_step_witness(blind)
    assert sw_blind is None
    assert reason_blind is not None and "blind" in reason_blind


def test_png_and_html_privacy_auditor_catches_injected_metadata(tmp_path: Path) -> None:
    """P0-03 proof: PNG tEXt chunk leak and HTML path leak are both caught."""
    png_bad = tmp_path / "leak.png"
    im = Image.new("RGB", (16, 16), (100, 120, 140))
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Author", "C:" + "\\Users\\" + "alice\\cad\\secret.step")
    im.save(png_bad, pnginfo=meta)

    r_bad = audit_png_privacy(png_bad)
    assert r_bad["clean"] is False
    assert "LOCAL_USER_PATH" in r_bad["hits"]

    png_clean = tmp_path / "clean.png"
    im.save(png_clean)
    assert audit_png_privacy(png_clean)["clean"] is True

    html_bad = tmp_path / "report.html"
    synth_email = "private" + chr(64) + "corp-domain.org"
    html_bad.write_text(f"<html><body>contact {synth_email}</body></html>", encoding="utf-8")
    r_html = audit_text_privacy(html_bad)
    assert r_html["clean"] is False
    assert "EMAIL" in r_html["hits"]


def test_privacy_nonexistent_dir_fails_closed(tmp_path: Path) -> None:
    """Codex P0 hardening: nonexistent directory MUST NOT return clean=True."""
    res = audit_directory_privacy(tmp_path / "does_not_exist")
    assert res["clean"] is False
    assert res["error"] == "directory_not_found"


def test_baselines_not_verified_never_counted_as_tp(tmp_path: Path) -> None:
    """Codex P1-01 regression: unknown STEP unit in baselines MUST yield NOT_VERIFIED (never TP) and exit non-zero."""
    import json
    import shutil

    # Build minimal isolated benchmark copy with obfuscated SI_UNIT on positive probe
    ref_dir = tmp_path / "primitives" / "A01_rect_block"
    ref_dir.mkdir(parents=True)
    shutil.copy2(BENCH / "primitives/A01_rect_block/A01_rect_block.step", ref_dir / "A01_rect_block.step")
    shutil.copy2(BENCH / "primitives/A01_rect_block/specification.json", ref_dir / "specification.json")

    adv_dir = tmp_path / "adversarial" / "PROBE_UNK_UNIT"
    adv_dir.mkdir(parents=True)
    raw = (BENCH / "primitives/A01_rect_block/A01_rect_block.step").read_text(encoding="latin-1")
    obf = raw.replace("SI_UNIT (", "SI_UNIT /* unit */ (").replace("SI_UNIT(", "SI_UNIT /* unit */ (")
    (adv_dir / "PROBE_UNK_UNIT.step").write_text(obf, encoding="latin-1")
    (adv_dir / "case_meta.json").write_text(
        json.dumps(
            {
                "case_id": "PROBE_UNK_UNIT",
                "name": "Unknown unit probe",
                "suite_group": "adversarial",
                "error_category": "wrong_unit",
                "expected_is_error": True,
                "reference_step_relpath": "primitives/A01_rect_block/A01_rect_block.step",
                "candidate_step": "PROBE_UNK_UNIT.step",
            }
        ),
        encoding="utf-8",
    )

    res = run_naive_baselines(tmp_path)
    full_m = res["brep_witness_full"]["metrics"]
    assert full_m["tp"] == 0
    assert full_m["not_verified"] == 1
    assert res["brep_witness_full"]["records"][0]["outcome"] == "NOT_VERIFIED"

    rc = cli_main(["baselines", "--benchmarks-dir", str(tmp_path), "--output", str(tmp_path / "b.json")])
    assert rc != 0


def test_verify_dataset_catches_missing_and_corrupted_sw_volume(tmp_path: Path) -> None:
    """Codex P1-03 regression: keeping full manifest with only A01 & doubled SW volume MUST fail verify-dataset and run --suite all."""
    import json
    import shutil

    # Copy full manifest + only A01 with doubled solidworks_measured volume
    shutil.copy2(BENCH / "dataset_manifest.json", tmp_path / "dataset_manifest.json")
    a01_dir = tmp_path / "primitives" / "A01_rect_block"
    a01_dir.mkdir(parents=True)
    shutil.copy2(BENCH / "primitives/A01_rect_block/A01_rect_block.step", a01_dir / "A01_rect_block.step")
    shutil.copy2(BENCH / "primitives/A01_rect_block/specification.json", a01_dir / "specification.json")
    gt = json.loads((BENCH / "primitives/A01_rect_block/ground_truth.json").read_text(encoding="utf-8"))
    gt["solidworks_measured"]["volume_mm3"]["value"] *= 2.0
    (a01_dir / "ground_truth.json").write_text(json.dumps(gt, indent=2), encoding="utf-8")

    integ = verify_dataset_integrity(tmp_path)
    assert integ["ok"] is False
    assert any("three_source_vol_conflict_sw:A01_rect_block" in e for e in integ["errors"])
    assert any(e.startswith("missing:") for e in integ["errors"])

    rc = cli_main(["run", "--suite", "all", "--benchmarks-dir", str(tmp_path), "--output", str(tmp_path / "out.json")])
    assert rc != 0


def test_verify_dataset_rejects_empty_manifest_and_schema_tampering(tmp_path: Path) -> None:
    """Codex RC2 P1 counterexample #1: empty `{}` dataset_manifest.json MUST fail verify-dataset with non-zero exit."""
    import json

    (tmp_path / "dataset_manifest.json").write_text("{}", encoding="utf-8")
    integ = verify_dataset_integrity(tmp_path)
    assert integ["ok"] is False
    assert integ["checked_hashes"] == 0
    assert any("invalid_protocol_version" in e for e in integ["errors"])
    assert any("standard_parts_count_mismatch" in e for e in integ["errors"])
    assert any("adversarial_cases_count_mismatch" in e for e in integ["errors"])
    assert any("agent_tasks_count_mismatch" in e for e in integ["errors"])
    assert cli_main(["verify-dataset", "--benchmarks-dir", str(tmp_path)]) != 0

    # Duplicate IDs & label count tampering must also fail
    full_m = json.loads((BENCH / "dataset_manifest.json").read_text(encoding="utf-8"))
    tampered = json.loads(json.dumps(full_m))
    tampered["standard_parts"][1]["part_id"] = tampered["standard_parts"][0]["part_id"]
    tampered["adversarial_cases"][0]["expected_is_error"] = False
    (tmp_path / "dataset_manifest.json").write_text(json.dumps(tampered), encoding="utf-8")
    integ_t = verify_dataset_integrity(tmp_path)
    assert integ_t["ok"] is False
    assert any("duplicate_standard_part_id" in e for e in integ_t["errors"])
    assert any("positive_label_count_mismatch" in e for e in integ_t["errors"])
    assert any("negative_label_count_mismatch" in e for e in integ_t["errors"])


def test_cli_run_rejects_subset_without_manifest_unless_explicit_partial(tmp_path: Path, capsys) -> None:
    """Codex RC2/RC3 P1 counterexample #2: A01-only dir without manifest MUST fail `run --suite all` with integrity_failed unless `--partial` is passed."""
    import json
    import shutil

    a01_dir = tmp_path / "primitives" / "A01_rect_block"
    a01_dir.mkdir(parents=True)
    for fname in ("A01_rect_block.step", "specification.json", "ground_truth.json"):
        shutil.copy2(BENCH / "primitives/A01_rect_block" / fname, a01_dir / fname)

    out_strict = tmp_path / "strict.json"
    rc_strict = cli_main(["run", "--suite", "all", "--benchmarks-dir", str(tmp_path), "--output", str(out_strict)])
    cap_strict = capsys.readouterr()
    assert rc_strict != 0
    assert "[FULL VERIFIED]" not in cap_strict.out
    assert "[INTEGRITY FAILED]" in cap_strict.out
    strict_data = json.loads(out_strict.read_text(encoding="utf-8"))
    assert strict_data["partial_run"] is False
    assert strict_data["run_mode"] == "integrity_failed"
    assert strict_data["dataset_integrity"]["ok"] is False
    assert "missing_dataset_manifest_json" in strict_data["dataset_integrity"]["errors"]

    out_partial = tmp_path / "partial.json"
    rc_partial = cli_main(
        ["run", "--suite", "all", "--partial", "--benchmarks-dir", str(tmp_path), "--output", str(out_partial)]
    )
    cap_partial = capsys.readouterr()
    assert rc_partial == 0
    assert "[PARTIAL RUN]" in cap_partial.out
    partial_data = json.loads(out_partial.read_text(encoding="utf-8"))
    assert partial_data["partial_run"] is True
    assert partial_data["run_mode"] == "partial"
    assert partial_data["dataset_integrity"]["status"] == "SKIPPED_PARTIAL_RUN"


def test_verify_dataset_blocks_sibling_benchmarks_escape_and_extra_dirs(tmp_path: Path) -> None:
    """Codex RC2 P1 counterexample #3: sibling `benchmarks/` dir MUST NOT satisfy `second/` manifest, and extra dirs MUST fail."""
    import json
    import shutil

    # Place a full copy of benchmarks/ next to a manifest-only sibling `second/`
    sibling_full = tmp_path / "benchmarks"
    shutil.copytree(BENCH, sibling_full, ignore=shutil.ignore_patterns("*.sldprt", "*.sldasm", "*.bmp"))
    assert verify_dataset_integrity(sibling_full)["ok"] is True

    second_dir = tmp_path / "second"
    second_dir.mkdir()
    shutil.copy2(BENCH / "dataset_manifest.json", second_dir / "dataset_manifest.json")

    integ_second = verify_dataset_integrity(second_dir)
    assert integ_second["ok"] is False
    assert integ_second["checked_hashes"] == 0
    assert any(e.startswith("missing:") for e in integ_second["errors"])
    assert cli_main(["verify-dataset", "--benchmarks-dir", str(second_dir)]) != 0

    # Path traversal inside manifest must also be rejected
    trav_manifest = json.loads((BENCH / "dataset_manifest.json").read_text(encoding="utf-8"))
    trav_manifest["standard_parts"][0]["step_relpath"] = "../benchmarks/primitives/A01_rect_block/A01_rect_block.step"
    (second_dir / "dataset_manifest.json").write_text(json.dumps(trav_manifest), encoding="utf-8")
    integ_trav = verify_dataset_integrity(second_dir)
    assert integ_trav["ok"] is False
    assert any("traversal_path_rejected" in e for e in integ_trav["errors"])

    # Extra undocumented directory or task in a full copy MUST fail verify-dataset
    extra_dir = sibling_full / "primitives" / "A99_undocumented_extra"
    extra_dir.mkdir()
    integ_extra = verify_dataset_integrity(sibling_full)
    assert integ_extra["ok"] is False
    assert "extra_undocumented_standard_dir:primitives/A99_undocumented_extra" in integ_extra["errors"]
    extra_dir.rmdir()

    extra_task = sibling_full / "agent_tasks" / "TASK99_extra.json"
    extra_task.write_text("{}", encoding="utf-8")
    integ_extra_t = verify_dataset_integrity(sibling_full)
    assert integ_extra_t["ok"] is False
    assert "extra_undocumented_agent_task:agent_tasks/TASK99_extra.json" in integ_extra_t["errors"]
