"""Adapter connecting BRep Witness Benchmark to STEP Witness (cadparts-witness).

Invokes the external `cadparts verify-batch` CLI in a single subprocess so STEP Witness
remains completely independent (separate venv, separate kernel wrapper, MIT license).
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

from brep_witness_bench.models import PartSpecification


def resolve_cadparts_bin(explicit_bin: str | None = None) -> str | None:
    """Resolve the `cadparts` CLI binary from explicit arg, env var STEP_WITNESS_BIN, or PATH."""
    for cand in (explicit_bin, os.environ.get("STEP_WITNESS_BIN"), shutil.which("cadparts")):
        if cand and Path(cand).is_file():
            return str(Path(cand))
    return None


def translate_spec_for_step_witness(spec: PartSpecification) -> tuple[dict[str, Any] | None, str | None]:
    """Translate a BRep Witness specification.json into STEP Witness's schema.

    Pre-filter policy (explicitly documented in README & protocol):
    Only reference designs whose nominal features are Z-axis circular through-holes
    are dispatched to STEP Witness (its documented target scope). Reference designs
    with zero holes, blind holes, stepped bores, or non-Z holes are recorded under
    `adapter_prefiltered` rather than counted as tool refusals.
    """
    if spec.expected_volume_mm3 is None:
        return None, "missing_expected_volume"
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

    tol = spec.tolerances
    vol_tol = max(tol.volume_abs_mm3, abs(spec.expected_volume_mm3) * tol.volume_rel)
    return (
        {
            "units": "mm",
            "frame": "part-xy",
            "volume_mm3": round(float(spec.expected_volume_mm3), 6),
            "volume_tolerance_mm3": round(float(vol_tol), 6),
            "position_tolerance_mm": round(float(tol.hole_center_mm), 6),
            "diameter_tolerance_mm": round(float(tol.hole_diameter_mm), 6),
            "holes": sw_holes,
        },
        None,
    )


def run_step_witness_adapter(
    benchmarks_dir: Path | str,
    cadparts_bin: str | None = None,
) -> dict[str, Any]:
    """Run STEP Witness (`cadparts verify-batch`) across all adversarial/discrimination/equivalent pairs."""
    t0 = time.perf_counter()
    exe = resolve_cadparts_bin(cadparts_bin)
    if exe is None:
        return {
            "tool": "STEP Witness (cadparts-witness)",
            "available": False,
            "error": "cadparts executable not found; pass --cadparts-bin or set STEP_WITNESS_BIN.",
        }

    root = Path(benchmarks_dir).resolve()
    manifest_paths = sorted(
        list((root / "adversarial").rglob("case_meta.json"))
        + list((root / "discrimination").rglob("case_meta.json"))
    )

    records: list[dict[str, Any]] = []
    batch_items: list[tuple[dict[str, Any], Path, dict[str, Any]]] = []
    prefilter_reasons: Counter[str] = Counter()

    for mp in manifest_paths:
        meta = json.loads(mp.read_text(encoding="utf-8"))
        case_id = meta["case_id"]
        cand_step = mp.parent / meta["candidate_step"]
        ref_spec_path = (root / meta["reference_step_relpath"]).parent / "specification.json"
        spec = PartSpecification.model_validate(json.loads(ref_spec_path.read_text(encoding="utf-8")))
        sw_spec, skip_reason = translate_spec_for_step_witness(spec)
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

    batch_elapsed_ms = 0.0
    batch_raw: dict[str, Any] = {}
    if batch_items:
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
            batch_elapsed_ms = round((time.perf_counter() - tb0) * 1000.0, 2)
            try:
                batch_raw = json.loads(proc.stdout)
            except Exception as exc:
                return {
                    "tool": "STEP Witness (cadparts-witness)",
                    "available": True,
                    "error": f"Failed to parse cadparts verify-batch JSON (exit={proc.returncode}): {exc}; stderr={proc.stderr[:400]}",
                }

        by_stem: dict[str, dict[str, Any]] = {}
        raw_results = batch_raw.get("results", batch_raw.get("items", batch_raw.get("files", {})))
        if isinstance(raw_results, dict):
            by_stem = {str(k): v for k, v in raw_results.items() if isinstance(v, dict)}
        elif isinstance(raw_results, list):
            for item in raw_results:
                stem = item.get("stem") or item.get("name") or Path(item.get("step", item.get("file", ""))).stem
                if stem:
                    by_stem[stem] = item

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
            if sw_st == "unsupported":
                outcome = "TOOL_UNSUPPORTED"
            elif sw_st == "error":
                outcome = "ERROR"
            elif sw_st == "fail":
                outcome = "TP" if expected_err else "FP"
            elif sw_st == "pass":
                outcome = "FN" if expected_err else "TN"
            else:
                outcome = "ERROR"

            records.append(
                {
                    "case_id": cid,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "stage": "tool_executed",
                    "step_witness_status": sw_st,
                    "outcome": outcome,
                    "detail": res.get("summary") or res.get("reason") or res.get("error") or "",
                }
            )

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

    return {
        "tool": "STEP Witness (cadparts-witness)",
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
