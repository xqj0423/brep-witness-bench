# Changelog

## 0.3.0 · 2026-12-27

- Add the optional `step-witness` extra with `cadparts-witness>=0.3.0` for current scoring. The adapter continues to invoke an external CLI and can use a separate STEP Witness environment.
- STEP Witness independently classified 24/24 in-scope blind specimens, with 12/12 defective parts detected and zero false positives among 12 good parts. Six separate probes (split planes, multiple chamfers, and split conical faces) all returned unsupported (exit 3). These are CAD verifier results for a single X-directed exterior chamfer on a one-shell planar extruded block, with established Y and Z supports.
- STEP Witness reports the angle guard `min(1e-9°, angle_tolerance_deg / 100)`. In the synthetic 6-, 9-, 12-, and 15-significant-digit direction sweep, 12 was the lowest tested precision that stayed inside the full 1e-9° guard throughout. Very small tolerances can tighten the guard below readback error. The sweep models direction quantization and excludes exporter-specific geometry and transformation errors.

- Pass optional directed exterior chamfer requirements, including the paired angle fields, through both STEP Witness v2 scoring paths. Verify the frozen public C05 drawing sidecar separately from the released dataset manifest.

## 0.2.0 · Release preparation

- **STEP Witness v2 adapter support & hardening**: Upgraded `brep_witness_bench.adapters.step_witness_adapter` and `brep-witness-bench baselines --step-witness-schema {1,2,both}` to support `cadparts-witness >=0.2.0` (`version: 2` Z-axis through, flat-bottom blind `+Z/-Z`, counterbored, and multi-stage stepped holes) plus optional no-volume (`holes_only_attribution`) breakdown. Hardened root path confinement across runner, adapter, and baselines, sanitized temporary batch stems, split coaxial stepped segments across solid septa (`gap > 1e-3 mm`; only merging contiguous segments with `gap <= 1e-3 mm`) while tightening thin-floor through-boundary detection (`1e-3 mm`), and made no-volume rerun errors fail loudly with non-zero CLI exit codes instead of reporting fabricated 0% rates.
- **External Private Holdout CLI & Strict Manifest Gate**: Added `verify_holdout_manifest` (mandatory `counts` validation, bidirectional disk-vs-manifest parity, duplicate ID & duplicate physical-path rejection, `part_id`/STEP-filename binding, corrupt-JSON catching, and complete early-exit schema), fail-closed `run_holdout_evaluation` (blocks scoring on any manifest failure, strips raw paths/stderr from redacted summaries, propagates external baseline/rerun failures to non-zero exit codes, and audits actual STEP header protocols), and `brep-witness-bench run-holdout`.
- **Private Blind Holdout (`private_holdout_v0.2`) Evaluation**: Built and froze 50 unseen models strictly outside the public tree (30 SOLIDWORKS 2026 standard parts passing `30/30` three-source arbitration + 20 boundary/adversarial/cross-exporter pairs across SOLIDWORKS STEP AP214/AP203, FreeCAD 26.3.0 AP214, and build123d 0.15.0 AP214) and committed the sanitized summary in `reports/holdout_v0.2_summary.json`. Exposed and documented the `HEQ01` (`+0.04 mm`) `SymDiff` scaling FP without retuning frozen `0.1.0` tolerances.
- **Refreshed `v0.2.0` Reports & Packaging Hardening**: Re-ran `reports/benchmark_results.json`, `reports/baselines_results.json`, and `reports/benchmark_report.html` live with `brep-witness-bench 0.2.0` and `cadparts-witness 0.2.0`. Hardened `scripts/build_release_candidate.py` to execute integrity checks, HTML generation, and privacy audits strictly from the exported Git HEAD source tree via isolated subprocess (zero working-tree mixing), enforce `twine check --strict` fail-closed, audit `.tar.gz` sdist privacy alongside wheel/ZIP/HTML/docs, and verify frozen `public_dev_v0.1` integrity read-only without mutating `benchmarks/dataset_manifest.json`.
- **Documentation & Tests**: Fixed bilingual README precision on Volume-Only (`14/27`) vs Volume+BBox (`12/27`) miss counts, archive filenames, `HEQ06` actual `STEP AP203` header protocol, primary-pass timing note, `run-holdout` fail-closed exit code note, and CI editable vs clean-room wheel evidence separation; expanded test suite to `66/66` pytest passing.

## 0.1.1 · 2026-12-26

- Restored true Python 3.10 compatibility (`(str, Enum)` replacing `StrEnum`, `timezone.utc` replacing `datetime.UTC`) and expanded CI matrix to 6 jobs (Ubuntu/Windows × Python 3.10/3.11/3.12).
- Hardened `.github/workflows/publish.yml` into isolated unprivileged `verify-artifacts` and OIDC-only `pypi-publish` jobs with all 5 GitHub Actions pinned to immutable commit SHAs.
- Added `[project.urls]`, updated SPDX license expression to `Apache-2.0 AND CC-BY-4.0`, and clarified PyPI wheel vs dataset archive separation in bilingual READMEs.

## 0.1.0 · 2026-12-26

- Initial public release of BRep Witness Benchmark (`public_dev_v0.1`: 62 STEP models + 5 AI Agent tasks + 5 synthetic B-Rep regressions), independent Open CASCADE verifier (`brep-witness-bench`), and STEP Witness v1 baseline adapter.
