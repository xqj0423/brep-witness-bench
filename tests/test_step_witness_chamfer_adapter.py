"""Reference-owned opt-in for hole-free, version-2 directional chamfer drawings."""

import copy
import json
from types import SimpleNamespace

import pytest

from brep_witness_bench.adapters import step_witness_adapter as adapter


def reference(*, holes=()):
    return SimpleNamespace(
        expected_holes=list(holes),
        expected_volume_mm3=68880.0,
        expected_bbox_mm=None,
        tolerances=SimpleNamespace(
            volume_abs_mm3=0.1, volume_rel=1e-6, hole_center_mm=0.01,
            hole_diameter_mm=0.01, hole_depth_mm=0.01, hole_axis_deg=0.1,
        ),
    )


def drawing():
    return {
        "chamfer": {
            "edge_start_mm": [0, 0, 20], "edge_end_mm": [70, 0, 20],
            "y_normal": "-Y", "z_normal": "+Z", "d_y_mm": 8, "d_z_mm": 4,
        },
        "chamfer_tolerance_mm": 0.05,
    }


def reference_path(tmp_path):
    root = tmp_path / "arbitrary-reference-name"
    root.mkdir()
    path = root / "specification.json"
    path.write_text("{}", encoding="utf-8")
    return path


def write_drawing(path, data):
    path.with_name("step_witness_chamfer.json").write_text(json.dumps(data), encoding="utf-8")


def pair(spec, path, version=2, no_volume=True):
    return adapter._translate_reference_pair(
        spec, path, schema_version=version, include_holes_only=no_volume
    )


def test_no_candidate_or_label_can_opt_in(tmp_path):
    ref = reference_path(tmp_path)
    candidate = tmp_path / "ADV09_chamfer_direction_wrong"
    candidate.mkdir()
    write_drawing(candidate / "specification.json", drawing())
    assert pair(reference(), ref) == (None, "no_holes_in_reference_spec", None)

    # Same reference reaches both arms. A misleading/different candidate drawing is irrelevant.
    different = drawing()
    different["chamfer"].update(d_y_mm=4, d_z_mm=8)
    write_drawing(candidate / "specification.json", different)
    write_drawing(ref, drawing())
    with_volume, reason, without_volume = pair(reference(), ref)
    assert reason is None
    for translated in (with_volume, without_volume):
        assert translated["version"] == 2
        assert translated["holes"] == []
        assert translated["chamfer"] == drawing()["chamfer"]
        assert translated["chamfer_tolerance_mm"] == 0.05
    assert with_volume["volume_mm3"] == 68880
    assert "volume_tolerance_mm3" in with_volume
    assert not {"volume_mm3", "volume_tolerance_mm3"} & set(without_volume)
    assert pair(reference(), ref, no_volume=False) == (with_volume, None, None)


def test_v1_ignores_even_a_bad_sidecar(tmp_path):
    ref = reference_path(tmp_path)
    ref.with_name("step_witness_chamfer.json").write_text("broken", encoding="utf-8")
    assert pair(reference(), ref, version=1) == (None, "no_through_holes_in_reference_spec", None)


def test_v2_refuses_unknown_or_unsupported_compound_drawing(tmp_path):
    ref = reference_path(tmp_path)
    write_drawing(ref, drawing())
    mixed = reference(holes=[object()])
    assert pair(mixed, ref) == (None, "reference_chamfer_with_holes_out_of_scope", None)
    combined = drawing() | {"outline": {"type": "circle"}}
    write_drawing(ref, combined)
    with pytest.raises(adapter._InvalidReferenceChamfer):
        pair(reference(), ref)


def test_v2_holes_without_opt_in_follow_existing_translator(tmp_path, monkeypatch):
    ref = reference_path(tmp_path)
    calls = []
    holes = [{"type": "through"}]

    def previous_group(spec):
        calls.append(spec)
        return copy.deepcopy(holes), None

    monkeypatch.setattr(adapter, "_group_z_holes_v2", previous_group)
    original = reference(holes=[object()])
    with_volume, reason, no_volume = pair(original, ref)
    assert reason is None and calls == [original, original]
    for payload in (with_volume, no_volume):
        assert payload["holes"] == holes
        assert "chamfer" not in payload and "chamfer_tolerance_mm" not in payload


@pytest.mark.parametrize("field,value", [
    ("y_normal", "+Z"), ("z_normal", "up"), ("d_y_mm", True), ("d_z_mm", -0.01),
    ("d_z_mm", float("nan")), ("edge_start_mm", [0, False, 20]),
    ("edge_end_mm", [70, 0.01, 20]), ("edge_end_mm", [0, 0, 20]),
    ("edge_start_mm", [0, 0]), ("unknown", 7),
])
def test_malformed_geometry_is_not_an_opt_in(tmp_path, field, value):
    ref = reference_path(tmp_path)
    invalid = drawing()
    invalid["chamfer"][field] = value
    write_drawing(ref, invalid)
    with pytest.raises(adapter._InvalidReferenceChamfer):
        pair(reference(), ref)


@pytest.mark.parametrize("raw", [
    "null", "not JSON", "{}", '{"chamfer":{},"chamfer":{},"chamfer_tolerance_mm":0.05}',
    " " * 8193,
])
def test_invalid_explicit_file_is_not_equivalent_to_no_file(tmp_path, raw):
    ref = reference_path(tmp_path)
    ref.with_name("step_witness_chamfer.json").write_text(raw, encoding="utf-8")
    with pytest.raises(adapter._InvalidReferenceChamfer):
        pair(reference(), ref)


@pytest.mark.parametrize("value", [0, -1, True, "0.05", float("inf")])
def test_invalid_tolerance_is_not_defaulted(tmp_path, value):
    ref = reference_path(tmp_path)
    bad = drawing()
    bad["chamfer_tolerance_mm"] = value
    write_drawing(ref, bad)
    with pytest.raises(adapter._InvalidReferenceChamfer):
        pair(reference(), ref)


def test_reference_angle_survives_both_adapter_arms(tmp_path):
    ref = reference_path(tmp_path)
    data = drawing()
    data["chamfer"].update(angle_deg=27, angle_tolerance_deg=0.5)
    write_drawing(ref, data)
    with_volume, reason, without_volume = pair(reference(), ref)
    assert reason is None
    for translated in (with_volume, without_volume):
        assert translated["chamfer"] == data["chamfer"]
        assert translated["angle_tolerance_deg"] == 0.1
    del data["chamfer"]["angle_tolerance_deg"]
    write_drawing(ref, data)
    with pytest.raises(adapter._InvalidReferenceChamfer):
        pair(reference(), ref)
