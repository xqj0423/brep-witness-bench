"""Build local v0.1.0 Release Candidate bundle, dataset manifest, SHA256SUMS, and full privacy audit.

Policy for v0.1.0:
- Native `.sldprt` files are STRICTLY EXCLUDED from all release artifacts (Git tree, wheel, and Release ZIPs)
  because commercial SOLIDWORKS OLE/chunked-deflate containers embed local Windows saver identity & user path
  history (e.g., docProps/core.xml, _MO_VERSION_19000/Biography, Header2).
- Every file listed in SHA256SUMS.txt resides directly in release-candidate/v0.1.0/ for 100% in-place verification.
- Never pushes to GitHub or uploads to PyPI.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from brep_witness_bench.privacy import (  # noqa: E402
    audit_archive_privacy,
    audit_directory_privacy,
    audit_text_privacy,
)
from brep_witness_bench.runner import verify_dataset_integrity  # noqa: E402

VERSION = "0.1.0"
RC_DIR = ROOT / "release-candidate" / f"v{VERSION}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sanitize_report_paths(src_json: Path, dst_json: Path) -> None:
    """Copy a JSON report while normalizing local workspace paths to relative POSIX paths."""
    raw = src_json.read_text(encoding="utf-8")
    root_win = str(ROOT)
    root_win_esc = root_win.replace("\\", "\\\\")
    raw = raw.replace(root_win_esc + "\\\\", "").replace(root_win_esc, ".")
    raw = raw.replace(root_win + "\\", "").replace(root_win, ".")
    dst_json.parent.mkdir(parents=True, exist_ok=True)
    dst_json.write_text(raw, encoding="utf-8")


def generate_dataset_manifest() -> Path:
    """Create benchmarks/dataset_manifest.json with frozen v0.1.0 public split, holdout reservation, and file hashes."""
    bench = ROOT / "benchmarks"
    standard_parts: list[dict[str, Any]] = []
    adversarial_cases: list[dict[str, Any]] = []
    agent_tasks: list[dict[str, Any]] = []

    for cat in ("primitives", "holes", "fillets", "patterns", "mechanical", "discrimination"):
        cdir = bench / cat
        if not cdir.is_dir():
            continue
        for pdir in sorted(cdir.iterdir()):
            spec_p = pdir / "specification.json"
            if not spec_p.is_file():
                continue
            spec = json.loads(spec_p.read_text(encoding="utf-8"))
            pid = spec["part_id"]
            step_p = pdir / f"{pid}.step"
            gt_p = pdir / "ground_truth.json"
            standard_parts.append(
                {
                    "part_id": pid,
                    "category": cat,
                    "split": "public_dev_v0.1",
                    "license": "CC-BY-4.0",
                    "tolerance_tier": "precision" if pid == "B01_single_through_hole" else "standard",
                    "step_relpath": str(step_p.relative_to(ROOT)).replace("\\", "/"),
                    "step_sha256": sha256_file(step_p),
                    "spec_sha256": sha256_file(spec_p),
                    "ground_truth_sha256": sha256_file(gt_p),
                }
            )

    for mp in sorted(
        list((bench / "adversarial").rglob("case_meta.json"))
        + list((bench / "discrimination").rglob("case_meta.json"))
    ):
        meta = json.loads(mp.read_text(encoding="utf-8"))
        cid = meta["case_id"]
        cand_p = mp.parent / meta["candidate_step"]
        adversarial_cases.append(
            {
                "case_id": cid,
                "suite_group": meta.get("suite_group", "adversarial"),
                "error_category": meta["error_category"],
                "expected_is_error": bool(meta["expected_is_error"]),
                "split": "public_dev_v0.1",
                "license": "CC-BY-4.0",
                "step_relpath": str(cand_p.relative_to(ROOT)).replace("\\", "/"),
                "step_sha256": sha256_file(cand_p),
                "meta_sha256": sha256_file(mp),
            }
        )

    for tp in sorted((bench / "agent_tasks").glob("*.json")):
        t = json.loads(tp.read_text(encoding="utf-8"))
        agent_tasks.append(
            {
                "task_id": t["task_id"],
                "difficulty": t["difficulty"],
                "split": "public_dev_v0.1",
                "license": "CC-BY-4.0",
                "relpath": str(tp.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha256_file(tp),
            }
        )

    manifest = {
        "benchmark_name": "BRep Witness Benchmark",
        "package_name": "brep-witness-bench",
        "protocol_version": VERSION,
        "frozen_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "native_sldprt_distributed": False,
        "licenses": {
            "code": "Apache-2.0",
            "original_dataset_and_docs": "CC-BY-4.0",
            "dutchman_2092_cc0_reused_count": 0,
            "dutchman_2092_cc0_rule": "Zero specimens reused in v0.1.0; any future reuse remains CC0-1.0.",
        },
        "splits": {
            "public_dev_v0.1": {
                "standard_parts_count": len(standard_parts),
                "adversarial_and_paired_count": len(adversarial_cases),
                "positive_error_count": sum(1 for c in adversarial_cases if c["expected_is_error"]),
                "negative_equivalent_count": sum(1 for c in adversarial_cases if not c["expected_is_error"]),
                "agent_tasks_count": len(agent_tasks),
            },
            "synthetic_unit_regressions": {
                "location": "tests/test_codex_regressions.py",
                "count": 5,
                "cases": [
                    "1x1x1 mm closed internal cavity inside 80x50x20 mm solid",
                    "0.10 mm thin-floor blind hole",
                    "disjoint coaxial blind holes separated by thick wall",
                    "0.10 mm solid septum between opposing coaxial blind holes",
                    "obfuscated unparseable STEP length unit (single & both sides)",
                ],
            },
            "private_holdout_v0.2": {
                "status": "reserved_not_released_in_v0.1",
                "planned_standard_parts": 30,
                "planned_unseen_adversarial_and_cross_kernel_equiv": 20,
            },
        },
        "scoring_rules_frozen": {
            "positive_class": "controlled_error_model (expected_is_error=True)",
            "negative_class": "geometrically_equivalent_model (expected_is_error=False)",
            "default_coordinate_mode": "strict_world_coordinates",
            "rigid_alignment": "opt_in_only_diagnostic",
            "unknown_or_failed_check_policy": "fail_closed_NOT_VERIFIED_nonzero_exit_never_awarded_TP_or_TN",
            "tolerance_tiers": {
                "standard": {"hole_center_mm": 0.05, "hole_diameter_mm": 0.05, "surface_distance_mm": 0.05},
                "precision_B01": {"hole_center_mm": 0.005, "symmetric_diff_mm3": 0.5},
            },
        },
        "standard_parts": standard_parts,
        "adversarial_cases": adversarial_cases,
        "agent_tasks": agent_tasks,
    }
    out = bench / "dataset_manifest.json"
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def build_wheel() -> Path:
    """Build wheel cleanly via `uv build --wheel` (falling back to `python -m pip wheel`)."""
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    for old in dist_dir.glob("*.whl"):
        old.unlink()
    uv_bin = shutil.which("uv")
    if uv_bin:
        subprocess.run([uv_bin, "build", "--wheel", "--out-dir", str(dist_dir), str(ROOT)], check=True)
    else:
        subprocess.run(
            [sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(dist_dir), str(ROOT)],
            check=True,
        )
    wheels = sorted(dist_dir.glob("brep_witness_bench-*.whl"))
    if not wheels:
        raise RuntimeError("No wheel produced in dist/")
    return wheels[0]


def package_rc(wheel_path: Path, manifest_path: Path) -> dict[str, Path]:
    RC_DIR.mkdir(parents=True, exist_ok=True)
    # Remove any legacy native .sldprt zip (strictly prohibited in v0.1.0!)
    for old_native in RC_DIR.glob("*sldprt*"):
        old_native.unlink()

    rc_wheel = RC_DIR / wheel_path.name
    rc_wheel.write_bytes(wheel_path.read_bytes())

    rc_manifest = RC_DIR / "dataset_manifest.json"
    rc_manifest.write_bytes(manifest_path.read_bytes())

    # Sanitize JSON reports before bundling into source-and-dataset.zip (relative paths only!)
    san_bench_json = RC_DIR / "_tmp_benchmark_results.json"
    san_base_json = RC_DIR / "_tmp_baselines_results.json"
    if (ROOT / "reports" / "benchmark_results.json").is_file():
        _sanitize_report_paths(ROOT / "reports" / "benchmark_results.json", san_bench_json)
    if (ROOT / "reports" / "baselines_results.json").is_file():
        _sanitize_report_paths(ROOT / "reports" / "baselines_results.json", san_base_json)

    # Clean Git-tree source + neutral STEP dataset + sanitized JSON reports zip (NO .sldprt, NO .venv, NO 11.6 MB HTML!)
    src_zip = RC_DIR / f"brep-witness-bench-v{VERSION}-source-and-dataset.zip"
    include_top = [
        "LICENSE", "LICENSE-DATA", "README.md", "README.zh-CN.md", "pyproject.toml", ".gitignore",
    ]
    include_dirs = [
        "src", "adapters", "builders", "schemas", "tests", "examples", "docs", "scripts", ".github", "benchmarks",
    ]
    skip_parts = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "release-candidate"}
    skip_exts = {".sldprt", ".sldasm", ".bmp", ".pyc", ".pyo"}

    with zipfile.ZipFile(src_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in include_top:
            p = ROOT / rel
            if p.is_file():
                zf.write(p, arcname=f"brep-witness-bench-v{VERSION}/{rel}")
        for dname in include_dirs:
            dpath = ROOT / dname
            if not dpath.is_dir():
                continue
            for p in sorted(dpath.rglob("*")):
                if not p.is_file():
                    continue
                if any(part in skip_parts for part in p.parts):
                    continue
                if p.suffix.lower() in skip_exts:
                    continue
                rel = str(p.relative_to(ROOT)).replace("\\", "/")
                zf.write(p, arcname=f"brep-witness-bench-v{VERSION}/{rel}")
        if san_bench_json.is_file():
            zf.write(san_bench_json, arcname=f"brep-witness-bench-v{VERSION}/reports/benchmark_results.json")
        if san_base_json.is_file():
            zf.write(san_base_json, arcname=f"brep-witness-bench-v{VERSION}/reports/baselines_results.json")

    san_bench_json.unlink(missing_ok=True)
    san_base_json.unlink(missing_ok=True)

    # Standalone interactive 3D HTML report Release asset
    html_src = ROOT / "reports" / "benchmark_report.html"
    rc_html = RC_DIR / f"benchmark_report_v{VERSION}.html"
    if html_src.is_file():
        rc_html.write_bytes(html_src.read_bytes())

    return {
        "wheel": rc_wheel,
        "source_and_dataset_zip": src_zip,
        "html_report": rc_html,
        "dataset_manifest": rc_manifest,
    }


def main() -> int:
    manifest_path = generate_dataset_manifest()
    print(f"Generated dataset manifest: {manifest_path.name}")

    # Mandatory P1-03 integrity + three-source consistency gate before packaging
    integrity = verify_dataset_integrity(ROOT / "benchmarks")
    print(
        f"Dataset integrity: ok={integrity['ok']} "
        f"(hashes={integrity['checked_hashes']}, three_source={integrity['checked_three_source_parts']}, errors={integrity['error_count']})"
    )
    if not integrity["ok"]:
        print("INTEGRITY ERRORS:", integrity["errors"][:10], file=sys.stderr)
        return 1

    wheel_path = build_wheel()
    artifacts = package_rc(wheel_path, manifest_path)

    # Full privacy audit (strictly relative names, zero absolute local paths in output JSON!)
    priv_docs = audit_directory_privacy(ROOT / "docs", include_png=True, display_root="docs")
    priv_html = audit_text_privacy(artifacts["html_report"])
    priv_html["file"] = artifacts["html_report"].name
    priv_whl = audit_archive_privacy(artifacts["wheel"], display_name=artifacts["wheel"].name)
    priv_src = audit_archive_privacy(
        artifacts["source_and_dataset_zip"], display_name=artifacts["source_and_dataset_zip"].name
    )

    privacy_summary = {
        "native_sldprt_distributed": False,
        "docs_dir": {
            "root": priv_docs["root"],
            "clean": priv_docs["clean"],
            "files_scanned": priv_docs["files_scanned"],
            "flagged_count": priv_docs["flagged_count"],
        },
        "html_report": priv_html,
        "wheel_archive": priv_whl,
        "source_and_dataset_zip": priv_src,
    }
    priv_json_path = RC_DIR / f"privacy_audit_v{VERSION}.json"
    priv_json_path.write_text(json.dumps(privacy_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Self-contained SHA256SUMS.txt — EVERY listed file lives right inside release-candidate/v0.1.0/!
    ordered_files = [
        artifacts["wheel"],
        artifacts["source_and_dataset_zip"],
        artifacts["html_report"],
        artifacts["dataset_manifest"],
        priv_json_path,
    ]
    sum_lines = [f"{sha256_file(p)}  {p.name}" for p in ordered_files]
    sums_path = RC_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

    print("\n=== RC ARTIFACTS (ALL IN-PLACE IN release-candidate/v0.1.0/) ===")
    for p in ordered_files:
        print(f"  {p.name:48s} ({round(p.stat().st_size / 1024.0, 1):8.1f} KB)  {sha256_file(p)}")
    print("\n=== PRIVACY SUMMARY ===")
    print(json.dumps(privacy_summary, indent=2, ensure_ascii=False))

    all_clean = all(x["clean"] for x in (priv_docs, priv_html, priv_whl, priv_src))
    return 0 if all_clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
