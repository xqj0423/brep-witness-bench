"""Tests for CLI commands, privacy auditing, and AI CAD Agent evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from brep_witness_bench.agent_eval import evaluate_agent_submission
from brep_witness_bench.cli import main as cli_main
from brep_witness_bench.models import Verdict
from brep_witness_bench.privacy import audit_text_privacy

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"


def test_enum_py310_str_compatibility() -> None:
    """Ensure Verdict and ProvenanceKind behave as string enums on Python 3.10+."""
    from brep_witness_bench.models import ProvenanceKind

    assert isinstance(Verdict.PASS, str)
    assert str(Verdict.PASS) == "PASS"
    assert f"{Verdict.FAIL}" == "FAIL"
    assert str(ProvenanceKind.ANALYTICAL_THEORY) == "analytical_theory"


def test_cli_inspect_and_validate_json(capsys: pytest.CaptureFixture[str]) -> None:
    step = BENCH / "primitives/A01_rect_block/A01_rect_block.step"
    spec = BENCH / "primitives/A01_rect_block/specification.json"
    if not step.is_file():
        pytest.skip("Minimal benchmark not built yet")

    rc = cli_main(["inspect", str(step), "--json"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["solid_count"] == 1
    assert abs(out["volume_mm3"] - 80000.0) < 0.1

    rc2 = cli_main(["validate", str(step), "--spec", str(spec), "--json"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["verdict"] == "PASS"


def test_privacy_audit_detects_local_path(tmp_path: Path) -> None:
    bad = tmp_path / "leak.txt"
    synth_path = "C:" + "\\Users\\" + "someone\\secret.step"
    synth_email = "dev" + chr(64) + "private-corp.org"
    bad.write_text(f"Saved at {synth_path} by {synth_email}", encoding="utf-8")
    res = audit_text_privacy(bad)
    assert res["clean"] is False
    assert "LOCAL_USER_PATH" in res["hits"]
    assert "EMAIL" in res["hits"]

    good = tmp_path / "clean.txt"
    good.write_text("FILE_NAME('A01_rect_block.step', '2026-12-26', (''), (''), '', '', '');", encoding="utf-8")
    res2 = audit_text_privacy(good)
    assert res2["clean"] is True


def test_agent_evaluation_distinguishes_good_vs_bad_candidate() -> None:
    task = BENCH / "agent_tasks/TASK01_mounting_plate_r3_4holes.json"
    good_step = BENCH / "fillets/C02_multi_edge_fillet/C02_multi_edge_fillet.step"
    bad_step = BENCH / "adversarial/ADV05_missing_hole/ADV05_missing_hole.step"
    if not (task.is_file() and good_step.is_file() and bad_step.is_file()):
        pytest.skip("Agent task or STEP artifacts not built yet")

    r_good = evaluate_agent_submission(good_step, task, benchmarks_root=BENCH)
    assert r_good.verdict == Verdict.PASS
    assert r_good.total_score >= 99.0
    assert len(r_good.step_unverifiable_scope) > 0

    r_bad = evaluate_agent_submission(bad_step, task, benchmarks_root=BENCH)
    assert r_bad.verdict == Verdict.FAIL
    assert r_bad.total_score < r_good.total_score
