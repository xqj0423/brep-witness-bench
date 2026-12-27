"""End-to-end input gates; no cadparts installation or network is required."""

import hashlib
import json
import shutil
import sys
from collections import Counter
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest

from brep_witness_bench import baselines
from brep_witness_bench.adapters import step_witness_adapter as adapter
from brep_witness_bench.cli import main as cli_main
from brep_witness_bench.runner import verify_dataset_integrity
from brep_witness_bench.scoring_inputs import ScoringInputError, verify_scoring_sidecars


BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
NAME = "step_witness_chamfer.json"
REL = "fillets/C05_asymmetric_chamfer/" + NAME
DIGEST = "ff85f79ba1ff17b6947429abd1ab861de2df7ff73727b4a5091fda692378315f"
ADV = "ADV09_chamfer_direction_wrong"


@pytest.fixture(scope="module")
def public_tree(tmp_path_factory):
    # Never modify the checkout. One independent copy per pytest worker.
    dest = tmp_path_factory.mktemp("scoring-inputs") / "benchmarks"
    shutil.copytree(
        BENCH, dest, ignore=shutil.ignore_patterns("*.sldprt", "*.sldasm", "*.bmp")
    )
    return dest


def golden(root):
    raw = (root / REL).read_bytes().replace(b"\r\n", b"\n")
    assert b"\r" not in raw and raw.endswith(b"\n")
    assert (len(raw), raw.count(b"\n")) == (197, 11)
    assert hashlib.sha256(raw).hexdigest() == DIGEST
    return raw


def swap(raw):
    old_y, old_z = b'"d_y_mm": 8', b'"d_z_mm": 4'
    assert raw.count(old_y) == raw.count(old_z) == 1
    changed = raw.replace(old_y, b'"d_y_mm": 4').replace(old_z, b'"d_z_mm": 8')
    shape = json.loads(changed)["chamfer"]
    assert (shape["d_y_mm"], shape["d_z_mm"]) == (4, 8)
    assert len(changed) == len(raw)
    return changed


@contextmanager
def temporarily(path, contents):
    """Change one path inside a test copy; restore its original bytes on exit."""
    original = path.read_bytes() if path.exists() else None
    try:
        if contents is None:
            path.unlink()
        else:
            path.write_bytes(contents)
        yield
    finally:
        if path.is_symlink():
            path.unlink()
        if original is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)


def test_positive_control_and_original_manifest_counts(public_tree):
    expected = golden(public_tree)
    assert verify_scoring_sidecars(public_tree) == {REL: expected}
    checked = verify_dataset_integrity(public_tree)
    assert checked["ok"] is True, checked["errors"]
    assert checked["checked_hashes"] == 159
    assert checked["checked_three_source_parts"] == 30


def test_lf_and_crlf_are_the_same_pinned_bytes(public_tree):
    lf = golden(public_tree)
    crlf = lf.replace(b"\n", b"\r\n")
    assert len(crlf) == 208
    for representation in (lf, crlf):
        with temporarily(public_tree / REL, representation):
            snapshot = verify_scoring_sidecars(public_tree, strict=True)
            assert snapshot == {REL: lf}
            assert type(snapshot[REL]) is bytes
            with temporarily(public_tree / REL, swap(lf)):
                assert snapshot[REL] == lf
                with pytest.raises(ScoringInputError):
                    verify_scoring_sidecars(public_tree)


@pytest.mark.parametrize("variant", ["no-final-lf", "extra-lf", "lone-cr", "bom", "duplicate-key"])
def test_no_other_text_or_json_normalization(public_tree, variant):
    lf = golden(public_tree)
    if variant == "no-final-lf":
        changed = lf[:-1]
    elif variant == "extra-lf":
        changed = lf + b"\n"
    elif variant == "lone-cr":
        changed = lf.replace(b"\n", b"\r")
    elif variant == "bom":
        changed = b"\xef\xbb\xbf" + lf
    else:
        changed = lf.replace(b'"d_y_mm": 8,', b'"d_y_mm": 8, "d_y_mm": 8,')
        # Same ordinary json.loads value is not permission to score changed bytes.
        assert json.loads(changed) == json.loads(lf)
    assert changed != lf
    with temporarily(public_tree / REL, changed), pytest.raises(ScoringInputError):
        verify_scoring_sidecars(public_tree)


def test_matching_bytes_at_a_symlink_are_not_a_regular_scoring_input(public_tree):
    side = public_tree / REL
    other = side.with_name("test-only-nominal-drawing.txt")
    with temporarily(other, golden(public_tree)), temporarily(side, None):
        try:
            side.symlink_to(other.name)
        except (NotImplementedError, PermissionError):
            pytest.skip("file symlinks unavailable for this test account")
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                pytest.skip("Windows file symlink privilege unavailable")
            raise
        with pytest.raises(ScoringInputError):
            verify_scoring_sidecars(public_tree)


def reject_grading(*args, **kwargs):
    pytest.fail("an invalid dataset reached scoring")


def invoke_baselines(entry, tree, destination, monkeypatch):
    args = [
        "--benchmarks-dir", str(tree),
        "--step-witness-schema", "both",
        "--cadparts-bin", "not-a-real-cadparts",
        "--output", str(destination),
    ]
    if entry == "console":
        return cli_main(["baselines", *args])
    monkeypatch.setattr(sys, "argv", ["brep_witness_bench.baselines", *args])
    return baselines.main()


@pytest.mark.parametrize("damage", ["swapped", "missing", "extra", "unbound", "legacy-spec"])
def test_public_commands_and_direct_adapter_stop_before_grading(
    public_tree, tmp_path, monkeypatch, damage
):
    side = public_tree / REL
    original = golden(public_tree)
    monkeypatch.setattr(baselines, "run_naive_baselines", reject_grading)
    monkeypatch.setattr(adapter, "resolve_cadparts_bin", lambda *a: "not-a-real-cadparts")
    monkeypatch.setattr(adapter, "_detect_cadparts_version", lambda *a: "0.2.0")
    monkeypatch.setattr(adapter, "_run_verify_batch_cli", reject_grading)

    with ExitStack() as edits:
        if damage == "swapped":
            edits.enter_context(temporarily(side, swap(original)))
        elif damage == "missing":
            edits.enter_context(temporarily(side, None))
        elif damage == "extra":
            edits.enter_context(temporarily(public_tree / "primitives/A01_rect_block" / NAME, original))
        elif damage == "unbound":
            edits.enter_context(temporarily(side, None))
            edits.enter_context(temporarily(public_tree / "adversarial" / ADV / NAME, original))
        else:
            # Positive sidecar integrity alone does not replace the historical gate.
            spec = side.with_name("specification.json")
            edits.enter_context(temporarily(spec, b" " + spec.read_bytes()))
            assert verify_scoring_sidecars(public_tree) == {REL: original}

        if damage != "legacy-spec":
            with pytest.raises(ScoringInputError):
                verify_scoring_sidecars(public_tree)
        report = verify_dataset_integrity(public_tree)
        assert report["ok"] is False and report["errors"]
        assert cli_main(["verify-dataset", "--benchmarks-dir", str(public_tree), "--json"]) != 0

        for entry in ("console", "module"):
            out = tmp_path / (entry + ".json")
            assert invoke_baselines(entry, public_tree, out, monkeypatch) != 0
            assert not out.exists()
            if damage == "swapped":
                previous = b'{"previous_verified_run":true}\n'
                out.write_bytes(previous)
                assert invoke_baselines(entry, public_tree, out, monkeypatch) != 0
                assert out.read_bytes() == previous

        for version in (1, 2):
            failed = adapter.run_step_witness_adapter(
                public_tree, cadparts_bin="not-a-real-cadparts",
                schema_version=version, include_holes_only=version == 2,
            )
            assert failed.get("integrity_failed") is True and failed.get("error")
            assert not ({"records", "in_scope_metrics", "scored_in_scope_cases"} & failed.keys())


def test_unmanifested_root_accepts_no_sidecar_at_all(tmp_path, public_tree):
    assert verify_scoring_sidecars(tmp_path, strict=False) == {}
    side = tmp_path / REL
    side.parent.mkdir(parents=True)
    side.write_bytes(golden(public_tree))
    with pytest.raises(ScoringInputError):
        verify_scoring_sidecars(tmp_path, strict=False)


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_direct_subset_without_sidecars_still_runs(tmp_path, public_tree, monkeypatch, version):
    # Rehouse one real hole-free reference/candidate under neutral test names.
    ref = tmp_path / "references" / "drawing"
    case = tmp_path / "adversarial" / "generic-case"
    ref.mkdir(parents=True)
    case.mkdir(parents=True)
    src_ref = (public_tree / REL).parent
    src_case = public_tree / "adversarial" / ADV
    shutil.copyfile(src_ref / "specification.json", ref / "specification.json")
    shutil.copyfile(src_ref / "C05_asymmetric_chamfer.step", ref / "drawing.step")
    shutil.copyfile(src_case / (ADV + ".step"), case / "candidate.step")
    meta = json.loads((src_case / "case_meta.json").read_text(encoding="utf-8"))
    meta.update(case_id="generic-case", candidate_step="candidate.step",
                reference_step_relpath="references/drawing/drawing.step")
    (case / "case_meta.json").write_text(json.dumps(meta), encoding="utf-8")

    assert verify_scoring_sidecars(tmp_path, strict=False) == {}
    monkeypatch.setattr(adapter, "resolve_cadparts_bin", lambda *a: "test-only")
    monkeypatch.setattr(adapter, "_detect_cadparts_version", lambda *a: "0.2.0")

    def only_empty_batch(exe, items):
        assert not items, "no drawing or holes means the usual hole-free prefilter"
        return {}, 0.0, None

    monkeypatch.setattr(adapter, "_run_verify_batch_cli", only_empty_batch)
    result = adapter.run_step_witness_adapter(
        tmp_path, cadparts_bin="test-only", schema_version=version, include_holes_only=version == 2
    )
    assert not result.get("error")
    assert result["adapter_prefiltered_cases"] == 1
    assert result["tool_executed_cases"] == 0

    # Even SHA-identical bytes cannot enable a drawing on an unbound subset.
    (ref / NAME).write_bytes(golden(public_tree))
    monkeypatch.setattr(adapter, "_run_verify_batch_cli", reject_grading)
    failed = adapter.run_step_witness_adapter(
        tmp_path, cadparts_bin="test-only", schema_version=version, include_holes_only=version == 2
    )
    assert failed.get("integrity_failed") is True and failed.get("error")
    assert "in_scope_metrics" not in failed


def test_volume_and_geometry_use_the_same_verified_snapshot(public_tree, monkeypatch):
    side = public_tree / REL
    nominal = golden(public_tree)
    drawing = json.loads(nominal)
    calls, captured, submitted = [], [], []
    translate = adapter.translate_spec_for_step_witness
    monkeypatch.setattr(adapter, "resolve_cadparts_bin", lambda *a: "test-only")

    def change_after_gate(exe):
        # The direct adapter has sealed its input before starting external work.
        # Replace ONLY the temporary file, before building either arm.
        side.write_bytes(swap(nominal))
        calls.append("version")
        return "0.2.0"

    def observe_translation(*args, **kwargs):
        payload, reason = translate(*args, **kwargs)
        if payload and "chamfer" in payload:
            has_volume = "volume_mm3" in payload
            assert has_volume == ("volume_tolerance_mm3" in payload)
            assert payload["chamfer"] == drawing["chamfer"]
            assert payload["chamfer_tolerance_mm"] == drawing["chamfer_tolerance_mm"]
            captured.append(has_volume)
        return payload, reason

    def stop_at_batch(exe, items):
        submitted.extend(payload for meta, _, payload in items if meta["case_id"] == ADV)
        # This is a translation/input test; do not return invented geometry scores.
        return None, 0.0, "intentional test stop at the batch boundary"

    monkeypatch.setattr(adapter, "_detect_cadparts_version", change_after_gate)
    monkeypatch.setattr(adapter, "translate_spec_for_step_witness", observe_translation)
    monkeypatch.setattr(adapter, "_run_verify_batch_cli", stop_at_batch)
    with temporarily(side, nominal):
        adapter.run_step_witness_adapter(
            public_tree, cadparts_bin="test-only", schema_version=2, include_holes_only=True
        )
        assert calls and side.read_bytes() == swap(nominal)
    counts = Counter(captured)
    assert counts[True] == counts[False] > 0
    assert len(submitted) == 1 and submitted[0]["chamfer"] == drawing["chamfer"]
