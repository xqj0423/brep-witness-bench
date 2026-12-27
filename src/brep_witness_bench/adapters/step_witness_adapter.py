"""Adapter connecting BRep Witness Benchmark to STEP Witness (cadparts-witness).

Invokes the external `cadparts verify-batch` CLI in a single subprocess so STEP Witness
remains completely independent (separate venv, separate kernel wrapper, MIT license).
Supports both:
- `schema_version=1` (legacy unversioned Z-through-bore plate contract, v0.1.x+)
- `schema_version=2` (versioned contract, cadparts-witness >=0.3.0 for current scoring:
  Z-axis holes and opted-in directed exterior chamfers with optional angle checks)

Security & integrity invariants:
- All candidate and reference paths are strictly confined inside `benchmarks_dir` via `resolve_within_root`.
- Temporary batch filenames use safe sequential internal stems (`item_0001`), never unsanitized `case_id`.
- Coaxial stepped segments are split into contiguous axial components (`gap <= 1e-3 mm`) so opposing
  stepped blind holes separated by a thin septum are never merged, and thin floors (`>= 0.10 mm`) are
  never misclassified as through-holes (`boundary_tol = 1e-3 mm`).
- Optional no-volume attribution reruns fail loudly rather than reporting fabricated 0% rates.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

from brep_witness_bench.models import ExpectedHoleSpec, PartSpecification, resolve_within_root

_AXIAL_CONTACT_TOL_MM = 1e-3


def resolve_cadparts_bin(explicit_bin: str | None = None) -> str | None:
    """Resolve the `cadparts` CLI binary.

    When `explicit_bin` is provided, only that exact path is checked (no silent fallback to env/PATH).
    When `explicit_bin` is None, checks `STEP_WITNESS_BIN` and then `PATH`.
    """
    if explicit_bin is not None:
        p = Path(explicit_bin)
        return str(p) if (str(explicit_bin).strip() and p.is_file()) else None
    for cand in (os.environ.get("STEP_WITNESS_BIN"), shutil.which("cadparts")):
        if cand and Path(cand).is_file():
            return str(Path(cand))
    return None


def _detect_cadparts_version(exe: str) -> str | None:
    """Best-effort query of installed `cadparts-witness` version via sibling Python interpreter."""
    exe_p = Path(exe)
    for py_name in ("python.exe", "python3", "python"):
        py_cand = exe_p.parent / py_name
        if py_cand.is_file():
            try:
                p = subprocess.run(
                    [str(py_cand), "-c", "import cadparts; print(cadparts.__version__)"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if p.returncode == 0 and p.stdout.strip():
                    return p.stdout.strip()
            except Exception:
                pass
    return None


def _split_contiguous_axial_components(segs: list[ExpectedHoleSpec]) -> list[list[ExpectedHoleSpec]]:
    """Split coaxial stepped segments into axially contiguous groups (top-down along Z)."""
    ordered = sorted(segs, key=lambda s: -(float(s.center_mm[2]) + float(s.depth_mm or 0.0) / 2.0))
    components: list[list[ExpectedHoleSpec]] = []
    for seg in ordered:
        seg_top = float(seg.center_mm[2]) + float(seg.depth_mm or 0.0) / 2.0
        if not components:
            components.append([seg])
            continue
        prev = components[-1][-1]
        prev_bot = float(prev.center_mm[2]) - float(prev.depth_mm or 0.0) / 2.0
        if abs(prev_bot - seg_top) <= _AXIAL_CONTACT_TOL_MM:
            components[-1].append(seg)
        else:
            components.append([seg])
    return components


def _group_z_holes_v2(spec: PartSpecification) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Translate ExpectedHoleSpec entries into STEP Witness `version: 2` hole objects."""
    if not spec.expected_holes:
        return None, "no_holes_in_reference_spec"

    z_min = float(spec.expected_bbox_mm.min_mm[2]) if spec.expected_bbox_mm else None
    z_max = float(spec.expected_bbox_mm.max_mm[2]) if spec.expected_bbox_mm else None

    for h in spec.expected_holes:
        if abs(h.axis[2]) < 0.999:
            return None, f"reference_hole_axis_not_z:{h.axis}"
        if h.depth_mm is None or h.depth_mm <= 0:
            return None, "missing_reference_hole_depth"

    stepped_by_xy: dict[tuple[float, float], list[ExpectedHoleSpec]] = {}
    standalone: list[ExpectedHoleSpec] = []
    for h in spec.expected_holes:
        kind = h.hole_kind or "through"
        if kind == "stepped_segment":
            key = (round(float(h.center_mm[0]), 4), round(float(h.center_mm[1]), 4))
            stepped_by_xy.setdefault(key, []).append(h)
        elif kind in ("through", "blind"):
            standalone.append(h)
        else:
            return None, f"reference_hole_kind_out_of_scope:{kind}"

    v2_holes: list[dict[str, Any]] = []
    for h in standalone:
        x = round(float(h.center_mm[0]), 6)
        y = round(float(h.center_mm[1]), 6)
        cz = float(h.center_mm[2])
        dep = float(h.depth_mm or 0.0)
        kind = h.hole_kind or "through"
        top_z = cz + dep / 2.0
        bot_z = cz - dep / 2.0
        if kind == "through":
            opening = "+Z"
            z_open = top_z
            is_through = True
        else:
            if z_min is not None and z_max is not None:
                opens_top = abs(top_z - z_max) <= _AXIAL_CONTACT_TOL_MM
                opens_bot = abs(bot_z - z_min) <= _AXIAL_CONTACT_TOL_MM
                if opens_bot and not opens_top:
                    opening = "-Z"
                    z_open = bot_z
                elif opens_top and not opens_bot:
                    opening = "+Z"
                    z_open = top_z
                elif abs(bot_z - z_min) < abs(top_z - z_max):
                    opening = "-Z"
                    z_open = bot_z
                else:
                    opening = "+Z"
                    z_open = top_z
            else:
                opening = "+Z"
                z_open = top_z
            is_through = False
        v2_holes.append(
            {
                "x": x,
                "y": y,
                "z": round(z_open, 6),
                "type": kind,
                "opening": opening,
                "through": is_through,
                "stages": [{"diameter": round(float(h.diameter_mm), 6), "depth": round(dep, 6)}],
            }
        )

    for _, segs in sorted(stepped_by_xy.items()):
        for comp in _split_contiguous_axial_components(segs):
            top_z = float(comp[0].center_mm[2]) + float(comp[0].depth_mm or 0.0) / 2.0
            bot_z = float(comp[-1].center_mm[2]) - float(comp[-1].depth_mm or 0.0) / 2.0

            if z_min is not None and z_max is not None:
                opens_top = abs(top_z - z_max) <= _AXIAL_CONTACT_TOL_MM
                opens_bot = abs(bot_z - z_min) <= _AXIAL_CONTACT_TOL_MM
                if not opens_top and not opens_bot:
                    return None, "reference_stepped_cavity_not_open_to_z_boundary"
                is_through = opens_top and opens_bot
            else:
                opens_top = True
                opens_bot = True
                is_through = True

            if is_through:
                # For a 2-stage through hole (counterbore), v2 starts from the larger diameter end
                if len(comp) == 2 and comp[-1].diameter_mm > comp[0].diameter_mm + 1e-6:
                    opening = "-Z"
                    ordered = list(reversed(comp))
                    z_open = bot_z
                else:
                    opening = "+Z"
                    ordered = comp
                    z_open = top_z
            elif opens_bot and not opens_top:
                opening = "-Z"
                ordered = list(reversed(comp))
                z_open = bot_z
            else:
                opening = "+Z"
                ordered = comp
                z_open = top_z

            if len(ordered) == 1:
                kind = "through" if is_through else "blind"
            elif len(ordered) == 2 and is_through:
                kind = "counterbore"
            else:
                kind = "stepped"

            v2_holes.append(
                {
                    "x": round(float(ordered[0].center_mm[0]), 6),
                    "y": round(float(ordered[0].center_mm[1]), 6),
                    "z": round(z_open, 6),
                    "type": kind,
                    "opening": opening,
                    "through": is_through,
                    "stages": [
                        {
                            "diameter": round(float(s.diameter_mm), 6),
                            "depth": round(float(s.depth_mm or 0.0), 6),
                        }
                        for s in ordered
                    ],
                }
            )

    return v2_holes, None


class _InvalidReferenceChamfer(ValueError):
    """An explicit drawing sidecar exists but cannot be used safely."""


def _checked_reference_chamfer(value: Any) -> dict[str, Any]:
    """Validate the narrow drawing language; never infer dimensions from the candidate."""
    import math

    if type(value) is not dict or set(value) != {"chamfer", "chamfer_tolerance_mm"}:
        raise _InvalidReferenceChamfer("expected chamfer and chamfer_tolerance_mm")
    drawing = value["chamfer"]
    required = {"edge_start_mm", "edge_end_mm", "y_normal", "z_normal", "d_y_mm", "d_z_mm"}
    angle_fields = {"angle_deg", "angle_tolerance_deg"}
    if type(drawing) is not dict or set(drawing) not in (required, required | angle_fields):
        raise _InvalidReferenceChamfer("invalid external chamfer drawing fields")

    def number(v: Any, field: str, *, positive: bool = False) -> int | float:
        if (type(v) not in (int, float) or abs(v) > 1e15 or not math.isfinite(v)
                or (positive and v <= 0)):
            raise _InvalidReferenceChamfer(f"invalid {field}")
        return v

    def point(field: str) -> list[int | float]:
        p = drawing[field]
        if type(p) is not list or len(p) != 3:
            raise _InvalidReferenceChamfer(f"invalid {field}")
        return [number(item, field) for item in p]

    p0 = point("edge_start_mm")
    p1 = point("edge_end_mm")
    if not p0[0] < p1[0] or p0[1:] != p1[1:]:
        raise _InvalidReferenceChamfer("expected a directed positive-X edge")
    if drawing["y_normal"] not in ("-Y", "+Y") or drawing["z_normal"] not in ("-Z", "+Z"):
        raise _InvalidReferenceChamfer("invalid named support normal")
    angle = {}
    if "angle_deg" in drawing:
        nominal = number(drawing["angle_deg"], "angle_deg", positive=True)
        tolerance = drawing["angle_tolerance_deg"]
        if nominal >= 90:
            raise _InvalidReferenceChamfer("angle_deg must be below 90 degrees")
        if (type(tolerance) not in (int, float) or tolerance <= 0
                or (type(tolerance) is float and not math.isfinite(tolerance))):
            raise _InvalidReferenceChamfer("invalid angle_tolerance_deg")
        angle = {"angle_deg": nominal, "angle_tolerance_deg": tolerance}
    return {
        "chamfer": {
            "edge_start_mm": p0, "edge_end_mm": p1,
            "y_normal": drawing["y_normal"], "z_normal": drawing["z_normal"],
            "d_y_mm": number(drawing["d_y_mm"], "d_y_mm", positive=True),
            "d_z_mm": number(drawing["d_z_mm"], "d_z_mm", positive=True),
            **angle,
        },
        "chamfer_tolerance_mm": number(
            value["chamfer_tolerance_mm"], "chamfer_tolerance_mm", positive=True
        ),
    }


def _prepare_scoring_inputs(root: Path, *, require_public: bool) -> dict[str, bytes]:
    """Preflight before scoring. The returned bytes are outputs of verification, never inputs."""
    import stat

    from brep_witness_bench.runner import (
        EXPECTED_ADVERSARIAL_COUNT,
        EXPECTED_STANDARD_COUNT,
        STANDARD_CATEGORIES,
        verify_dataset_integrity,
    )
    from brep_witness_bench.scoring_inputs import ScoringInputError, verify_scoring_sidecars

    try:
        entry = (root / "dataset_manifest.json").lstat()
    except FileNotFoundError:
        entry = None
    if entry is None:
        if require_public:
            raise ScoringInputError("missing public dataset_manifest.json")
        # A full public checkout cannot become a generic dataset by losing its manifest,
        # even if the drawing was removed too. A small no-sidecar subset stays usable.
        cats = [root / name for name in STANDARD_CATEGORIES]
        public_shape = (
            all(p.is_dir() for p in [*cats, root / "adversarial", root / "agent_tasks"])
            and (
                sum(1 for p in cats for _ in p.glob("*/specification.json")) >= EXPECTED_STANDARD_COUNT
                or sum(1 for p in (root / "adversarial", root / "discrimination")
                       for _ in p.rglob("case_meta.json")) >= EXPECTED_ADVERSARIAL_COUNT
            )
        )
        if public_shape:
            raise ScoringInputError("missing public dataset_manifest.json")
        return verify_scoring_sidecars(root, strict=False)
    if (not stat.S_ISREG(entry.st_mode) or
            getattr(entry, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
        raise ScoringInputError("public dataset_manifest.json is not a regular local file")

    sealed: dict[str, bytes] = {}
    try:
        check = verify_dataset_integrity(root, sealed_scoring_inputs=sealed)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
        raise ScoringInputError(f"unreadable or malformed public dataset: {exc}") from exc
    if check.get("ok") is not True or not sealed:
        raise ScoringInputError(f"public dataset rejected: {check.get('errors', [])[:8]}")
    return sealed


def _adapter_failure(report: dict[str, Any]) -> str | None:
    if report.get("error") or not report.get("available") or "in_scope_metrics" not in report:
        return str(report.get("error") or "STEP Witness did not return scores")
    if report.get("error_cases", 0):
        return f"{report['error_cases']} adapter error case(s)"
    return None


def _read_reference_chamfer(
    reference_spec_path, *, schema_version: int,
    benchmark_root: Path | None = None, sealed_inputs: dict[str, bytes] | None = None,
) -> dict[str, Any] | None:
    """An opt-in belongs ONLY to the reference drawing directory, never the candidate."""
    import stat

    if schema_version != 2 or reference_spec_path.name != "specification.json":
        return None
    sidecar = reference_spec_path.with_name("step_witness_chamfer.json")

    def unique_pairs(entries):
        obj = {}
        for key, item in entries:
            if key in obj:
                raise _InvalidReferenceChamfer("duplicate drawing key")
            obj[key] = item
        return obj

    try:
        limit = 8192
        if sealed_inputs is not None:
            if benchmark_root is None:
                raise _InvalidReferenceChamfer("missing sealed dataset root")
            key = reference_spec_path.relative_to(benchmark_root).with_name(sidecar.name).as_posix()
            if key not in sealed_inputs:
                return None
            raw = sealed_inputs[key]
        else:
            # Standalone drawing-translation helper only; real scorers always pass a snapshot.
            try:
                observed = sidecar.lstat()
            except FileNotFoundError:
                return None
            if (not stat.S_ISREG(observed.st_mode) or
                    getattr(observed, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                raise _InvalidReferenceChamfer("expected a regular local drawing sidecar")
            with sidecar.open("rb") as stream:
                raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise _InvalidReferenceChamfer("drawing sidecar too large")
        return _checked_reference_chamfer(
            json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
        )
    except _InvalidReferenceChamfer:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise _InvalidReferenceChamfer("unreadable or malformed drawing sidecar") from exc


def _translate_reference_pair(
    spec, reference_spec_path, *, schema_version: int, include_holes_only: bool,
    benchmark_root: Path | None = None, sealed_inputs: dict[str, bytes] | None = None,
):
    """Use one read of independent reference evidence for both benchmark arms."""
    drawing = _read_reference_chamfer(
        reference_spec_path, schema_version=schema_version,
        benchmark_root=benchmark_root, sealed_inputs=sealed_inputs,
    )
    primary, reason = translate_spec_for_step_witness(
        spec, schema_version=schema_version, include_volume=True, reference_chamfer=drawing
    )
    no_volume = None
    if primary is not None and schema_version == 2 and include_holes_only:
        no_volume, _ = translate_spec_for_step_witness(
            spec, schema_version=2, include_volume=False, reference_chamfer=drawing
        )
    return primary, reason, no_volume


def translate_spec_for_step_witness(
    spec: PartSpecification,
    *,
    schema_version: int = 1,
    include_volume: bool = True,
    reference_chamfer: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Translate a BRep Witness specification.json into STEP Witness's schema (v1 or v2)."""
    if schema_version not in (1, 2):
        raise ValueError(f"Unsupported STEP Witness schema_version: {schema_version}")

    if include_volume and spec.expected_volume_mm3 is None:
        return None, "missing_expected_volume"

    tol = spec.tolerances

    if schema_version == 1:
        if not spec.expected_holes:
            return None, "no_through_holes_in_reference_spec"
        sw_holes: list[dict[str, float]] = []
        for h in spec.expected_holes:
            if h.hole_kind not in (None, "through"):
                return None, f"reference_hole_kind_out_of_scope:{h.hole_kind}"
            ax = h.axis
            if abs(ax[2]) < 0.999:
                return None, f"reference_hole_axis_not_z:{ax}"
            sw_holes.append(
                {
                    "x": round(float(h.center_mm[0]), 6),
                    "y": round(float(h.center_mm[1]), 6),
                    "diameter": round(float(h.diameter_mm), 6),
                }
            )
        vol_tol = max(tol.volume_abs_mm3, abs(float(spec.expected_volume_mm3 or 0.0)) * tol.volume_rel)
        return (
            {
                "units": "mm",
                "frame": "part-xy",
                "volume_mm3": round(float(spec.expected_volume_mm3 or 0.0), 6),
                "volume_tolerance_mm3": round(float(vol_tol), 6),
                "position_tolerance_mm": round(float(tol.hole_center_mm), 6),
                "diameter_tolerance_mm": round(float(tol.hole_diameter_mm), 6),
                "holes": sw_holes,
            },
            None,
        )

    if reference_chamfer is None:
        v2_holes, skip_reason = _group_z_holes_v2(spec)
        if v2_holes is None:
            return None, skip_reason
        extension = {}
    else:
        extension = _checked_reference_chamfer(reference_chamfer)
        if spec.expected_holes:
            return None, "reference_chamfer_with_holes_out_of_scope"
        v2_holes = []

    payload: dict[str, Any] = {
        "version": 2,
        "units": "mm",
        "frame": "part-xy",
        "position_tolerance_mm": round(float(tol.hole_center_mm), 6),
        "diameter_tolerance_mm": round(float(tol.hole_diameter_mm), 6),
        "depth_tolerance_mm": round(float(tol.hole_depth_mm), 6),
        "angle_tolerance_deg": round(float(tol.hole_axis_deg), 6),
        "holes": v2_holes,
        **extension,
    }
    if include_volume and spec.expected_volume_mm3 is not None:
        vol_tol = max(tol.volume_abs_mm3, abs(spec.expected_volume_mm3) * tol.volume_rel)
        payload["volume_mm3"] = round(float(spec.expected_volume_mm3), 6)
        payload["volume_tolerance_mm3"] = round(float(vol_tol), 6)
    return payload, None


def _run_verify_batch_cli(
    exe: str,
    batch_items: list[tuple[dict[str, Any], Path, dict[str, Any]]],
) -> tuple[dict[str, dict[str, Any]] | None, float, str | None]:
    """Run `cadparts verify-batch` using safe sequential temporary stems mapped back to `case_id`."""
    if not batch_items:
        return {}, 0.0, None

    stem_to_cid: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="bwb_step_witness_") as tmpdir:
        tdir = Path(tmpdir)
        for idx, (meta, cand_step, sw_spec) in enumerate(batch_items, 1):
            safe_stem = f"item_{idx:04d}"
            stem_to_cid[safe_stem] = str(meta["case_id"])
            shutil.copy2(cand_step, tdir / f"{safe_stem}.step")
            (tdir / f"{safe_stem}.json").write_text(json.dumps(sw_spec, indent=2), encoding="utf-8")

        tb0 = time.perf_counter()
        proc = subprocess.run(
            [exe, "verify-batch", str(tdir)],
            capture_output=True,
            text=True,
            check=False,
        )
        elapsed_ms = round((time.perf_counter() - tb0) * 1000.0, 2)
        try:
            batch_raw = json.loads(proc.stdout)
        except Exception as exc:
            return (
                None,
                elapsed_ms,
                f"Failed to parse cadparts verify-batch JSON (exit={proc.returncode}): {exc}; stderr={proc.stderr[:400]}",
            )

    by_stem_safe: dict[str, dict[str, Any]] = {}
    raw_results = batch_raw.get("results", batch_raw.get("items", batch_raw.get("files", {})))
    if isinstance(raw_results, dict):
        by_stem_safe = {str(k): v for k, v in raw_results.items() if isinstance(v, dict)}
    elif isinstance(raw_results, list):
        for item in raw_results:
            stem = item.get("stem") or item.get("name") or Path(item.get("step", item.get("file", ""))).stem
            if stem:
                by_stem_safe[stem] = item

    by_cid: dict[str, dict[str, Any]] = {}
    for safe_stem, cid in stem_to_cid.items():
        if safe_stem in by_stem_safe:
            by_cid[cid] = by_stem_safe[safe_stem]
    return by_cid, elapsed_ms, None


def _classify_sw_status(sw_st: str, expected_err: bool) -> str:
    if sw_st == "unsupported":
        return "TOOL_UNSUPPORTED"
    if sw_st == "error":
        return "ERROR"
    if sw_st == "fail":
        return "TP" if expected_err else "FP"
    if sw_st == "pass":
        return "FN" if expected_err else "TN"
    return "ERROR"


def run_step_witness_adapter(
    benchmarks_dir: Path | str,
    cadparts_bin: str | None = None,
    *,
    schema_version: int = 1,
    include_holes_only: bool = False,
) -> dict[str, Any]:
    """Run STEP Witness (`cadparts verify-batch`) across all adversarial/discrimination/equivalent pairs."""
    from brep_witness_bench.scoring_inputs import ScoringInputError

    try:
        root = Path(benchmarks_dir).resolve()
        sealed = _prepare_scoring_inputs(root, require_public=False)
    except (OSError, RuntimeError, ScoringInputError) as exc:
        return {
            "tool": "STEP Witness", "schema_version": schema_version, "available": False,
            "integrity_failed": True, "error": f"dataset integrity: {exc}",
        }
    return _run_sealed_step_witness_adapter(
        root, sealed, cadparts_bin=cadparts_bin, schema_version=schema_version,
        include_holes_only=include_holes_only,
    )


def _run_sealed_step_witness_adapter(
    benchmarks_dir: Path, sealed_inputs: dict[str, bytes], *, cadparts_bin: str | None,
    schema_version: int, include_holes_only: bool = False,
) -> dict[str, Any]:
    """Score only with the in-memory result of this invocation's integrity preflight."""
    root = benchmarks_dir
    t0 = time.perf_counter()
    tool_label = (
        f"STEP Witness (cadparts-witness schema v{schema_version})"
        if schema_version == 2
        else "STEP Witness (cadparts-witness)"
    )
    exe = resolve_cadparts_bin(cadparts_bin)
    if exe is None:
        return {
            "tool": tool_label,
            "schema_version": schema_version,
            "available": False,
            "error": "cadparts executable not found; pass --cadparts-bin or set STEP_WITNESS_BIN.",
        }

    detected_version = _detect_cadparts_version(exe)
    manifest_paths = sorted(
        list((root / "adversarial").rglob("case_meta.json"))
        + list((root / "discrimination").rglob("case_meta.json"))
    )

    records: list[dict[str, Any]] = []
    batch_items: list[tuple[dict[str, Any], Path, dict[str, Any]]] = []
    batch_items_no_vol: list[tuple[dict[str, Any], Path, dict[str, Any]]] = []
    prefilter_reasons: Counter[str] = Counter()

    for mp in manifest_paths:
        meta = json.loads(mp.read_text(encoding="utf-8"))
        case_id = str(meta["case_id"])
        expected_err = bool(meta["expected_is_error"])

        # Strict root confinement for candidate_step and reference_step_relpath
        cand_rel_to_parent = meta.get("candidate_step")
        cand_step, cand_err = resolve_within_root(mp.parent, cand_rel_to_parent, allow_benchmarks_prefix=False)
        if cand_err is None and cand_step is not None:
            try:
                cand_step.relative_to(root)
            except ValueError:
                cand_err = f"candidate_escapes_root:{cand_rel_to_parent}"

        ref_step, ref_err = resolve_within_root(root, meta.get("reference_step_relpath"), allow_benchmarks_prefix=True)
        ref_spec_path = (ref_step.parent / "specification.json").resolve(strict=False) if ref_step is not None else None
        if ref_err is None and ref_spec_path is not None:
            try:
                ref_spec_path.relative_to(root)
            except ValueError:
                ref_err = f"ref_spec_escapes_root:{meta.get('reference_step_relpath')}"

        if cand_err or ref_err or cand_step is None or not cand_step.is_file() or ref_spec_path is None or not ref_spec_path.is_file():
            records.append(
                {
                    "case_id": case_id,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "stage": "path_validation",
                    "step_witness_status": "error",
                    "outcome": "ERROR",
                    "detail": cand_err or ref_err or "missing_candidate_or_reference_spec",
                }
            )
            continue

        spec = PartSpecification.model_validate(json.loads(ref_spec_path.read_text(encoding="utf-8")))
        try:
            sw_spec, skip_reason, nv_spec = _translate_reference_pair(
                spec, ref_spec_path, schema_version=schema_version,
                include_holes_only=include_holes_only, benchmark_root=root, sealed_inputs=sealed_inputs,
            )
        except _InvalidReferenceChamfer as exc:
            # No scores or prefiltered record may escape after a reference integrity error.
            return {
                "tool": tool_label, "schema_version": schema_version, "available": False,
                "integrity_failed": True, "error": f"invalid_reference_chamfer: {exc}",
            }
        if sw_spec is None:
            prefilter_reasons[str(skip_reason)] += 1
            records.append(
                {
                    "case_id": case_id,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "stage": "adapter_prefiltered",
                    "step_witness_status": "not_run",
                    "outcome": "ADAPTER_PREFILTERED",
                    "detail": skip_reason,
                }
            )
        else:
            batch_items.append((meta, cand_step, sw_spec))
            if nv_spec is not None:
                batch_items_no_vol.append((meta, cand_step, nv_spec))

    by_stem, batch_elapsed_ms, err_msg = _run_verify_batch_cli(exe, batch_items)
    if err_msg is not None or by_stem is None:
        return {
            "tool": tool_label,
            "schema_version": schema_version,
            "cadparts_version": detected_version,
            "available": True,
            "error": err_msg or "unknown verify-batch error",
        }

    by_stem_no_vol: dict[str, dict[str, Any]] | None = None
    holes_only_elapsed_ms: float | None = None
    holes_only_err: str | None = None
    if schema_version == 2 and include_holes_only:
        by_stem_no_vol, holes_only_elapsed_ms, holes_only_err = _run_verify_batch_cli(exe, batch_items_no_vol)

    attribution: Counter[str] = Counter()
    for meta, _, _ in batch_items:
        cid = str(meta["case_id"])
        expected_err = bool(meta["expected_is_error"])
        res = by_stem.get(cid)
        if res is None:
            records.append(
                {
                    "case_id": cid,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "stage": "tool_executed",
                    "step_witness_status": "error",
                    "outcome": "ERROR",
                    "detail": "stem missing from verify-batch output",
                }
            )
            continue
        sw_st = str(res.get("status", "error")).lower()
        outcome = _classify_sw_status(sw_st, expected_err)
        rec: dict[str, Any] = {
            "case_id": cid,
            "error_category": meta["error_category"],
            "expected_is_error": expected_err,
            "stage": "tool_executed",
            "step_witness_status": sw_st,
            "outcome": outcome,
            "detail": res.get("summary") or res.get("reason") or res.get("error") or "",
        }
        if schema_version == 2 and include_holes_only and holes_only_err is None and by_stem_no_vol is not None:
            nv_item = by_stem_no_vol.get(cid)
            if nv_item is None:
                rec["holes_only_outcome"] = "ERROR"
            else:
                nv_st = str(nv_item.get("status", "error")).lower()
                nv_out = _classify_sw_status(nv_st, expected_err)
                rec["holes_only_outcome"] = nv_out
                if outcome == "TP":
                    issue_kinds = {str(i.get("kind", "")) for i in res.get("issues", []) if isinstance(i, dict)}
                    vol_hit = "volume" in issue_kinds
                    hole_hit = nv_out == "TP"
                    if vol_hit and hole_hit:
                        attribution["both"] += 1
                    elif vol_hit:
                        attribution["volume_only"] += 1
                    elif hole_hit:
                        attribution["holes_only"] += 1
                    else:
                        attribution["other"] += 1
        records.append(rec)

    records.sort(key=lambda r: r["case_id"])
    tp = sum(1 for r in records if r["outcome"] == "TP")
    fp = sum(1 for r in records if r["outcome"] == "FP")
    tn = sum(1 for r in records if r["outcome"] == "TN")
    fn = sum(1 for r in records if r["outcome"] == "FN")
    prefiltered = sum(1 for r in records if r["outcome"] == "ADAPTER_PREFILTERED")
    tool_unsup = sum(1 for r in records if r["outcome"] == "TOOL_UNSUPPORTED")
    errs = sum(1 for r in records if r["outcome"] == "ERROR")
    tool_executed = len(batch_items)
    scored = tp + fp + tn + fn
    total = len(records)
    total_pos = sum(1 for r in records if r["expected_is_error"])

    prec = tp / (tp + fp) if (tp + fp) > 0 else None
    rec_in_scope = tp / (tp + fn) if (tp + fn) > 0 else None
    f1_in_scope = (
        2.0 * prec * rec_in_scope / (prec + rec_in_scope)
        if (prec is not None and rec_in_scope is not None and (prec + rec_in_scope) > 0)
        else None
    )
    overall_recall_all_errors = tp / total_pos if total_pos > 0 else None

    result: dict[str, Any] = {
        "tool": tool_label,
        "schema_version": schema_version,
        "cadparts_version": detected_version,
        "available": True,
        "batch_elapsed_ms": batch_elapsed_ms,
        "batch_elapsed_note": "Primary verify-batch pass only (excludes optional holes_only rerun).",
        "total_elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "total_cases": total,
        "adapter_prefiltered_cases": prefiltered,
        "adapter_prefilter_breakdown": dict(sorted(prefilter_reasons.items())),
        "tool_executed_cases": tool_executed,
        "tool_unsupported_cases": tool_unsup,
        "error_cases": errs,
        "scored_in_scope_cases": scored,
        "scored_coverage_ratio": round(scored / total, 4) if total else 0.0,
        "in_scope_metrics": {
            "tp": tp,
            "fp": fp,
            "tn": tn,
            "fn": fn,
            "precision": round(prec, 4) if prec is not None else None,
            "recall": round(rec_in_scope, 4) if rec_in_scope is not None else None,
            "f1_score": round(f1_in_scope, 4) if f1_in_scope is not None else None,
        },
        "full_suite_error_detection_rate": round(overall_recall_all_errors, 4)
        if overall_recall_all_errors is not None
        else None,
        "records": records,
    }
    if schema_version == 2 and include_holes_only:
        if holes_only_err is not None or by_stem_no_vol is None:
            result["holes_only_attribution"] = {
                "status": "error",
                "error": holes_only_err or "no_volume verify-batch failed",
                "rerun_elapsed_ms": holes_only_elapsed_ms,
                "no_volume_metrics": None,
                "no_volume_full_error_detection_rate": None,
                "tp_detected_by": None,
            }
            result["error"] = f"holes_only rerun failed: {holes_only_err}"
        else:
            nv_tp = sum(1 for r in records if r.get("holes_only_outcome") == "TP")
            nv_fp = sum(1 for r in records if r.get("holes_only_outcome") == "FP")
            nv_tn = sum(1 for r in records if r.get("holes_only_outcome") == "TN")
            nv_fn = sum(1 for r in records if r.get("holes_only_outcome") == "FN")
            nv_err_cnt = sum(1 for r in records if r.get("holes_only_outcome") == "ERROR")
            result["holes_only_attribution"] = {
                "status": "error" if nv_err_cnt > 0 else "ok",
                "rerun_elapsed_ms": holes_only_elapsed_ms,
                "no_volume_metrics": {"tp": nv_tp, "fp": nv_fp, "tn": nv_tn, "fn": nv_fn, "error": nv_err_cnt},
                "no_volume_full_error_detection_rate": round(nv_tp / total_pos, 4) if (total_pos and nv_err_cnt == 0) else None,
                "tp_detected_by": dict(sorted(attribution.items())),
            }
            if nv_err_cnt > 0:
                result["error"] = f"holes_only rerun had {nv_err_cnt} error case(s)"
    return result
