"""Adapter connecting BRep Witness Benchmark to STEP Witness (cadparts-witness).

Invokes the external `cadparts verify-batch` CLI in a single subprocess so STEP Witness
remains completely independent (separate venv, separate kernel wrapper, MIT license).
Supports both:
- `schema_version=1` (legacy unversioned Z-through-bore plate contract, v0.1.x+)
- `schema_version=2` (versioned Z-axis hole contract, cadparts-witness >=0.2.0:
  through, flat-bottom blind (+Z/-Z openings), counterbore, and stepped holes)

Explicitly separates adapter pre-filtering (`adapter_prefiltered`) from cases actually
executed by STEP Witness (`tool_executed`, `tool_unsupported`, `scored_in_scope`).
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

from brep_witness_bench.models import ExpectedHoleSpec, PartSpecification


def resolve_cadparts_bin(explicit_bin: str | None = None) -> str | None:
    """Resolve the `cadparts` CLI binary from explicit arg, env var STEP_WITNESS_BIN, or PATH."""
    for cand in (explicit_bin, os.environ.get("STEP_WITNESS_BIN"), shutil.which("cadparts")):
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


def _group_z_holes_v2(spec: PartSpecification) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Translate ExpectedHoleSpec entries into STEP Witness schema_version=2 hole objects."""
    if not spec.expected_holes:
        return None, "no_holes_in_reference_spec"

    z_min = float(spec.expected_bbox_mm.min_mm[2]) if spec.expected_bbox_mm else None
    z_max = float(spec.expected_bbox_mm.max_mm[2]) if spec.expected_bbox_mm else None

    for h in spec.expected_holes:
        if abs(h.axis[2]) < 0.999:
            return None, f"reference_hole_axis_not_z:{h.axis}"
        if h.depth_mm is None or h.depth_mm <= 0:
            return None, "missing_reference_hole_depth"

    # Separate stepped segments (to group coaxially) from standalone through/blind holes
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
        if kind == "through":
            opening = "+Z"
            z_open = cz + dep / 2.0
            is_through = True
        else:
            # Determine +Z vs -Z opening using bounding box when available
            top_z = cz + dep / 2.0
            bot_z = cz - dep / 2.0
            if z_min is not None and z_max is not None and abs(bot_z - z_min) < abs(top_z - z_max):
                opening = "-Z"
                z_open = bot_z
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
        # Order segments top-down (+Z -> -Z)
        segs_top = sorted(segs, key=lambda s: -float(s.center_mm[2]))
        top_z = float(segs_top[0].center_mm[2]) + float(segs_top[0].depth_mm or 0.0) / 2.0
        bot_z = float(segs_top[-1].center_mm[2]) - float(segs_top[-1].depth_mm or 0.0) / 2.0
        is_through = True
        if z_min is not None and z_max is not None:
            is_through = (abs(top_z - z_max) <= 0.2) and (abs(bot_z - z_min) <= 0.2)

        # For a 2-stage through hole (counterbore), v2 starts from the larger diameter end
        opening = "+Z"
        ordered = segs_top
        z_open = top_z
        if len(segs_top) == 2 and is_through and segs_top[-1].diameter_mm > segs_top[0].diameter_mm + 1e-6:
            opening = "-Z"
            ordered = list(reversed(segs_top))
            z_open = bot_z
        elif (not is_through) and z_min is not None and z_max is not None and abs(bot_z - z_min) < abs(top_z - z_max):
            opening = "-Z"
            ordered = list(reversed(segs_top))
            z_open = bot_z

        kind = "counterbore" if (len(ordered) == 2 and is_through) else "stepped"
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


def translate_spec_for_step_witness(
    spec: PartSpecification,
    *,
    schema_version: int = 1,
    include_volume: bool = True,
) -> tuple[dict[str, Any] | None, str | None]:
    """Translate a BRep Witness specification.json into STEP Witness's schema (v1 or v2).

    Pre-filter policy (explicitly documented in README & protocol):
    - `schema_version=1`: dispatches only Z-axis circular through-hole reference designs.
    - `schema_version=2`: dispatches Z-axis through, flat-bottom blind, counterbored, and
      stepped hole reference designs (requires `cadparts-witness >=0.2.0`).
    Out-of-scope reference designs are recorded under `adapter_prefiltered` rather than
    counted as tool refusals.
    """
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

    # schema_version == 2
    v2_holes, skip_reason = _group_z_holes_v2(spec)
    if v2_holes is None:
        return None, skip_reason

    payload: dict[str, Any] = {
        "version": 2,
        "units": "mm",
        "frame": "part-xy",
        "position_tolerance_mm": round(float(tol.hole_center_mm), 6),
        "diameter_tolerance_mm": round(float(tol.hole_diameter_mm), 6),
        "depth_tolerance_mm": round(float(tol.hole_depth_mm), 6),
        "angle_tolerance_deg": round(float(tol.hole_axis_deg), 6),
        "holes": v2_holes,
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
    if not batch_items:
        return {}, 0.0, None

    with tempfile.TemporaryDirectory(prefix="bwb_step_witness_") as tmpdir:
        tdir = Path(tmpdir)
        for meta, cand_step, sw_spec in batch_items:
            cid = meta["case_id"]
            shutil.copy2(cand_step, tdir / f"{cid}.step")
            (tdir / f"{cid}.json").write_text(json.dumps(sw_spec, indent=2), encoding="utf-8")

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

    by_stem: dict[str, dict[str, Any]] = {}
    raw_results = batch_raw.get("results", batch_raw.get("items", batch_raw.get("files", {})))
    if isinstance(raw_results, dict):
        by_stem = {str(k): v for k, v in raw_results.items() if isinstance(v, dict)}
    elif isinstance(raw_results, list):
        for item in raw_results:
            stem = item.get("stem") or item.get("name") or Path(item.get("step", item.get("file", ""))).stem
            if stem:
                by_stem[stem] = item
    return by_stem, elapsed_ms, None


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
    root = Path(benchmarks_dir).resolve()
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
        case_id = meta["case_id"]
        cand_step = mp.parent / meta["candidate_step"]
        ref_spec_path = (root / meta["reference_step_relpath"]).parent / "specification.json"
        spec = PartSpecification.model_validate(json.loads(ref_spec_path.read_text(encoding="utf-8")))
        sw_spec, skip_reason = translate_spec_for_step_witness(
            spec, schema_version=schema_version, include_volume=True
        )
        if sw_spec is None:
            prefilter_reasons[str(skip_reason)] += 1
            records.append(
                {
                    "case_id": case_id,
                    "error_category": meta["error_category"],
                    "expected_is_error": bool(meta["expected_is_error"]),
                    "stage": "adapter_prefiltered",
                    "step_witness_status": "not_run",
                    "outcome": "ADAPTER_PREFILTERED",
                    "detail": skip_reason,
                }
            )
        else:
            batch_items.append((meta, cand_step, sw_spec))
            if schema_version == 2 and include_holes_only:
                nv_spec, _ = translate_spec_for_step_witness(
                    spec, schema_version=2, include_volume=False
                )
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

    by_stem_no_vol: dict[str, dict[str, Any]] = {}
    if schema_version == 2 and include_holes_only and batch_items_no_vol:
        nv_res, _, nv_err = _run_verify_batch_cli(exe, batch_items_no_vol)
        if nv_err is None and nv_res is not None:
            by_stem_no_vol = nv_res

    attribution: Counter[str] = Counter()
    for meta, _, _ in batch_items:
        cid = meta["case_id"]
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
        if schema_version == 2 and include_holes_only and cid in by_stem_no_vol:
            nv_st = str(by_stem_no_vol[cid].get("status", "error")).lower()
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
        nv_tp = sum(1 for r in records if r.get("holes_only_outcome") == "TP")
        nv_fp = sum(1 for r in records if r.get("holes_only_outcome") == "FP")
        nv_tn = sum(1 for r in records if r.get("holes_only_outcome") == "TN")
        nv_fn = sum(1 for r in records if r.get("holes_only_outcome") == "FN")
        result["holes_only_attribution"] = {
            "no_volume_metrics": {"tp": nv_tp, "fp": nv_fp, "tn": nv_tn, "fn": nv_fn},
            "no_volume_full_error_detection_rate": round(nv_tp / total_pos, 4) if total_pos else None,
            "tp_detected_by": dict(sorted(attribution.items())),
        }
    return result
