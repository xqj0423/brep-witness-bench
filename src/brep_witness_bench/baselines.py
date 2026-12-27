"""P0-06 Baseline evaluators with strict tri-state scoring (PASS / FAIL / NOT_VERIFIED).

NOT_VERIFIED results are NEVER awarded TP or TN; they are tracked separately and
trigger a non-zero exit code in CLI mode.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from brep_witness_bench.adapters.step_witness_adapter import (
    resolve_cadparts_bin,
)
from brep_witness_bench.models import PartSpecification, ToleranceSpec, Verdict, resolve_within_root
from brep_witness_bench.ocp_analyzer import inspect_step_file
from brep_witness_bench.validator import compare_step_files


def _prf(tp: int, fp: int, tn: int, fn: int, not_verified: int = 0) -> dict[str, Any]:
    prec = tp / (tp + fp) if (tp + fp) > 0 else None
    rec = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (
        2.0 * prec * rec / (prec + rec)
        if (prec is not None and rec is not None and (prec + rec) > 0)
        else None
    )
    total = tp + fp + tn + fn + not_verified
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "not_verified": not_verified,
        "scored_coverage_ratio": round((tp + fp + tn + fn) / total, 4) if total else 0.0,
        "precision": round(prec, 4) if prec is not None else None,
        "recall": round(rec, 4) if rec is not None else None,
        "f1_score": round(f1, 4) if f1 is not None else None,
    }


def _classify_tristate(verdict: Verdict, expected_is_error: bool) -> str:
    if verdict == Verdict.NOT_VERIFIED:
        return "NOT_VERIFIED"
    pred_err = verdict == Verdict.FAIL
    if expected_is_error and pred_err:
        return "TP"
    if (not expected_is_error) and pred_err:
        return "FP"
    if (not expected_is_error) and (not pred_err):
        return "TN"
    return "FN"


def run_naive_baselines(benchmarks_dir: Path | str) -> dict[str, Any]:
    """Evaluate Naive Volume-Only, Volume+BBox, and Full BRep Witness with strict tri-state scoring."""
    root = Path(benchmarks_dir).resolve()
    manifest_paths = sorted(
        list((root / "adversarial").rglob("case_meta.json"))
        + list((root / "discrimination").rglob("case_meta.json"))
    )

    vol_records: list[dict[str, Any]] = []
    bbox_vol_records: list[dict[str, Any]] = []
    full_records: list[dict[str, Any]] = []

    t_shared_naive = 0.0
    t_full = 0.0

    for mp in manifest_paths:
        meta = json.loads(mp.read_text(encoding="utf-8"))
        cid = meta["case_id"]
        expected_err = bool(meta["expected_is_error"])

        cand, cand_err = resolve_within_root(mp.parent, meta.get("candidate_step"), allow_benchmarks_prefix=False)
        if cand_err is None and cand is not None:
            try:
                cand.relative_to(root)
            except ValueError:
                cand_err = f"candidate_escapes_root:{meta.get('candidate_step')}"
        ref, ref_err = resolve_within_root(root, meta.get("reference_step_relpath"), allow_benchmarks_prefix=True)

        if cand_err or ref_err or cand is None or ref is None or not cand.is_file() or not ref.is_file():
            vol_records.append(
                {
                    "case_id": cid,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "volume_diff_mm3": None,
                    "verdict": Verdict.NOT_VERIFIED.value,
                    "outcome": "NOT_VERIFIED",
                    "detail": cand_err or ref_err or "missing_step_file",
                }
            )
            bbox_vol_records.append(
                {
                    "case_id": cid,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "volume_diff_mm3": None,
                    "bbox_max_diff_mm": None,
                    "verdict": Verdict.NOT_VERIFIED.value,
                    "outcome": "NOT_VERIFIED",
                    "detail": cand_err or ref_err or "missing_step_file",
                }
            )
            full_records.append(
                {
                    "case_id": cid,
                    "error_category": meta["error_category"],
                    "expected_is_error": expected_err,
                    "verdict": Verdict.NOT_VERIFIED.value,
                    "outcome": "NOT_VERIFIED",
                    "detail": cand_err or ref_err or "missing_step_file",
                }
            )
            continue

        ref_spec_path = (ref.parent / "specification.json").resolve(strict=False)
        tol = (
            PartSpecification.model_validate(json.loads(ref_spec_path.read_text(encoding="utf-8"))).tolerances
            if ref_spec_path.is_file()
            else ToleranceSpec()
        )

        # 1. Shared inspection pass for Naive Volume-Only & Volume+BBox (timing explicitly marked shared)
        tv0 = time.perf_counter()
        ie = inspect_step_file(ref)
        ia = inspect_step_file(cand)
        dv = abs(ia.volume_mm3 - ie.volume_mm3)
        v_tol = max(tol.volume_abs_mm3, abs(ie.volume_mm3) * tol.volume_rel)
        vol_verdict = Verdict.FAIL if dv > v_tol else Verdict.PASS

        b_diffs = [abs(ia.bbox_mm.min_mm[i] - ie.bbox_mm.min_mm[i]) for i in range(3)] + [
            abs(ia.bbox_mm.max_mm[i] - ie.bbox_mm.max_mm[i]) for i in range(3)
        ]
        bbox_verdict = Verdict.FAIL if (dv > v_tol or max(b_diffs) > tol.bbox_mm) else Verdict.PASS
        t_shared_naive += (time.perf_counter() - tv0) * 1000.0

        vol_records.append(
            {
                "case_id": cid,
                "error_category": meta["error_category"],
                "expected_is_error": expected_err,
                "volume_diff_mm3": round(dv, 5),
                "verdict": vol_verdict.value,
                "outcome": _classify_tristate(vol_verdict, expected_err),
            }
        )
        bbox_vol_records.append(
            {
                "case_id": cid,
                "error_category": meta["error_category"],
                "expected_is_error": expected_err,
                "volume_diff_mm3": round(dv, 5),
                "bbox_max_diff_mm": round(max(b_diffs), 5),
                "verdict": bbox_verdict.value,
                "outcome": _classify_tristate(bbox_verdict, expected_err),
            }
        )

        # 2. Full BRep Witness Engine (strict world coordinates, strict tri-state)
        tf0 = time.perf_counter()
        rep = compare_step_files(ref, cand, tolerances=tol, allow_rigid_alignment=False)
        t_full += (time.perf_counter() - tf0) * 1000.0
        full_records.append(
            {
                "case_id": cid,
                "error_category": meta["error_category"],
                "expected_is_error": expected_err,
                "verdict": rep.verdict.value,
                "outcome": _classify_tristate(rep.verdict, expected_err),
            }
        )

    def _summarize(name: str, recs: list[dict[str, Any]], ms: float, timing_note: str) -> dict[str, Any]:
        tp = sum(1 for r in recs if r["outcome"] == "TP")
        fp = sum(1 for r in recs if r["outcome"] == "FP")
        tn = sum(1 for r in recs if r["outcome"] == "TN")
        fn = sum(1 for r in recs if r["outcome"] == "FN")
        nv = sum(1 for r in recs if r["outcome"] == "NOT_VERIFIED")
        missed = [r["case_id"] for r in recs if r["outcome"] == "FN"]
        nv_cases = [r["case_id"] for r in recs if r["outcome"] == "NOT_VERIFIED"]
        return {
            "baseline": name,
            "total_cases": len(recs),
            "elapsed_ms": round(ms, 2),
            "timing_note": timing_note,
            "metrics": _prf(tp, fp, tn, fn, not_verified=nv),
            "missed_error_cases": missed,
            "not_verified_cases": nv_cases,
            "records": recs,
        }

    return {
        "naive_volume_only": _summarize(
            "Naive Volume-Only Checker",
            vol_records,
            t_shared_naive,
            "Shared OCP STEP load + mass/bbox pass with Naive Volume+BBox",
        ),
        "naive_volume_plus_bbox": _summarize(
            "Naive Volume + BBox Checker",
            bbox_vol_records,
            t_shared_naive,
            "Shared OCP STEP load + mass/bbox pass with Naive Volume-Only",
        ),
        "brep_witness_full": _summarize(
            "BRep Witness Benchmark (Full OCP Strict)",
            full_records,
            t_full,
            "Independent full strict compare pass",
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run P0-06 baseline benchmarks (Volume-Only, Volume+BBox, STEP Witness, Full BRep Witness)."
    )
    parser.add_argument("--benchmarks-dir", default="benchmarks", help="Path to benchmarks directory.")
    parser.add_argument("--cadparts-bin", default=None, help="Optional path to STEP Witness `cadparts` CLI.")
    parser.add_argument(
        "--step-witness-schema",
        default="1",
        choices=["1", "2", "both"],
        help="STEP Witness schema version to run (1=legacy through-bores, 2=Z-axis holes and directed chamfer, both=run v1 and v2).",
    )
    parser.add_argument("--output", default="reports/baselines_results.json", help="Output JSON path.")
    args = parser.parse_args()

    import sys

    from brep_witness_bench.adapters.step_witness_adapter import (
        _adapter_failure,
        _prepare_scoring_inputs,
        _run_sealed_step_witness_adapter,
    )
    from brep_witness_bench.scoring_inputs import ScoringInputError

    try:
        root = Path(args.benchmarks_dir).resolve()
        sealed = _prepare_scoring_inputs(root, require_public=True)
    except (OSError, RuntimeError, ScoringInputError) as exc:
        print(f"ERROR: dataset integrity: {exc}", file=sys.stderr)
        return 1
    res = run_naive_baselines(root)
    if resolve_cadparts_bin(args.cadparts_bin) is not None or args.cadparts_bin:
        if args.step_witness_schema in ("1", "both"):
            res["step_witness_adapter"] = _run_sealed_step_witness_adapter(
                root, sealed, cadparts_bin=args.cadparts_bin, schema_version=1
            )
        if args.step_witness_schema in ("2", "both"):
            res["step_witness_v2_adapter"] = _run_sealed_step_witness_adapter(
                root, sealed,
                cadparts_bin=args.cadparts_bin,
                schema_version=2,
                include_holes_only=True,
            )

    keys = [key for key in ("step_witness_adapter", "step_witness_v2_adapter") if key in res]
    for key in keys:
        problem = _adapter_failure(res[key])
        if problem:
            print(f"ERROR: {key}: {problem}", file=sys.stderr)
            return 1
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")

    for k in ("naive_volume_only", "naive_volume_plus_bbox", "brep_witness_full"):
        m = res[k]["metrics"]
        print(
            f"{res[k]['baseline']:42s} | TP={m['tp']:2d} FP={m['fp']} TN={m['tn']} FN={m['fn']:2d} NV={m['not_verified']} "
            f"| P={m['precision']} R={m['recall']} F1={m['f1_score']} | {res[k]['elapsed_ms']:.1f} ms"
        )
    for key in keys:
        sw = res[key]
        if sw.get("available") and "in_scope_metrics" in sw:
            m = sw["in_scope_metrics"]
            print(
                f"{sw['tool']:42s} | PreFiltered={sw['adapter_prefiltered_cases']} Exec={sw['tool_executed_cases']} "
                f"Unsup={sw['tool_unsupported_cases']} Scored={sw['scored_in_scope_cases']}/{sw['total_cases']} "
                f"| TP={m['tp']:2d} FP={m['fp']} TN={m['tn']} FN={m['fn']:2d} | InScope F1={m['f1_score']}"
            )
        else:
            print(f"STEP Witness Adapter unavailable/error: {sw.get('error')}")
            return 1

    full_m = res["brep_witness_full"]["metrics"]
    if res["brep_witness_full"]["total_cases"] == 0 or full_m["not_verified"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
