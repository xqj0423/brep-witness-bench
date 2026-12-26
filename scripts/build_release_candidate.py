"""Build a version-synchronized Release Candidate bundle (Wheel + sdist + Source/Dataset ZIP + HTML + Privacy Audit).

Key guarantees (hardened in v0.2.0):
- Reads package version dynamically from `pyproject.toml` inside the active build tree (never hardcoded).
- In `--from-git-head` mode, reads ALL inputs (version, dataset integrity check, dataset_manifest.json,
  docs privacy audit, wheel, sdist, and source-and-dataset ZIP) strictly from the exported Git HEAD tree
  with zero working-tree mixing.
- Never mutates the frozen `benchmarks/dataset_manifest.json` (`protocol_version = 0.1.0`).
- Builds BOTH wheel (`.whl`) and sdist (`.tar.gz`), actually executes `twine check --strict` (fail-closed),
  and runs privacy audits across docs, HTML, wheel, sdist, AND source-and-dataset ZIP.
- Never pushes to GitHub or uploads to PyPI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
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


def read_project_version(tree_root: Path) -> str:
    txt = (tree_root / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"\s*$', txt)
    if not m:
        raise RuntimeError(f"Could not parse [project].version from {tree_root / 'pyproject.toml'}")
    return m.group(1)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _export_git_head_tree(repo_root: Path, dest_dir: Path) -> tuple[str, list[str]]:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_root, text=True).strip()
    raw = subprocess.check_output(
        ["git", "-c", "core.quotepath=false", "ls-tree", "-r", "-z", "--name-only", head],
        cwd=repo_root,
    )
    rels = [x.decode("utf-8") for x in raw.split(b"\x00") if x]
    for rel in rels:
        blob = subprocess.check_output(["git", "show", f"{head}:{rel}"], cwd=repo_root)
        target = dest_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
    return head, rels


def build_distributions(src_root: Path, out_dir: Path) -> tuple[Path, Path]:
    """Build both wheel and sdist from `src_root` into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    uv_bin = shutil.which("uv")
    if uv_bin:
        subprocess.run([uv_bin, "build", "--out-dir", str(out_dir), str(src_root)], check=True)
    else:
        subprocess.run([sys.executable, "-m", "build", "--outdir", str(out_dir), str(src_root)], check=True)
    wheels = sorted(out_dir.glob("brep_witness_bench-*.whl"))
    sdists = sorted(out_dir.glob("brep_witness_bench-*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise RuntimeError(f"Expected 1 wheel + 1 sdist in {out_dir}, got {wheels}, {sdists}")
    return wheels[0], sdists[0]


def run_twine_strict_check(dist_files: list[Path], twine_python: str | None = None) -> dict[str, Any]:
    """Execute `twine check --strict` and fail closed if twine is missing or rejects any distribution."""
    cmd: list[str] | None = None
    if twine_python:
        cmd = [twine_python, "-m", "twine", "check", "--strict"] + [str(p) for p in dist_files]
    else:
        twine_exe = shutil.which("twine")
        if twine_exe:
            cmd = [twine_exe, "check", "--strict"] + [str(p) for p in dist_files]
        else:
            probe = subprocess.run([sys.executable, "-c", "import twine"], capture_output=True)
            if probe.returncode == 0:
                cmd = [sys.executable, "-m", "twine", "check", "--strict"] + [str(p) for p in dist_files]
    if cmd is None:
        return {
            "passed": False,
            "error": "twine is not installed in PATH or current interpreter; pass --twine-python or install twine.",
        }
    p = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return {
        "passed": p.returncode == 0,
        "returncode": p.returncode,
        "stdout": p.stdout.strip(),
        "stderr": p.stderr.strip(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build local Release Candidate bundle for brep-witness-bench.")
    parser.add_argument("--output-dir", default=None, help="Output directory (defaults to release-candidate/v<version>-rc1).")
    parser.add_argument(
        "--from-git-head",
        action="store_true",
        help="Build ALL artifacts and run integrity/docs checks strictly from exported Git HEAD blobs (zero working-tree mixing).",
    )
    parser.add_argument(
        "--html-report",
        default=None,
        help="Path to prebuilt HTML report (defaults to reports/benchmark_report.html).",
    )
    parser.add_argument(
        "--twine-python",
        default=None,
        help="Optional Python interpreter with `twine` installed for running `twine check --strict`.",
    )
    args = parser.parse_args()

    git_head: str | None = None
    with tempfile.TemporaryDirectory(prefix="bwb_rc_build_") as tmp:
        tmp_path = Path(tmp)
        dist_tmp = tmp_path / "dists"

        if args.from_git_head:
            source_tree = tmp_path / "git_head"
            source_tree.mkdir()
            git_head, rels = _export_git_head_tree(ROOT, source_tree)
            print(f"Exported {len(rels)} exact Git blobs from HEAD {git_head[:7]}")
        else:
            source_tree = ROOT
            rels = []

        version = read_project_version(source_tree)
        rc_dir = Path(args.output_dir) if args.output_dir else (ROOT / "release-candidate" / f"v{version}-rc1")
        rc_dir.mkdir(parents=True, exist_ok=True)

        # Mandatory read-only integrity + three-source consistency gate on active source_tree
        integrity = verify_dataset_integrity(source_tree / "benchmarks")
        print(
            f"Dataset integrity ({'git_head' if args.from_git_head else 'worktree'}): ok={integrity['ok']} "
            f"(hashes={integrity['checked_hashes']}, three_source={integrity['checked_three_source_parts']}, errors={integrity['error_count']})"
        )
        if not integrity["ok"]:
            print("INTEGRITY ERRORS:", integrity["errors"][:10], file=sys.stderr)
            return 1

        whl_src, sdist_src = build_distributions(source_tree, dist_tmp)
        src_zip = rc_dir / f"brep-witness-bench-v{version}-source-and-dataset.zip"

        if args.from_git_head:
            with zipfile.ZipFile(src_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel in sorted(rels):
                    if Path(rel).suffix.lower() in {".sldprt", ".sldasm", ".bmp", ".pyc", ".pyo"}:
                        continue
                    zf.write(source_tree / rel, arcname=f"brep-witness-bench-v{version}/{rel}")
        else:
            include_top = ["LICENSE", "LICENSE-DATA", "README.md", "README.zh-CN.md", "pyproject.toml", ".gitignore", "CHANGELOG.md"]
            include_dirs = ["src", "adapters", "builders", "schemas", "tests", "examples", "docs", "scripts", ".github", "benchmarks", "reports"]
            skip_parts = {".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "release-candidate"}
            skip_exts = {".sldprt", ".sldasm", ".bmp", ".pyc", ".pyo", ".html"}
            with zipfile.ZipFile(src_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel in include_top:
                    p = source_tree / rel
                    if p.is_file():
                        zf.write(p, arcname=f"brep-witness-bench-v{version}/{rel}")
                for dname in include_dirs:
                    dpath = source_tree / dname
                    if not dpath.is_dir():
                        continue
                    for p in sorted(dpath.rglob("*")):
                        if not p.is_file() or any(part in skip_parts for part in p.parts) or p.suffix.lower() in skip_exts:
                            continue
                        rel = str(p.relative_to(source_tree)).replace("\\", "/")
                        zf.write(p, arcname=f"brep-witness-bench-v{version}/{rel}")

        rc_wheel = rc_dir / whl_src.name
        rc_sdist = rc_dir / sdist_src.name
        rc_wheel.write_bytes(whl_src.read_bytes())
        rc_sdist.write_bytes(sdist_src.read_bytes())

        rc_manifest = rc_dir / "dataset_manifest.json"
        rc_manifest.write_bytes((source_tree / "benchmarks" / "dataset_manifest.json").read_bytes())

        html_src = Path(args.html_report) if args.html_report else (ROOT / "reports" / "benchmark_report.html")
        rc_html = rc_dir / f"benchmark_report_v{version}.html"
        if not html_src.is_file():
            print(f"ERROR: HTML report not found at {html_src}; run `brep-witness-bench report --format html` first.", file=sys.stderr)
            return 1
        rc_html.write_bytes(html_src.read_bytes())

        # Mandatory twine check --strict
        twine_res = run_twine_strict_check([rc_wheel, rc_sdist], twine_python=args.twine_python)
        print(f"twine check --strict: passed={twine_res['passed']}")
        if not twine_res["passed"]:
            print("TWINE CHECK FAILED:", twine_res, file=sys.stderr)
            return 1

        # Full privacy audit across docs, HTML, wheel, sdist, AND source-and-dataset ZIP
        priv_docs = audit_directory_privacy(source_tree / "docs", include_png=True, display_root="docs")
        priv_html = audit_text_privacy(rc_html)
        priv_html["file"] = rc_html.name
        priv_whl = audit_archive_privacy(rc_wheel, display_name=rc_wheel.name)
        priv_sdist = audit_archive_privacy(rc_sdist, display_name=rc_sdist.name)
        priv_src = audit_archive_privacy(src_zip, display_name=src_zip.name)

    privacy_summary: dict[str, Any] = {
        "package_version": version,
        "git_head": git_head,
        "native_sldprt_distributed": False,
        "twine_strict_passed": twine_res["passed"],
        "docs_dir": {
            "root": priv_docs["root"],
            "clean": priv_docs["clean"],
            "files_scanned": priv_docs["files_scanned"],
            "flagged_count": priv_docs["flagged_count"],
        },
        "html_report": priv_html,
        "wheel_archive": priv_whl,
        "sdist_archive": priv_sdist,
        "source_and_dataset_zip": priv_src,
    }
    priv_json_path = rc_dir / f"privacy_audit_v{version}.json"
    priv_json_path.write_text(json.dumps(privacy_summary, indent=2, ensure_ascii=False), encoding="utf-8")

    ordered_files = [rc_wheel, rc_sdist, src_zip, rc_html, rc_manifest, priv_json_path]
    sum_lines = [f"{sha256_file(p)}  {p.name}" for p in ordered_files]
    (rc_dir / "SHA256SUMS.txt").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

    print(f"\n=== RC ARTIFACTS (v{version}) in {rc_dir.name}/ ===")
    for p in ordered_files:
        print(f"  {p.name:52s} ({round(p.stat().st_size / 1024.0, 1):8.1f} KB)  {sha256_file(p)}")

    all_clean = all(x["clean"] for x in (priv_docs, priv_html, priv_whl, priv_sdist, priv_src))
    return 0 if all_clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
