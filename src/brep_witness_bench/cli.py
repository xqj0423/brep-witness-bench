"""Command-line interface for BRep Witness Benchmark (cadbench)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from brep_witness_bench import __version__
from brep_witness_bench.agent_eval import evaluate_agent_submission
from brep_witness_bench.models import ToleranceSpec, Verdict
from brep_witness_bench.ocp_analyzer import inspect_step_file
from brep_witness_bench.privacy import audit_directory_privacy
from brep_witness_bench.reporter import generate_html_report
from brep_witness_bench.runner import (
    run_benchmark_suite,
    run_holdout_evaluation,
    verify_dataset_integrity,
)
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec


def _default_benchmarks_dir() -> Path:
    cwd_b = Path.cwd() / "benchmarks"
    if cwd_b.is_dir():
        return cwd_b
    pkg_b = Path(__file__).resolve().parents[2] / "benchmarks"
    return pkg_b


def _print_json(data: dict) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def cmd_inspect(args: argparse.Namespace) -> int:
    res = inspect_step_file(args.model)
    if args.json:
        _print_json(res.model_dump())
    else:
        print(f"File:        {res.file_path}")
        print(f"STEP Schema: {res.step_schema}  |  Length Unit: {res.step_length_unit}")
        print(
            f"Topology:    valid={res.topology_valid}, closed={res.is_closed}, "
            f"solids={res.solid_count}, faces={res.face_count}, edges={res.edge_count}"
        )
        print(f"Volume:      {res.volume_mm3:.4f} mm^3")
        print(f"SurfaceArea: {res.surface_area_mm2:.4f} mm^2")
        print(f"Centroid:    {res.centroid_mm} mm")
        print(f"BBox Min:    {res.bbox_mm.min_mm} mm")
        print(f"BBox Max:    {res.bbox_mm.max_mm} mm")
        print(f"BBox Size:   {res.bbox_mm.size_mm} mm")
        print(
            f"Features:    holes={len(res.holes)}, bosses={len(res.bosses)}, "
            f"fillet_arcs={len(res.fillet_arcs)}, cones={len(res.cones)}, "
            f"spheres={len(res.spheres)}, chamfers={len(res.chamfer_candidates)}"
        )
        for idx, h in enumerate(res.holes, 1):
            print(
                f"  Hole #{idx}: D={h.diameter_mm:.3f} mm, depth={h.depth_mm:.3f} mm, "
                f"kind={h.hole_kind}, center={h.center_mm}, axis={h.axis}"
            )
        if res.limitations:
            print("Limitations:")
            for lim in res.limitations:
                print(f"  - {lim}")
        print(f"Elapsed:     {res.elapsed_ms:.2f} ms")
    return 0 if res.topology_valid else 1


def cmd_validate(args: argparse.Namespace) -> int:
    res = validate_step_against_spec(args.model, args.spec)
    if args.json:
        _print_json(res.model_dump())
    else:
        print(f"Verdict: {res.verdict.value}  ({res.elapsed_ms:.2f} ms)")
        for c in res.checks:
            print(
                f"  [{c.status.value:12s}] {c.name}: expected={c.expected} actual={c.actual}"
                + (f" delta={c.delta}" if c.delta is not None else "")
                + (f" ({c.detail})" if c.detail else "")
            )
    return 0 if res.verdict == Verdict.PASS else 1


def cmd_compare(args: argparse.Namespace) -> int:
    tol = ToleranceSpec()
    if args.tol_vol is not None:
        tol.volume_abs_mm3 = args.tol_vol
    if args.tol_center is not None:
        tol.hole_center_mm = args.tol_center
    res = compare_step_files(
        args.expected,
        args.actual,
        tolerances=tol,
        allow_rigid_alignment=args.allow_rigid_alignment,
    )
    if args.json:
        _print_json(res.model_dump())
    else:
        print(
            f"Verdict ({res.mode}): {res.verdict.value}  |  strict_pass={res.strict_pass}  "
            f"|  aligned_pass={res.aligned_pass}  ({res.elapsed_ms:.2f} ms)"
        )
        print(
            f"  |dVol|={res.volume_diff_mm3:.4f} mm^3, |dArea|={res.surface_area_diff_mm2:.4f} mm^2, "
            f"dCentroid={res.centroid_distance_mm:.5f} mm, dBBox={res.bbox_max_diff_mm:.5f} mm"
        )
        print(
            f"  SymDiff={res.symmetric_diff_volume_mm3} mm^3 "
            f"(A\\B={res.vol_expected_minus_actual_mm3}, B\\A={res.vol_actual_minus_expected_mm3}), "
            f"IoU={res.boolean_iou}, Hausdorff={res.hausdorff_distance_mm} mm"
        )
        if res.alignment.applied:
            print(
                f"  Rigid Alignment Applied: rot={res.alignment.rotation_deg} deg, "
                f"trans={res.alignment.translation_mm} mm"
            )
        if res.reasons:
            print("  Reasons:")
            for r in res.reasons:
                print(f"    - {r}")
    return 0 if res.verdict == Verdict.PASS else 1


def cmd_run(args: argparse.Namespace) -> int:
    bdir = Path(args.benchmarks_dir) if args.benchmarks_dir else _default_benchmarks_dir()
    minimal_ids = (
        {"A01_rect_block", "B01_single_through_hole", "D02_linear_pattern_2d", "C02_multi_edge_fillet", "F01_same_vol_hole_pos", "F01_wrong_hole_pos"}
        if args.suite == "minimal"
        else None
    )
    data = run_benchmark_suite(bdir, suite=args.suite, minimal_ids=minimal_ids)
    manifest_integrity = None
    if args.partial:
        data["run_mode"] = "partial"
        data["partial_run"] = True
        data["dataset_integrity"] = {
            "status": "SKIPPED_PARTIAL_RUN",
            "ok": None,
            "warning": "Partial subset run explicitly requested via --partial; full dataset_manifest.json integrity check was skipped.",
        }
        mode_tag = " [PARTIAL RUN]"
    else:
        manifest_integrity = verify_dataset_integrity(bdir)
        data["partial_run"] = False
        data["dataset_integrity"] = manifest_integrity
        if manifest_integrity["ok"]:
            data["run_mode"] = "full_verified"
            mode_tag = " [FULL VERIFIED]"
        else:
            data["run_mode"] = "integrity_failed"
            mode_tag = " [INTEGRITY FAILED]"
    out_json = Path(args.output)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    s = data["standard_summary"]
    a = data["adversarial_summary"]["overall"]
    if manifest_integrity is not None and not manifest_integrity["ok"]:
        print(f"Benchmark run blocked{mode_tag} ({data['total_elapsed_ms']:.1f} ms) -> {out_json}")
    else:
        print(f"Benchmark run complete{mode_tag} ({data['total_elapsed_ms']:.1f} ms) -> {out_json}")
    if args.partial:
        print("  WARNING: --partial specified; subset run without dataset_manifest.json completeness gate.")
    print(
        f"  Standard:    {s['pass']}/{s['total']} PASS (fail={s['fail']}, nv={s['not_verified']})"
    )
    print(
        f"  Adversarial: TP={a['tp']} FP={a['fp']} TN={a['tn']} FN={a['fn']} NV={a['not_verified']} "
        f"| P={a['precision']} R={a['recall']} F1={a['f1_score']}"
    )
    if manifest_integrity is not None and not manifest_integrity["ok"]:
        print(
            f"  DATASET INTEGRITY FAILED ({manifest_integrity['error_count']} error(s)): "
            f"{manifest_integrity['errors'][:8]}",
            file=sys.stderr,
        )
        return 1
    executed = s["total"] + a["total_cases"]
    if executed == 0:
        print("ERROR: No benchmark cases discovered for selected suite.", file=sys.stderr)
        return 1
    return 0 if (
        s["fail"] == 0
        and s["not_verified"] == 0
        and a["fp"] == 0
        and a["fn"] == 0
        and a["not_verified"] == 0
    ) else 1


def cmd_report(args: argparse.Namespace) -> int:
    in_json = Path(args.input)
    if not in_json.is_file():
        # Run default suite automatically if no input report exists yet (enforce full dataset integrity)
        bdir = Path(args.benchmarks_dir) if args.benchmarks_dir else _default_benchmarks_dir()
        manifest_integrity = verify_dataset_integrity(bdir)
        if not manifest_integrity["ok"]:
            print(
                f"ERROR: Dataset integrity failed before report generation ({manifest_integrity['error_count']} error(s)): "
                f"{manifest_integrity['errors'][:8]}",
                file=sys.stderr,
            )
            return 1
        data = run_benchmark_suite(bdir, suite="all")
        data["run_mode"] = "full_verified"
        data["partial_run"] = False
        data["dataset_integrity"] = manifest_integrity
        in_json.parent.mkdir(parents=True, exist_ok=True)
        in_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        data = json.loads(in_json.read_text(encoding="utf-8"))

    if args.format == "html":
        out = generate_html_report(data, args.output, embed_3d_meshes=not args.no_3d)
        print(f"HTML report generated: {out}")
    elif args.format == "json":
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"JSON report written: {out}")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    res = evaluate_agent_submission(args.candidate, args.task, benchmarks_root=args.benchmarks_dir)
    if args.json:
        _print_json(res.model_dump())
    else:
        print(
            f"Agent Task {res.task_id}: {res.verdict.value} | Total Score: {res.total_score:.2f}/100 "
            f"({res.elapsed_ms:.1f} ms)"
        )
        for k, v in res.subscores.items():
            print(f"  - {k}: {v:.2f}")
    return 0 if res.verdict == Verdict.PASS else 1


def cmd_privacy(args: argparse.Namespace) -> int:
    res = audit_directory_privacy(Path(args.directory), include_png=not args.no_png)
    if args.json:
        _print_json(res)
    else:
        kinds = res.get("counts_by_kind", {})
        print(
            f"Privacy audit ({res['root']}): clean={res['clean']} "
            f"(scanned={res['files_scanned']} [text={kinds.get('text', 0)}, png={kinds.get('png', 0)}, binary_cad={kinds.get('binary_cad', 0)}], "
            f"flagged={res['flagged_count']}, sldprt_factory_template_notices={res.get('sldprt_factory_template_notice_count', 0)})"
        )
        for item in res["flagged"]:
            print(f"  FLAGGED: {item}")
    return 0 if res["clean"] else 1


def cmd_verify_dataset(args: argparse.Namespace) -> int:
    bdir = Path(args.benchmarks_dir) if args.benchmarks_dir else _default_benchmarks_dir()
    res = verify_dataset_integrity(bdir)
    if args.json:
        _print_json(res)
    else:
        print(
            f"Dataset integrity ({res['benchmarks_dir']}): ok={res['ok']} "
            f"(hashes={res['checked_hashes']}, three_source={res['checked_three_source_parts']}, errors={res['error_count']})"
        )
        for err in res["errors"][:15]:
            print(f"  ERROR: {err}")
    return 0 if res["ok"] else 1


def cmd_baselines(args: argparse.Namespace) -> int:
    import sys

    from brep_witness_bench.adapters.step_witness_adapter import (
        _adapter_failure,
        _prepare_scoring_inputs,
        _run_sealed_step_witness_adapter,
        resolve_cadparts_bin,
    )
    from brep_witness_bench.baselines import run_naive_baselines

    bdir = Path(args.benchmarks_dir) if args.benchmarks_dir else _default_benchmarks_dir()
    from brep_witness_bench.scoring_inputs import ScoringInputError

    try:
        bdir = bdir.resolve()
        sealed = _prepare_scoring_inputs(bdir, require_public=True)
    except (OSError, RuntimeError, ScoringInputError) as exc:
        print(f"ERROR: dataset integrity: {exc}", file=sys.stderr)
        return 1
    res = run_naive_baselines(bdir)
    sw_keys: list[str] = []
    if args.cadparts_bin or resolve_cadparts_bin(None) is not None:
        if args.step_witness_schema in ("1", "both"):
            res["step_witness_adapter"] = _run_sealed_step_witness_adapter(
                bdir, sealed, cadparts_bin=args.cadparts_bin, schema_version=1
            )
            sw_keys.append("step_witness_adapter")
        if args.step_witness_schema in ("2", "both"):
            res["step_witness_v2_adapter"] = _run_sealed_step_witness_adapter(
                bdir, sealed,
                cadparts_bin=args.cadparts_bin,
                schema_version=2,
                include_holes_only=True,
            )
            sw_keys.append("step_witness_v2_adapter")
    for key in sw_keys:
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
    sw_ok = True
    for swk in sw_keys:
        sw = res[swk]
        if sw.get("available") and "in_scope_metrics" in sw and not sw.get("error"):
            m = sw["in_scope_metrics"]
            print(
                f"{sw['tool']:42s} | PreFiltered={sw['adapter_prefiltered_cases']} Exec={sw['tool_executed_cases']} "
                f"Unsup={sw['tool_unsupported_cases']} Scored={sw['scored_in_scope_cases']}/{sw['total_cases']} "
                f"| TP={m['tp']:2d} FP={m['fp']} TN={m['tn']} FN={m['fn']:2d} "
                f"| InScope F1={m['f1_score']} | FullErrDet={sw['full_suite_error_detection_rate']} | {sw['batch_elapsed_ms']:.1f} ms"
            )
            if sw.get("error_cases", 0) > 0:
                sw_ok = False
        else:
            sw_ok = False
            print(f"STEP Witness Adapter ({swk}) unavailable/error: {sw.get('error')}")
    full_m = res["brep_witness_full"]["metrics"]
    if res["brep_witness_full"]["total_cases"] == 0 or full_m["not_verified"] > 0 or not sw_ok:
        return 1
    return 0


def cmd_run_holdout(args: argparse.Namespace) -> int:
    full_report, summary = run_holdout_evaluation(
        args.holdout_dir,
        cadparts_bin=args.cadparts_bin,
    )
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.summary_output:
        sout = Path(args.summary_output)
        sout.parent.mkdir(parents=True, exist_ok=True)
        sout.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    hi = summary["holdout_integrity"]
    s = summary["standard_summary"]
    a = summary["adversarial_summary"]["overall"]
    print(
        f"Holdout {summary['split_name']}: integrity_ok={hi['ok']} "
        f"(hashes={hi['checked_hashes']}, three_source={hi['checked_three_source_parts']})"
    )
    print(f"  Standard:    {s['pass']}/{s['total']} PASS (fail={s['fail']}, nv={s['not_verified']})")
    print(
        f"  Adversarial: TP={a['tp']} FP={a['fp']} TN={a['tn']} FN={a['fn']} NV={a['not_verified']} "
        f"| P={a['precision']} R={a['recall']} F1={a['f1_score']}"
    )
    if (
        summary.get("status") != "completed"
        or not hi["ok"]
        or s["fail"] > 0
        or s["not_verified"] > 0
        or a["fp"] > 0
        or a["fn"] > 0
        or a["not_verified"] > 0
    ):
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="brep-witness-bench",
        description="BRep Witness Benchmark — independent Open CASCADE STEP validator & test suite.",
    )
    parser.add_argument("--version", action="version", version=f"brep-witness-bench {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_insp = sub.add_parser("inspect", help="Inspect geometric & topological properties of a STEP file.")
    p_insp.add_argument("model", help="Path to STEP model.")
    p_insp.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_insp.set_defaults(func=cmd_inspect)

    p_val = sub.add_parser("validate", help="Validate a STEP file against a specification.json.")
    p_val.add_argument("model", help="Path to STEP model.")
    p_val.add_argument("--spec", required=True, help="Path to specification.json.")
    p_val.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_val.set_defaults(func=cmd_validate)

    p_cmp = sub.add_parser("compare", help="Compare expected.step vs actual.step (strict coordinates by default).")
    p_cmp.add_argument("expected", help="Path to reference/expected STEP model.")
    p_cmp.add_argument("actual", help="Path to candidate/actual STEP model.")
    p_cmp.add_argument(
        "--allow-rigid-alignment",
        action="store_true",
        help="Opt-in rigid alignment check after strict comparison (never enabled by default).",
    )
    p_cmp.add_argument("--tol-vol", type=float, default=None, help="Volume tolerance override (mm^3).")
    p_cmp.add_argument("--tol-center", type=float, default=None, help="Hole center tolerance override (mm).")
    p_cmp.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_cmp.set_defaults(func=cmd_compare)

    p_run = sub.add_parser("run", help="Run benchmark validation and adversarial detection suite.")
    p_run.add_argument(
        "--suite",
        default="all",
        choices=["all", "minimal", "standard", "adversarial", "discrimination", "primitives", "holes", "fillets", "patterns", "mechanical"],
        help="Suite subset to execute.",
    )
    p_run.add_argument("--benchmarks-dir", default=None, help="Path to benchmarks directory.")
    p_run.add_argument("--partial", action="store_true", help="Allow partial subset without dataset_manifest.json completeness check.")
    p_run.add_argument("--output", default="reports/benchmark_results.json", help="Output JSON report path.")
    p_run.set_defaults(func=cmd_run)

    p_vd = sub.add_parser("verify-dataset", help="Verify dataset_manifest.json SHA-256 hashes, completeness, and three-source truth consistency.")
    p_vd.add_argument("--benchmarks-dir", default=None, help="Path to benchmarks directory.")
    p_vd.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_vd.set_defaults(func=cmd_verify_dataset)

    p_rep = sub.add_parser("report", help="Generate standalone HTML or JSON benchmark report.")
    p_rep.add_argument("--format", default="html", choices=["html", "json"], help="Report output format.")
    p_rep.add_argument("--input", default="reports/benchmark_results.json", help="Input run results JSON.")
    p_rep.add_argument("--benchmarks-dir", default=None, help="Benchmarks directory (if auto-running).")
    p_rep.add_argument("--output", default="reports/benchmark_report.html", help="Output report file path.")
    p_rep.add_argument("--no-3d", action="store_true", help="Disable embedded 3D mesh data.")
    p_rep.set_defaults(func=cmd_report)

    p_ev = sub.add_parser("evaluate", help="Evaluate an AI CAD Agent candidate STEP against a task JSON.")
    p_ev.add_argument("candidate", help="Path to candidate STEP file.")
    p_ev.add_argument("--task", required=True, help="Path to AgentTaskSpec JSON.")
    p_ev.add_argument("--benchmarks-dir", default=None, help="Path to benchmarks root directory.")
    p_ev.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_ev.set_defaults(func=cmd_evaluate)

    p_priv = sub.add_parser("privacy", help="Scan a directory (text, HTML, PNG metadata, binary CAD) for personal leaks.")
    p_priv.add_argument("directory", help="Directory to audit.")
    p_priv.add_argument("--no-png", action="store_true", help="Skip PNG chunk/EXIF metadata inspection.")
    p_priv.add_argument("--json", action="store_true", help="Output structured JSON.")
    p_priv.set_defaults(func=cmd_privacy)

    p_base = sub.add_parser("baselines", help="Run Volume-Only, Volume+BBox, optional STEP Witness, and Full BRep Witness baselines.")
    p_base.add_argument("--benchmarks-dir", default=None, help="Path to benchmarks directory.")
    p_base.add_argument("--cadparts-bin", default=None, help="Optional path to STEP Witness `cadparts` CLI.")
    p_base.add_argument(
        "--step-witness-schema",
        default="1",
        choices=["1", "2", "both"],
        help="STEP Witness schema version (1=legacy through-bores, 2=Z-axis holes and directed chamfer, both=v1+v2).",
    )
    p_base.add_argument("--output", default="reports/baselines_results.json", help="Output JSON report path.")
    p_base.set_defaults(func=cmd_baselines)

    p_hold = sub.add_parser("run-holdout", help="Verify and evaluate an external private holdout split directory.")
    p_hold.add_argument("--holdout-dir", required=True, help="Path to private holdout root containing holdout_manifest.json.")
    p_hold.add_argument("--cadparts-bin", default=None, help="Optional path to STEP Witness `cadparts` CLI.")
    p_hold.add_argument("--output", default=None, help="Optional path to write full (private) evaluation JSON.")
    p_hold.add_argument("--summary-output", default=None, help="Optional path to write redacted public summary JSON.")
    p_hold.set_defaults(func=cmd_run_holdout)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
