"""Benchmark suite execution and confusion-matrix analytics.

Strictly defines error models as POSITIVE (expected_is_error=True) and valid or
geometrically equivalent models as NEGATIVE (expected_is_error=False).
"""

from __future__ import annotations

import hashlib
import json
import math
import platform
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from brep_witness_bench import __version__
from brep_witness_bench.models import PartSpecification, ToleranceSpec, Verdict
from brep_witness_bench.validator import compare_step_files, validate_step_against_spec


def _compute_prf(tp: int, fp: int, tn: int, fn: int) -> dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (
        (2.0 * precision * recall / (precision + recall))
        if (precision is not None and recall is not None and (precision + recall) > 0)
        else None
    )
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1_score": round(f1, 4) if f1 is not None else None,
    }


def _collect_env_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "bwb_version": __version__,
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
    }
    for mod_name in ("OCP", "numpy", "scipy", "pydantic", "trimesh"):
        try:
            m = __import__(mod_name)
            info[f"{mod_name.lower()}_version"] = getattr(m, "__version__", "installed")
        except Exception:
            info[f"{mod_name.lower()}_version"] = "not_installed"
    try:
        from importlib.metadata import version as pkg_version
        info["ocp_package_version"] = pkg_version("cadquery-ocp")
    except Exception:
        pass
    return info


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


FROZEN_PROTOCOL_VERSION = "0.1.0"
STANDARD_CATEGORIES = (
    "primitives",
    "holes",
    "fillets",
    "patterns",
    "mechanical",
    "discrimination",
)
EXPECTED_STANDARD_COUNT = 30
EXPECTED_ADVERSARIAL_COUNT = 32
EXPECTED_POSITIVE_COUNT = 27
EXPECTED_NEGATIVE_COUNT = 5
EXPECTED_AGENT_TASK_COUNT = 5
EXPECTED_TOTAL_HASHES = EXPECTED_STANDARD_COUNT * 3 + EXPECTED_ADVERSARIAL_COUNT * 2 + EXPECTED_AGENT_TASK_COUNT


def _is_sha256_hex(val: Any) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdefABCDEF" for c in val)


def _resolve_within_root(root: Path, rel: Any, *, allow_benchmarks_prefix: bool = True) -> tuple[Path | None, str | None]:
    """Resolve a manifest-relative path strictly inside `root`. Never consults `root.parent` or sibling dirs."""
    if not isinstance(rel, str) or not rel.strip():
        return None, "empty_or_non_string_path"
    rel_norm = rel.replace("\\", "/").strip()
    if rel_norm.startswith("/") or (len(rel_norm) >= 2 and rel_norm[1] == ":"):
        return None, f"absolute_path_rejected:{rel_norm}"
    if allow_benchmarks_prefix and rel_norm.startswith("benchmarks/"):
        sub = rel_norm[len("benchmarks/") :]
    else:
        sub = rel_norm
    parts = [p for p in sub.split("/") if p != ""]
    if not parts or any(p in ("..", ".") for p in parts):
        return None, f"traversal_path_rejected:{rel_norm}"
    candidate = (root / Path(*parts)).resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError:
        return None, f"path_escapes_root:{rel_norm}"
    if candidate == root:
        return None, f"path_equals_root:{rel_norm}"
    return candidate, None


def verify_dataset_integrity(
    benchmarks_dir: Path | str, *, sealed_scoring_inputs: dict[str, bytes] | None = None
) -> dict[str, Any]:
    """Strictly verify frozen dataset_manifest.json schema, counts, labels, hashes, discovered set, and three-source truth."""
    if sealed_scoring_inputs is not None:
        sealed_scoring_inputs.clear()  # output only, including all early-failure paths
    root = Path(benchmarks_dir).resolve()
    manifest_path = (root / "dataset_manifest.json").resolve(strict=False)
    errors: list[str] = []

    if not root.is_dir():
        return {
            "ok": False,
            "benchmarks_dir": root.name,
            "expected_standard_count": EXPECTED_STANDARD_COUNT,
            "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
            "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
            "checked_hashes": 0,
            "checked_three_source_parts": 0,
            "error_count": 1,
            "errors": ["benchmarks_dir_not_found"],
        }

    try:
        manifest_path.relative_to(root)
    except ValueError:
        return {
            "ok": False,
            "benchmarks_dir": root.name,
            "expected_standard_count": EXPECTED_STANDARD_COUNT,
            "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
            "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
            "checked_hashes": 0,
            "checked_three_source_parts": 0,
            "error_count": 1,
            "errors": ["manifest_symlink_escapes_root"],
        }

    if not manifest_path.is_file():
        return {
            "ok": False,
            "benchmarks_dir": root.name,
            "expected_standard_count": EXPECTED_STANDARD_COUNT,
            "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
            "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
            "checked_hashes": 0,
            "checked_three_source_parts": 0,
            "error_count": 1,
            "errors": ["missing_dataset_manifest_json"],
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "ok": False,
            "benchmarks_dir": root.name,
            "expected_standard_count": EXPECTED_STANDARD_COUNT,
            "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
            "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
            "checked_hashes": 0,
            "checked_three_source_parts": 0,
            "error_count": 1,
            "errors": [f"invalid_manifest_json:{type(exc).__name__}"],
        }

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "benchmarks_dir": root.name,
            "expected_standard_count": EXPECTED_STANDARD_COUNT,
            "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
            "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
            "checked_hashes": 0,
            "checked_three_source_parts": 0,
            "error_count": 1,
            "errors": ["manifest_root_must_be_object"],
        }

    # 0. Frozen top-level metadata & split counts
    if manifest.get("protocol_version") != FROZEN_PROTOCOL_VERSION:
        errors.append(
            f"invalid_protocol_version:expected={FROZEN_PROTOCOL_VERSION},actual={manifest.get('protocol_version')}"
        )
    for req_top in ("benchmark_name", "package_name"):
        if not isinstance(manifest.get(req_top), str) or not manifest[req_top].strip():
            errors.append(f"missing_or_invalid_top_field:{req_top}")

    splits = manifest.get("splits")
    pub_split = splits.get("public_dev_v0.1") if isinstance(splits, dict) else None
    if not isinstance(pub_split, dict):
        errors.append("missing_or_invalid_splits_public_dev_v0.1")
    else:
        for field, expected_val in (
            ("standard_parts_count", EXPECTED_STANDARD_COUNT),
            ("adversarial_and_paired_count", EXPECTED_ADVERSARIAL_COUNT),
            ("positive_error_count", EXPECTED_POSITIVE_COUNT),
            ("negative_equivalent_count", EXPECTED_NEGATIVE_COUNT),
            ("agent_tasks_count", EXPECTED_AGENT_TASK_COUNT),
        ):
            actual_val = pub_split.get(field)
            if type(actual_val) is not int or actual_val != expected_val:
                errors.append(f"split_count_mismatch:{field}:expected={expected_val},actual={actual_val}")

    raw_std = manifest.get("standard_parts")
    raw_adv = manifest.get("adversarial_cases")
    raw_tasks = manifest.get("agent_tasks")
    if not isinstance(raw_std, list):
        errors.append("missing_or_invalid_standard_parts_list")
        raw_std = []
    if not isinstance(raw_adv, list):
        errors.append("missing_or_invalid_adversarial_cases_list")
        raw_adv = []
    if not isinstance(raw_tasks, list):
        errors.append("missing_or_invalid_agent_tasks_list")
        raw_tasks = []

    if len(raw_std) != EXPECTED_STANDARD_COUNT:
        errors.append(f"standard_parts_count_mismatch:expected={EXPECTED_STANDARD_COUNT},actual={len(raw_std)}")
    if len(raw_adv) != EXPECTED_ADVERSARIAL_COUNT:
        errors.append(f"adversarial_cases_count_mismatch:expected={EXPECTED_ADVERSARIAL_COUNT},actual={len(raw_adv)}")
    if len(raw_tasks) != EXPECTED_AGENT_TASK_COUNT:
        errors.append(f"agent_tasks_count_mismatch:expected={EXPECTED_AGENT_TASK_COUNT},actual={len(raw_tasks)}")

    checked_hashes = 0
    checked_three_source = 0

    # 1. Verify standard parts: schema, uniqueness, strict root-confined paths, SHA-256, labels, and three-source truth
    manifest_std_ids: set[str] = set()
    manifest_std_dirs: set[str] = set()
    req_std_fields = (
        "part_id",
        "category",
        "split",
        "license",
        "step_relpath",
        "step_sha256",
        "spec_sha256",
        "ground_truth_sha256",
    )
    for idx, entry in enumerate(raw_std):
        if not isinstance(entry, dict):
            errors.append(f"invalid_standard_entry_type:index={idx}")
            continue
        missing_fields = [f for f in req_std_fields if f not in entry]
        if missing_fields:
            errors.append(f"missing_standard_fields:index={idx}:{','.join(missing_fields)}")
            continue

        pid = entry["part_id"]
        cat = entry["category"]
        if not isinstance(pid, str) or not pid.strip():
            errors.append(f"invalid_standard_part_id:index={idx}")
            continue
        if pid in manifest_std_ids:
            errors.append(f"duplicate_standard_part_id:{pid}")
            continue
        manifest_std_ids.add(pid)

        if cat not in STANDARD_CATEGORIES:
            errors.append(f"invalid_standard_category:{pid}:{cat}")
        if entry["split"] != "public_dev_v0.1":
            errors.append(f"invalid_standard_split:{pid}:{entry['split']}")
        if not isinstance(entry["license"], str) or not entry["license"].strip():
            errors.append(f"invalid_standard_license:{pid}")

        step_p, path_err = _resolve_within_root(root, entry["step_relpath"])
        if path_err is not None or step_p is None:
            errors.append(f"invalid_standard_path:{pid}:{path_err}")
            continue

        pdir = step_p.parent
        rel_dir = pdir.relative_to(root).as_posix()
        manifest_std_dirs.add(rel_dir)
        expected_prefix = f"{cat}/"
        if not rel_dir.startswith(expected_prefix):
            errors.append(f"standard_category_dir_mismatch:{pid}:category={cat},dir={rel_dir}")

        spec_p = pdir / "specification.json"
        gt_p = pdir / "ground_truth.json"

        for label, fp, exp_h in (
            ("step", step_p, entry["step_sha256"]),
            ("spec", spec_p, entry["spec_sha256"]),
            ("ground_truth", gt_p, entry["ground_truth_sha256"]),
        ):
            if not _is_sha256_hex(exp_h):
                errors.append(f"invalid_sha256_format:{pid}:{label}")
                continue
            if not fp.is_file():
                errors.append(f"missing:{pid}:{label}")
            else:
                checked_hashes += 1
                if _sha256_file(fp) != exp_h.lower():
                    errors.append(f"sha256_mismatch:{pid}:{label}")

        # Three-source consistency check & label verification (Rule A & B from BENCHMARK_PROTOCOL.md)
        if gt_p.is_file() and spec_p.is_file():
            checked_three_source += 1
            try:
                spec_obj = json.loads(spec_p.read_text(encoding="utf-8"))
                gt = json.loads(gt_p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"invalid_part_json:{pid}:{type(exc).__name__}")
                continue

            if spec_obj.get("part_id") != pid:
                errors.append(f"spec_part_id_mismatch:{pid}:actual={spec_obj.get('part_id')}")
            if spec_obj.get("category") != cat:
                errors.append(f"spec_category_mismatch:{pid}:expected={cat},actual={spec_obj.get('category')}")
            if gt.get("part_id") != pid:
                errors.append(f"gt_part_id_mismatch:{pid}:actual={gt.get('part_id')}")

            tol = ToleranceSpec.model_validate(gt.get("tolerances", {}))
            th = gt.get("analytical_theory", {})
            sw = gt.get("solidworks_measured", {})
            ocp = gt.get("ocp_independent", {})

            th_v = th.get("volume_mm3", {}).get("value")
            sw_v = sw.get("volume_mm3", {}).get("value")
            ocp_v = ocp.get("volume_mm3", {}).get("value")
            if th_v is not None:
                v_tol = max(tol.volume_abs_mm3, abs(float(th_v)) * tol.volume_rel)
                if sw_v is None or abs(float(sw_v) - float(th_v)) > v_tol:
                    errors.append(f"three_source_vol_conflict_sw:{pid}:sw={sw_v},th={th_v}")
                if ocp_v is None or abs(float(ocp_v) - float(th_v)) > v_tol:
                    errors.append(f"three_source_vol_conflict_ocp:{pid}:ocp={ocp_v},th={th_v}")

            th_a = th.get("surface_area_mm2", {}).get("value")
            sw_a = sw.get("surface_area_mm2", {}).get("value")
            ocp_a = ocp.get("surface_area_mm2", {}).get("value")
            if th_a is not None:
                a_tol = max(tol.surface_area_abs_mm2, abs(float(th_a)) * tol.surface_area_rel)
                if sw_a is None or abs(float(sw_a) - float(th_a)) > a_tol:
                    errors.append(f"three_source_area_conflict_sw:{pid}:sw={sw_a},th={th_a}")
                if ocp_a is None or abs(float(ocp_a) - float(th_a)) > a_tol:
                    errors.append(f"three_source_area_conflict_ocp:{pid}:ocp={ocp_a},th={th_a}")

            th_c = th.get("centroid_mm", {}).get("value")
            sw_c = sw.get("centroid_mm", {}).get("value")
            ocp_c = ocp.get("centroid_mm", {}).get("value")
            if th_c is not None:
                if sw_c is None or math.dist(th_c, sw_c) > tol.centroid_mm:
                    errors.append(f"three_source_centroid_conflict_sw:{pid}")
                if ocp_c is None or math.dist(th_c, ocp_c) > tol.centroid_mm:
                    errors.append(f"three_source_centroid_conflict_ocp:{pid}")

    # 2. Verify adversarial & paired cases: schema, uniqueness, 27 pos / 5 neg labels, paths, SHA-256, case_meta sync
    manifest_adv_ids: set[str] = set()
    manifest_adv_dirs: set[str] = set()
    pos_count = 0
    neg_count = 0
    req_adv_fields = (
        "case_id",
        "suite_group",
        "error_category",
        "expected_is_error",
        "split",
        "license",
        "step_relpath",
        "step_sha256",
        "meta_sha256",
    )
    for idx, entry in enumerate(raw_adv):
        if not isinstance(entry, dict):
            errors.append(f"invalid_adversarial_entry_type:index={idx}")
            continue
        missing_fields = [f for f in req_adv_fields if f not in entry]
        if missing_fields:
            errors.append(f"missing_adversarial_fields:index={idx}:{','.join(missing_fields)}")
            continue

        cid = entry["case_id"]
        if not isinstance(cid, str) or not cid.strip():
            errors.append(f"invalid_adversarial_case_id:index={idx}")
            continue
        if cid in manifest_adv_ids:
            errors.append(f"duplicate_adversarial_case_id:{cid}")
            continue
        if cid in manifest_std_ids:
            errors.append(f"id_collision_std_vs_adv:{cid}")
        manifest_adv_ids.add(cid)

        suite_group = entry["suite_group"]
        if suite_group not in ("adversarial", "discrimination"):
            errors.append(f"invalid_suite_group:{cid}:{suite_group}")
        if not isinstance(entry["error_category"], str) or not entry["error_category"].strip():
            errors.append(f"invalid_error_category:{cid}")
        if type(entry["expected_is_error"]) is not bool:
            errors.append(f"invalid_expected_is_error_type:{cid}")
        else:
            if entry["expected_is_error"]:
                pos_count += 1
            else:
                neg_count += 1
        if entry["split"] != "public_dev_v0.1":
            errors.append(f"invalid_adversarial_split:{cid}:{entry['split']}")
        if not isinstance(entry["license"], str) or not entry["license"].strip():
            errors.append(f"invalid_adversarial_license:{cid}")

        step_p, path_err = _resolve_within_root(root, entry["step_relpath"])
        if path_err is not None or step_p is None:
            errors.append(f"invalid_adversarial_path:{cid}:{path_err}")
            continue

        cdir = step_p.parent
        rel_dir = cdir.relative_to(root).as_posix()
        manifest_adv_dirs.add(rel_dir)
        if not rel_dir.startswith(f"{suite_group}/"):
            errors.append(f"adversarial_group_dir_mismatch:{cid}:group={suite_group},dir={rel_dir}")

        meta_p = cdir / "case_meta.json"
        for label, fp, exp_h in (
            ("step", step_p, entry["step_sha256"]),
            ("case_meta", meta_p, entry["meta_sha256"]),
        ):
            if not _is_sha256_hex(exp_h):
                errors.append(f"invalid_sha256_format:{cid}:{label}")
                continue
            if not fp.is_file():
                errors.append(f"missing:{cid}:{label}")
            else:
                checked_hashes += 1
                if _sha256_file(fp) != exp_h.lower():
                    errors.append(f"sha256_mismatch:{cid}:{label}")

        if meta_p.is_file():
            try:
                meta_obj = json.loads(meta_p.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"invalid_case_meta_json:{cid}:{type(exc).__name__}")
                continue
            if meta_obj.get("case_id") != cid:
                errors.append(f"case_meta_id_mismatch:{cid}:actual={meta_obj.get('case_id')}")
            if type(meta_obj.get("expected_is_error")) is not bool or meta_obj.get("expected_is_error") != entry["expected_is_error"]:
                errors.append(
                    f"case_meta_label_mismatch:{cid}:manifest={entry['expected_is_error']},meta={meta_obj.get('expected_is_error')}"
                )
            if meta_obj.get("error_category") != entry["error_category"]:
                errors.append(f"case_meta_error_category_mismatch:{cid}")
            if meta_obj.get("suite_group", "adversarial") != suite_group:
                errors.append(f"case_meta_suite_group_mismatch:{cid}")
            ref_p, ref_err = _resolve_within_root(root, meta_obj.get("reference_step_relpath"), allow_benchmarks_prefix=False)
            if ref_err is not None or ref_p is None or not ref_p.is_file():
                errors.append(f"invalid_or_missing_reference_step:{cid}:{ref_err or meta_obj.get('reference_step_relpath')}")

    if pos_count != EXPECTED_POSITIVE_COUNT:
        errors.append(f"positive_label_count_mismatch:expected={EXPECTED_POSITIVE_COUNT},actual={pos_count}")
    if neg_count != EXPECTED_NEGATIVE_COUNT:
        errors.append(f"negative_label_count_mismatch:expected={EXPECTED_NEGATIVE_COUNT},actual={neg_count}")

    # 3. Verify agent tasks: schema, uniqueness, root-confined path, SHA-256, JSON task_id match
    manifest_task_ids: set[str] = set()
    manifest_task_files: set[str] = set()
    req_task_fields = ("task_id", "difficulty", "split", "license", "relpath", "sha256")
    for idx, entry in enumerate(raw_tasks):
        if not isinstance(entry, dict):
            errors.append(f"invalid_agent_task_entry_type:index={idx}")
            continue
        missing_fields = [f for f in req_task_fields if f not in entry]
        if missing_fields:
            errors.append(f"missing_agent_task_fields:index={idx}:{','.join(missing_fields)}")
            continue

        tid = entry["task_id"]
        if not isinstance(tid, str) or not tid.strip():
            errors.append(f"invalid_agent_task_id:index={idx}")
            continue
        if tid in manifest_task_ids:
            errors.append(f"duplicate_agent_task_id:{tid}")
            continue
        manifest_task_ids.add(tid)
        if entry["split"] != "public_dev_v0.1":
            errors.append(f"invalid_agent_task_split:{tid}:{entry['split']}")
        if not isinstance(entry["difficulty"], str) or not entry["difficulty"].strip():
            errors.append(f"invalid_agent_task_difficulty:{tid}")
        if not isinstance(entry["license"], str) or not entry["license"].strip():
            errors.append(f"invalid_agent_task_license:{tid}")

        tp, path_err = _resolve_within_root(root, entry["relpath"])
        if path_err is not None or tp is None:
            errors.append(f"invalid_agent_task_path:{tid}:{path_err}")
            continue

        manifest_task_files.add(tp.relative_to(root).as_posix())
        if not _is_sha256_hex(entry["sha256"]):
            errors.append(f"invalid_sha256_format:{tid}:agent_task")
            continue
        if not tp.is_file():
            errors.append(f"missing:{tid}:agent_task")
        else:
            checked_hashes += 1
            if _sha256_file(tp) != entry["sha256"].lower():
                errors.append(f"sha256_mismatch:{tid}:agent_task")
            try:
                t_obj = json.loads(tp.read_text(encoding="utf-8"))
                if t_obj.get("task_id") != tid:
                    errors.append(f"agent_task_id_mismatch:{tid}:actual={t_obj.get('task_id')}")
            except Exception as exc:
                errors.append(f"invalid_agent_task_json:{tid}:{type(exc).__name__}")

    # 4. Exact discovered-set reconciliation inside `root` (catches both missing AND extra undocumented dirs/tasks!)
    allowed_top_dirs = set(STANDARD_CATEGORIES) | {"adversarial", "agent_tasks"}
    for child in sorted(root.iterdir()):
        if child.is_dir() and child.name not in allowed_top_dirs:
            errors.append(f"unexpected_top_level_dir:{child.name}")

    discovered_std_dirs: set[str] = set()
    discovered_adv_dirs: set[str] = set()
    for cat in STANDARD_CATEGORIES:
        cat_dir = root / cat
        if not cat_dir.is_dir():
            continue
        for sub in sorted(cat_dir.iterdir()):
            if not sub.is_dir():
                continue
            rel = sub.relative_to(root).as_posix()
            if cat == "discrimination" and (sub / "case_meta.json").is_file() and not (sub / "specification.json").is_file():
                discovered_adv_dirs.add(rel)
            else:
                discovered_std_dirs.add(rel)

    adv_root = root / "adversarial"
    if adv_root.is_dir():
        for sub in sorted(adv_root.iterdir()):
            if sub.is_dir():
                discovered_adv_dirs.add(sub.relative_to(root).as_posix())
        for meta_p in sorted(adv_root.rglob("case_meta.json")):
            discovered_adv_dirs.add(meta_p.parent.relative_to(root).as_posix())

    discovered_task_files: set[str] = set()
    tasks_root = root / "agent_tasks"
    if tasks_root.is_dir():
        for item in sorted(tasks_root.rglob("*")):
            if item.is_file():
                discovered_task_files.add(item.relative_to(root).as_posix())

    for extra in sorted(discovered_std_dirs - manifest_std_dirs):
        errors.append(f"extra_undocumented_standard_dir:{extra}")
    for missing_d in sorted(manifest_std_dirs - discovered_std_dirs):
        errors.append(f"missing_discovered_standard_dir:{missing_d}")
    for extra in sorted(discovered_adv_dirs - manifest_adv_dirs):
        errors.append(f"extra_undocumented_adversarial_dir:{extra}")
    for missing_d in sorted(manifest_adv_dirs - discovered_adv_dirs):
        errors.append(f"missing_discovered_adversarial_dir:{missing_d}")
    for extra in sorted(discovered_task_files - manifest_task_files):
        errors.append(f"extra_undocumented_agent_task:{extra}")
    for missing_t in sorted(manifest_task_files - discovered_task_files):
        errors.append(f"missing_discovered_agent_task:{missing_t}")

    if checked_hashes != EXPECTED_TOTAL_HASHES:
        errors.append(f"checked_hashes_mismatch:expected={EXPECTED_TOTAL_HASHES},actual={checked_hashes}")
    if checked_three_source != EXPECTED_STANDARD_COUNT:
        errors.append(
            f"checked_three_source_mismatch:expected={EXPECTED_STANDARD_COUNT},actual={checked_three_source}"
        )

    from .scoring_inputs import ScoringInputError, verify_scoring_sidecars

    scoring_inputs: dict[str, bytes] = {}
    try:
        scoring_inputs = verify_scoring_sidecars(benchmarks_dir, strict=True)
    except ScoringInputError as exc:
        errors.append(str(exc))
    if sealed_scoring_inputs is not None and not errors:
        sealed_scoring_inputs.update(scoring_inputs)

    return {
        "ok": len(errors) == 0,
        "benchmarks_dir": root.name,
        "protocol_version": manifest.get("protocol_version"),
        "expected_standard_count": EXPECTED_STANDARD_COUNT,
        "expected_adversarial_count": EXPECTED_ADVERSARIAL_COUNT,
        "expected_positive_count": EXPECTED_POSITIVE_COUNT,
        "expected_negative_count": EXPECTED_NEGATIVE_COUNT,
        "expected_agent_task_count": EXPECTED_AGENT_TASK_COUNT,
        "discovered_standard_count": len(discovered_std_dirs),
        "discovered_adversarial_count": len(discovered_adv_dirs),
        "discovered_agent_task_count": len(discovered_task_files),
        "manifest_positive_count": pos_count,
        "manifest_negative_count": neg_count,
        "checked_hashes": checked_hashes,
        "checked_scoring_inputs": len(scoring_inputs),
        "checked_three_source_parts": checked_three_source,
        "error_count": len(errors),
        "errors": errors,
    }


def run_benchmark_suite(
    benchmarks_dir: Path | str,
    suite: str = "all",
    minimal_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Run validation across standard benchmark cases and detection across adversarial/paired cases."""
    t_start = time.perf_counter()
    root = Path(benchmarks_dir).resolve()

    standard_dirs = ["primitives", "holes", "fillets", "patterns", "mechanical", "discrimination"]
    standard_results: list[dict[str, Any]] = []
    adversarial_results: list[dict[str, Any]] = []

    run_standard = suite in ("all", "standard", "minimal") or suite in standard_dirs
    run_adv = suite in ("all", "adversarial", "discrimination", "minimal")

    # 1. Validate standard benchmark parts against their specification.json
    if run_standard:
        target_cats = [suite] if suite in standard_dirs else standard_dirs
        for cat in target_cats:
            cat_dir = root / cat
            if not cat_dir.is_dir():
                continue
            for part_dir in sorted(cat_dir.iterdir()):
                if not part_dir.is_dir():
                    continue
                spec_path = part_dir / "specification.json"
                if not spec_path.is_file():
                    if (part_dir / "case_meta.json").is_file():
                        # Discrimination decoy directory handled in adversarial/discrimination phase
                        continue
                    if minimal_ids is not None and part_dir.name not in minimal_ids:
                        continue
                    standard_results.append(
                        {
                            "part_id": part_dir.name,
                            "name": part_dir.name,
                            "category": cat,
                            "test_purpose": "",
                            "step_relpath": "",
                            "preview_relpath": None,
                            "verdict": Verdict.FAIL.value,
                            "failed_checks": ["missing_specification_json"],
                            "not_verified_checks": [],
                            "elapsed_ms": 0.0,
                            "checks": [],
                            "inspection": None,
                            "ground_truth_summary": None,
                        }
                    )
                    continue
                try:
                    spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
                except Exception as exc:
                    standard_results.append(
                        {
                            "part_id": part_dir.name,
                            "name": part_dir.name,
                            "category": cat,
                            "test_purpose": "",
                            "step_relpath": "",
                            "preview_relpath": None,
                            "verdict": Verdict.NOT_VERIFIED.value,
                            "failed_checks": [],
                            "not_verified_checks": [f"invalid_specification_json:{type(exc).__name__}"],
                            "elapsed_ms": 0.0,
                            "checks": [],
                            "inspection": None,
                            "ground_truth_summary": None,
                        }
                    )
                    continue
                part_id = str(spec_data.get("part_id", part_dir.name))
                if minimal_ids is not None and part_id not in minimal_ids:
                    continue
                step_path, step_err = _resolve_within_root(
                    part_dir, f"{part_id}.step", allow_benchmarks_prefix=False
                )
                if step_err is None and step_path is not None:
                    try:
                        step_path.relative_to(root)
                        if step_path.parent != part_dir.resolve():
                            step_err = f"step_leaves_part_dir:{part_id}"
                    except ValueError:
                        step_err = f"step_escapes_root:{part_id}"
                if step_err is not None or step_path is None or not step_path.is_file():
                    standard_results.append(
                        {
                            "part_id": part_id,
                            "name": spec_data.get("name", part_id),
                            "category": spec_data.get("category", cat),
                            "test_purpose": spec_data.get("test_purpose", ""),
                            "step_relpath": "",
                            "preview_relpath": None,
                            "verdict": Verdict.NOT_VERIFIED.value if step_err else Verdict.FAIL.value,
                            "failed_checks": [] if step_err else ["missing_step_file"],
                            "not_verified_checks": [step_err] if step_err else [],
                            "elapsed_ms": 0.0,
                            "checks": [],
                            "inspection": None,
                            "ground_truth_summary": None,
                        }
                    )
                    continue

                val = validate_step_against_spec(step_path, spec_path)
                gt_path = part_dir / "ground_truth.json"
                gt_data = None
                if gt_path.is_file():
                    try:
                        gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
                    except Exception:
                        gt_data = None
                preview_path = part_dir / "preview.png"

                standard_results.append(
                    {
                        "part_id": part_id,
                        "name": spec_data.get("name", part_id),
                        "category": spec_data.get("category", cat),
                        "test_purpose": spec_data.get("test_purpose", ""),
                        "step_relpath": str(step_path.relative_to(root)).replace("\\", "/"),
                        "preview_relpath": (
                            str(preview_path.relative_to(root)).replace("\\", "/")
                            if preview_path.is_file()
                            else None
                        ),
                        "verdict": val.verdict.value,
                        "failed_checks": val.failed_checks,
                        "not_verified_checks": val.not_verified_checks,
                        "elapsed_ms": val.elapsed_ms,
                        "checks": [c.model_dump() for c in val.checks],
                        "inspection": val.inspection.model_dump(),
                        "ground_truth_summary": (
                            {
                                "analytical_volume_mm3": gt_data.get("analytical_theory", {})
                                .get("volume_mm3", {})
                                .get("value"),
                                "sw_volume_mm3": gt_data.get("solidworks_measured", {})
                                .get("volume_mm3", {})
                                .get("value"),
                                "ocp_volume_mm3": round(val.inspection.volume_mm3, 4),
                                "not_verified_fields": gt_data.get("not_verified_fields", []),
                            }
                            if gt_data
                            else None
                        ),
                    }
                )

    # 2. Evaluate adversarial error models + equivalent (true negative) models + Group F decoys
    if run_adv:
        manifest_paths: list[Path] = []
        adv_dir = root / "adversarial"
        if adv_dir.is_dir():
            manifest_paths.extend(sorted(adv_dir.rglob("case_meta.json")))
        disc_dir = root / "discrimination"
        if disc_dir.is_dir():
            manifest_paths.extend(sorted(disc_dir.rglob("case_meta.json")))

        for meta_path in manifest_paths:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            case_id = meta["case_id"]
            if minimal_ids is not None and case_id not in minimal_ids:
                continue
            if suite == "discrimination" and meta.get("suite_group") != "discrimination":
                continue

            cand_step = (meta_path.parent / meta["candidate_step"]).resolve(strict=False)
            ref_step_resolved, ref_path_err = _resolve_within_root(
                root, meta.get("reference_step_relpath"), allow_benchmarks_prefix=False
            )
            cand_in_root = True
            try:
                cand_step.relative_to(root)
            except ValueError:
                cand_in_root = False
            ref_step = ref_step_resolved if ref_step_resolved is not None else (root / "__invalid_ref__")
            if (not cand_in_root) or (ref_path_err is not None) or (not cand_step.is_file()) or (not ref_step.is_file()):
                missing = []
                if not cand_in_root:
                    missing.append(f"candidate_step_escapes_root:{meta['candidate_step']}")
                elif not cand_step.is_file():
                    missing.append(f"missing_candidate_step:{cand_step.name}")
                if ref_path_err is not None:
                    missing.append(f"reference_step_invalid:{ref_path_err}")
                elif not ref_step.is_file():
                    missing.append(f"missing_reference_step:{meta['reference_step_relpath']}")
                adversarial_results.append(
                    {
                        "case_id": case_id,
                        "name": meta.get("name", case_id),
                        "error_category": meta["error_category"],
                        "suite_group": meta.get("suite_group", "adversarial"),
                        "expected_is_error": bool(meta["expected_is_error"]),
                        "description": meta.get("description", ""),
                        "reference_step_relpath": meta["reference_step_relpath"],
                        "candidate_step_relpath": str(cand_step.relative_to(root)).replace("\\", "/"),
                        "preview_relpath": None,
                        "ref_preview_relpath": None,
                        "predicted_is_error": None,
                        "verdict": Verdict.NOT_VERIFIED.value,
                        "outcome": "NOT_VERIFIED",
                        "volume_diff_mm3": None,
                        "surface_area_diff_mm2": None,
                        "centroid_distance_mm": None,
                        "bbox_max_diff_mm": None,
                        "symmetric_diff_volume_mm3": None,
                        "boolean_iou": None,
                        "hausdorff_distance_mm": None,
                        "mean_surface_distance_mm": None,
                        "max_hole_center_err_mm": None,
                        "reasons": missing,
                        "rigid_alignment_diagnostic": None,
                        "elapsed_ms": 0.0,
                    }
                )
                continue

            # Tolerances come from reference part's specification.json (strict, unbiased!)
            ref_spec_path = ref_step.parent / "specification.json"
            tol = ToleranceSpec()
            if ref_spec_path.is_file():
                ref_spec = PartSpecification.model_validate(
                    json.loads(ref_spec_path.read_text(encoding="utf-8"))
                )
                tol = ref_spec.tolerances

            # Pure geometric comparison in STRICT coordinate mode (no filename/ID leakage!)
            cmp_strict = compare_step_files(ref_step, cand_step, tolerances=tol, allow_rigid_alignment=False)

            expected_is_error = bool(meta["expected_is_error"])
            predicted_is_error = cmp_strict.verdict == Verdict.FAIL

            if cmp_strict.verdict == Verdict.NOT_VERIFIED:
                outcome = "NOT_VERIFIED"
            elif expected_is_error and predicted_is_error:
                outcome = "TP"
            elif (not expected_is_error) and predicted_is_error:
                outcome = "FP"
            elif (not expected_is_error) and (not predicted_is_error):
                outcome = "TN"
            else:
                outcome = "FN"

            # Optional secondary diagnostic with rigid alignment for coordinate/rotation errors
            aligned_note = None
            if meta.get("error_category") in ("coordinate_rotation", "mirror_direction"):
                cmp_al = compare_step_files(ref_step, cand_step, tolerances=tol, allow_rigid_alignment=True)
                aligned_note = {
                    "aligned_pass": cmp_al.aligned_pass,
                    "rotation_deg": cmp_al.alignment.rotation_deg,
                    "translation_mm": cmp_al.alignment.translation_mm,
                }

            preview_path = meta_path.parent / "preview.png"
            ref_preview_path = ref_step.parent / "preview.png"

            adversarial_results.append(
                {
                    "case_id": case_id,
                    "name": meta.get("name", case_id),
                    "error_category": meta["error_category"],
                    "suite_group": meta.get("suite_group", "adversarial"),
                    "expected_is_error": expected_is_error,
                    "description": meta.get("description", ""),
                    "reference_step_relpath": meta["reference_step_relpath"],
                    "candidate_step_relpath": str(cand_step.relative_to(root)).replace("\\", "/"),
                    "preview_relpath": (
                        str(preview_path.relative_to(root)).replace("\\", "/")
                        if preview_path.is_file()
                        else None
                    ),
                    "ref_preview_relpath": (
                        str(ref_preview_path.relative_to(root)).replace("\\", "/")
                        if ref_preview_path.is_file()
                        else None
                    ),
                    "predicted_is_error": predicted_is_error,
                    "verdict": cmp_strict.verdict.value,
                    "outcome": outcome,
                    "volume_diff_mm3": cmp_strict.volume_diff_mm3,
                    "surface_area_diff_mm2": cmp_strict.surface_area_diff_mm2,
                    "centroid_distance_mm": cmp_strict.centroid_distance_mm,
                    "bbox_max_diff_mm": cmp_strict.bbox_max_diff_mm,
                    "symmetric_diff_volume_mm3": cmp_strict.symmetric_diff_volume_mm3,
                    "boolean_iou": cmp_strict.boolean_iou,
                    "hausdorff_distance_mm": cmp_strict.hausdorff_distance_mm,
                    "mean_surface_distance_mm": cmp_strict.mean_surface_distance_mm,
                    "max_hole_center_err_mm": cmp_strict.max_hole_center_err_mm,
                    "reasons": cmp_strict.reasons,
                    "rigid_alignment_diagnostic": aligned_note,
                    "elapsed_ms": cmp_strict.elapsed_ms,
                }
            )

    # Aggregate statistics
    std_pass = sum(1 for r in standard_results if r["verdict"] == "PASS")
    std_fail = sum(1 for r in standard_results if r["verdict"] == "FAIL")
    std_nv = sum(1 for r in standard_results if r["verdict"] == "NOT_VERIFIED")

    tp = sum(1 for r in adversarial_results if r["outcome"] == "TP")
    fp = sum(1 for r in adversarial_results if r["outcome"] == "FP")
    tn = sum(1 for r in adversarial_results if r["outcome"] == "TN")
    fn = sum(1 for r in adversarial_results if r["outcome"] == "FN")
    adv_nv = sum(1 for r in adversarial_results if r["outcome"] == "NOT_VERIFIED")

    per_cat: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0, "total_ms": 0}
    )
    for r in adversarial_results:
        c = per_cat[r["error_category"]]
        out = r["outcome"]
        if out == "TP":
            c["tp"] += 1
        elif out == "FP":
            c["fp"] += 1
        elif out == "TN":
            c["tn"] += 1
        elif out == "FN":
            c["fn"] += 1
        else:
            c["not_verified"] += 1
        c["total_ms"] += r["elapsed_ms"]

    per_category_metrics = {}
    for cat, counts in sorted(per_cat.items()):
        m = _compute_prf(counts["tp"], counts["fp"], counts["tn"], counts["fn"])
        m["not_verified"] = counts["not_verified"]
        n_cat = counts["tp"] + counts["fp"] + counts["tn"] + counts["fn"] + counts["not_verified"]
        m["count"] = n_cat
        m["avg_elapsed_ms"] = round(counts["total_ms"] / max(1, n_cat), 2)
        per_category_metrics[cat] = m

    overall_adv = _compute_prf(tp, fp, tn, fn)
    overall_adv["not_verified"] = adv_nv
    overall_adv["total_cases"] = len(adversarial_results)
    overall_adv["avg_elapsed_ms"] = (
        round(sum(r["elapsed_ms"] for r in adversarial_results) / len(adversarial_results), 2)
        if adversarial_results
        else 0.0
    )

    total_elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    return {
        "suite": suite,
        "benchmarks_dir": str(root),
        "environment": _collect_env_info(),
        "total_elapsed_ms": total_elapsed_ms,
        "standard_summary": {
            "total": len(standard_results),
            "pass": std_pass,
            "fail": std_fail,
            "not_verified": std_nv,
            "pass_rate": round(std_pass / len(standard_results), 4) if standard_results else None,
            "avg_elapsed_ms": (
                round(sum(r["elapsed_ms"] for r in standard_results) / len(standard_results), 2)
                if standard_results
                else 0.0
            ),
        },
        "adversarial_summary": {
            "overall": overall_adv,
            "by_category": per_category_metrics,
        },
        "standard_results": standard_results,
        "adversarial_results": adversarial_results,
    }


def _extract_finite_gt_volume(gt: dict[str, Any], bucket_name: str) -> float | None:
    """Safely extract a finite numeric volume from a nested ground_truth bucket."""
    bucket = gt.get(bucket_name)
    if not isinstance(bucket, dict):
        return None
    rec = bucket.get("volume_mm3")
    if not isinstance(rec, dict):
        return None
    val = rec.get("value")
    if type(val) not in (int, float):
        return None
    try:
        fval = float(val)
    except OverflowError:
        return None
    return fval if math.isfinite(fval) else None


_ALLOWED_SLASH_LABEL_RE = re.compile(
    r"^(?:[A-Z][A-Z0-9_-]{1,24}\s*/\s*[A-Z][A-Z0-9_-]{1,24}(?:\s*\[STEP\s+AP\d{3}\])?|STEP\s+AP\d{3}\s*/\s*[A-Z0-9_]+)$"
)


def _is_path_or_secret_like(text: str, *, allow_slash: bool = True) -> bool:
    from brep_witness_bench.privacy import _scan_text_for_secrets

    if _scan_text_for_secrets(text):
        return True
    if any(ord(ch) < 32 for ch in text):
        return True
    if "\\" in text or ".." in text:
        return True
    if re.search(r"(^|[^A-Za-z0-9_])[A-Za-z]:", text):
        return True
    if re.search(r"(?i)\bfile://", text):
        return True
    if "/" in text:
        if not allow_slash:
            return True
        if not _ALLOWED_SLASH_LABEL_RE.fullmatch(text.strip()):
            return True
    return False


def _sanitize_public_label(val: Any, fallback: str = "[redacted]", *, allow_slash: bool = True) -> str:
    if not isinstance(val, str):
        return fallback
    s = val.strip()
    if not s or _is_path_or_secret_like(s, allow_slash=allow_slash):
        return fallback
    return s


def _sanitize_public_label_list(vals: Any, *, allow_slash: bool = True) -> list[str]:
    if not isinstance(vals, list):
        return []
    return [_sanitize_public_label(v, allow_slash=allow_slash) for v in vals]


def _read_step_header_protocol(step_path: Path) -> tuple[str, str]:
    """Read raw STEP FILE_DESCRIPTION and FILE_SCHEMA tokens from the first 4 KB."""
    import re

    head = step_path.read_bytes()[:4096].decode("utf-8", errors="replace")
    m_schema = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", head, flags=re.I)
    m_desc = re.search(r"FILE_DESCRIPTION\s*\(\s*\(\s*'([^']+)'", head, flags=re.I)
    schema = m_schema.group(1).strip() if m_schema else "UNKNOWN"
    desc = m_desc.group(1).strip() if m_desc else ""
    su = schema.upper()
    if "CONFIG_CONTROL_DESIGN" in su:
        ap = "STEP AP203"
    elif "AP242" in su:
        ap = "STEP AP242"
    elif "AUTOMOTIVE_DESIGN" in su:
        ap = "STEP AP214"
    elif desc:
        ap = desc
    else:
        ap = schema
    return ap, schema


def _holdout_integrity_result(
    *,
    ok: bool,
    split_name: str,
    protocol_version: Any,
    standard_parts_count: int,
    adversarial_cases_count: int,
    checked_hashes: int,
    checked_three_source_parts: int,
    exporters_covered: list[str],
    exporters_not_yet_covered: list[str],
    errors: list[str],
) -> dict[str, Any]:
    return {
        "ok": ok,
        "split_name": split_name,
        "protocol_version": protocol_version,
        "standard_parts_count": standard_parts_count,
        "adversarial_cases_count": adversarial_cases_count,
        "checked_hashes": checked_hashes,
        "checked_three_source_parts": checked_three_source_parts,
        "exporters_covered": exporters_covered,
        "exporters_not_yet_covered": exporters_not_yet_covered,
        "error_count": len(errors),
        "errors": errors,
    }


def verify_holdout_manifest(holdout_dir: Path | str) -> dict[str, Any]:
    """Strictly verify an external private holdout directory against `holdout_manifest.json`.

    Enforces bidirectional parity between disk files and manifest entries, declared counts,
    no duplicate IDs, path confinement inside root, SHA-256 hashes, case_meta consistency,
    and three-source ground-truth arbitration.
    """
    root = Path(holdout_dir).resolve()
    mpath = (root / "holdout_manifest.json").resolve(strict=False)

    if not root.is_dir():
        return _holdout_integrity_result(
            ok=False,
            split_name=root.name,
            protocol_version=None,
            standard_parts_count=0,
            adversarial_cases_count=0,
            checked_hashes=0,
            checked_three_source_parts=0,
            exporters_covered=[],
            exporters_not_yet_covered=[],
            errors=["holdout_dir_not_found"],
        )
    try:
        mpath.relative_to(root)
    except ValueError:
        return _holdout_integrity_result(
            ok=False,
            split_name=root.name,
            protocol_version=None,
            standard_parts_count=0,
            adversarial_cases_count=0,
            checked_hashes=0,
            checked_three_source_parts=0,
            exporters_covered=[],
            exporters_not_yet_covered=[],
            errors=["holdout_manifest_symlink_escapes_root"],
        )
    if not mpath.is_file():
        return _holdout_integrity_result(
            ok=False,
            split_name=root.name,
            protocol_version=None,
            standard_parts_count=0,
            adversarial_cases_count=0,
            checked_hashes=0,
            checked_three_source_parts=0,
            exporters_covered=[],
            exporters_not_yet_covered=[],
            errors=["missing_holdout_manifest_json"],
        )

    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as exc:
        return _holdout_integrity_result(
            ok=False,
            split_name=root.name,
            protocol_version=None,
            standard_parts_count=0,
            adversarial_cases_count=0,
            checked_hashes=0,
            checked_three_source_parts=0,
            exporters_covered=[],
            exporters_not_yet_covered=[],
            errors=[f"invalid_holdout_manifest_json:{type(exc).__name__}"],
        )

    if not isinstance(manifest, dict):
        return _holdout_integrity_result(
            ok=False,
            split_name=root.name,
            protocol_version=None,
            standard_parts_count=0,
            adversarial_cases_count=0,
            checked_hashes=0,
            checked_three_source_parts=0,
            exporters_covered=[],
            exporters_not_yet_covered=[],
            errors=["holdout_manifest_root_must_be_object"],
        )

    errors: list[str] = []
    checked_hashes = 0
    checked_three_source = 0
    std_entries = manifest.get("standard_parts")
    adv_entries = manifest.get("adversarial_cases")
    if not isinstance(std_entries, list):
        errors.append("missing_or_invalid_standard_parts_list")
        std_entries = []
    if not isinstance(adv_entries, list):
        errors.append("missing_or_invalid_adversarial_cases_list")
        adv_entries = []

    counts = manifest.get("counts")
    if not isinstance(counts, dict):
        errors.append("missing_or_invalid_counts_object")
    else:
        expected_counts = {
            "standard_parts_count": len(std_entries),
            "adversarial_and_paired_count": len(adv_entries),
            "positive_error_count": sum(1 for c in adv_entries if isinstance(c, dict) and c.get("expected_is_error") is True),
            "negative_equivalent_count": sum(1 for c in adv_entries if isinstance(c, dict) and c.get("expected_is_error") is False),
        }
        for k, actual in expected_counts.items():
            decl = counts.get(k)
            if type(decl) is not int or decl != actual:
                errors.append(f"counts_mismatch:{k}:declared={decl},actual={actual}")

    manifest_std_specs: set[str] = set()
    seen_std_ids: set[str] = set()
    seen_std_step_paths: set[str] = set()
    for entry in std_entries:
        if not isinstance(entry, dict):
            errors.append("invalid_std_entry_type")
            continue
        pid = entry.get("part_id")
        if not isinstance(pid, str) or not pid.strip():
            errors.append("std_missing_part_id")
            continue
        if pid in seen_std_ids:
            errors.append(f"duplicate_std_part_id:{pid}")
            continue
        seen_std_ids.add(pid)

        step_p, err = _resolve_within_root(root, entry.get("step_relpath"), allow_benchmarks_prefix=False)
        if err or step_p is None or not step_p.is_file():
            errors.append(f"std_missing_step:{pid}:{err or 'not_found'}")
            continue
        canon_step = str(step_p.relative_to(root)).replace("\\", "/")
        if canon_step in seen_std_step_paths:
            errors.append(f"duplicate_std_step_path:{pid}:{canon_step}")
            continue
        seen_std_step_paths.add(canon_step)

        if step_p.name != f"{pid}.step":
            errors.append(f"std_step_name_mismatch:{pid}:{step_p.name}")

        spec_p = step_p.parent / "specification.json"
        gt_p = step_p.parent / "ground_truth.json"
        manifest_std_specs.add(str(spec_p.relative_to(root)).replace("\\", "/"))
        for label, fp, hkey in (
            ("step", step_p, "step_sha256"),
            ("spec", spec_p, "spec_sha256"),
            ("gt", gt_p, "ground_truth_sha256"),
        ):
            exp_h = entry.get(hkey)
            if not fp.is_file() or not _is_sha256_hex(exp_h):
                errors.append(f"std_invalid_{label}:{pid}")
                continue
            if _sha256_file(fp) != exp_h:
                errors.append(f"std_hash_mismatch:{pid}:{label}")
            else:
                checked_hashes += 1

        if spec_p.is_file():
            try:
                spec_obj = json.loads(spec_p.read_text(encoding="utf-8"))
                if not isinstance(spec_obj, dict) or spec_obj.get("part_id") != pid:
                    errors.append(f"std_spec_part_id_mismatch:{pid}")
            except Exception as exc:
                errors.append(f"std_invalid_spec_json:{pid}:{type(exc).__name__}")

        if gt_p.is_file():
            gt_loaded = False
            gt: Any = None
            try:
                gt = json.loads(gt_p.read_text(encoding="utf-8"))
                gt_loaded = True
            except Exception as exc:
                errors.append(f"std_invalid_gt_json:{pid}:{type(exc).__name__}")
            if gt_loaded:
                if not isinstance(gt, dict):
                    errors.append(f"std_invalid_gt_root:{pid}")
                else:
                    if gt.get("part_id") != pid:
                        errors.append(f"std_gt_part_id_mismatch:{pid}")
                    v_th = _extract_finite_gt_volume(gt, "analytical_theory")
                    v_sw = _extract_finite_gt_volume(gt, "solidworks_measured")
                    v_ocp = _extract_finite_gt_volume(gt, "ocp_independent")
                    if v_th is not None and v_sw is not None and v_ocp is not None:
                        v_tol = max(1.0, abs(v_th) * 1e-3)
                        if abs(v_sw - v_th) > v_tol or abs(v_ocp - v_th) > v_tol:
                            errors.append(f"std_three_source_vol_mismatch:{pid}")
                        else:
                            checked_three_source += 1
                    else:
                        errors.append(f"std_incomplete_three_source:{pid}")

    manifest_adv_metas: set[str] = set()
    seen_adv_ids: set[str] = set()
    seen_adv_step_paths: set[str] = set()
    for entry in adv_entries:
        if not isinstance(entry, dict):
            errors.append("invalid_adv_entry_type")
            continue
        cid = entry.get("case_id")
        if not isinstance(cid, str) or not cid.strip():
            errors.append("adv_missing_case_id")
            continue
        if cid in seen_adv_ids:
            errors.append(f"duplicate_adv_case_id:{cid}")
            continue
        seen_adv_ids.add(cid)

        entry_exp_err = entry.get("expected_is_error")
        if type(entry_exp_err) is not bool:
            errors.append(f"adv_invalid_expected_is_error:{cid}")

        step_p, err = _resolve_within_root(root, entry.get("step_relpath"), allow_benchmarks_prefix=False)
        if err or step_p is None or not step_p.is_file():
            errors.append(f"adv_missing_step:{cid}:{err or 'not_found'}")
            continue
        canon_step = str(step_p.relative_to(root)).replace("\\", "/")
        if canon_step in seen_adv_step_paths:
            errors.append(f"duplicate_adv_step_path:{cid}:{canon_step}")
            continue
        seen_adv_step_paths.add(canon_step)

        meta_p = step_p.parent / "case_meta.json"
        manifest_adv_metas.add(str(meta_p.relative_to(root)).replace("\\", "/"))
        for label, fp, hkey in (("step", step_p, "step_sha256"), ("meta", meta_p, "meta_sha256")):
            exp_h = entry.get(hkey)
            if not fp.is_file() or not _is_sha256_hex(exp_h):
                errors.append(f"adv_invalid_{label}:{cid}")
                continue
            if _sha256_file(fp) != exp_h:
                errors.append(f"adv_hash_mismatch:{cid}:{label}")
            else:
                checked_hashes += 1
        if meta_p.is_file():
            meta_loaded = False
            meta: Any = None
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                meta_loaded = True
            except Exception as exc:
                errors.append(f"adv_invalid_meta_json:{cid}:{type(exc).__name__}")
            if meta_loaded:
                if not isinstance(meta, dict):
                    errors.append(f"adv_invalid_meta_root:{cid}")
                else:
                    if meta.get("case_id") != cid:
                        errors.append(f"adv_meta_case_id_mismatch:{cid}")
                    meta_exp_err = meta.get("expected_is_error")
                    if type(meta_exp_err) is not bool:
                        errors.append(f"adv_meta_invalid_expected_is_error:{cid}")
                    elif type(entry_exp_err) is bool and meta_exp_err is not entry_exp_err:
                        errors.append(f"adv_meta_label_mismatch:{cid}")
                    if meta.get("candidate_step") != step_p.name:
                        errors.append(f"adv_meta_step_name_mismatch:{cid}")
                    meta_err_cat = meta.get("error_category")
                    if not isinstance(meta_err_cat, str) or not meta_err_cat.strip():
                        errors.append(f"adv_meta_invalid_error_category:{cid}")
                    if "exporter" in meta and (
                        not isinstance(meta.get("exporter"), str) or not meta["exporter"].strip()
                    ):
                        errors.append(f"adv_meta_invalid_exporter:{cid}")
                    ref_p, ref_err = _resolve_within_root(
                        root, meta.get("reference_step_relpath"), allow_benchmarks_prefix=False
                    )
                    if ref_err or ref_p is None or not ref_p.is_file():
                        errors.append(f"adv_invalid_reference_step:{cid}:{ref_err or 'not_found'}")

    if checked_three_source != len(std_entries):
        errors.append(
            f"three_source_count_mismatch:expected={len(std_entries)},actual={checked_three_source}"
        )

    raw_exporters_cov = manifest.get("exporters_covered")
    if (
        not isinstance(raw_exporters_cov, list)
        or len(raw_exporters_cov) == 0
        or not all(isinstance(x, str) and x.strip() for x in raw_exporters_cov)
    ):
        errors.append("invalid_exporters_covered")
        exporters_cov: list[str] = []
    else:
        exporters_cov = list(raw_exporters_cov)

    raw_exporters_not = manifest.get("exporters_not_yet_covered")
    if (
        not isinstance(raw_exporters_not, list)
        or len(raw_exporters_not) == 0
        or not all(isinstance(x, str) and x.strip() for x in raw_exporters_not)
    ):
        errors.append("invalid_exporters_not_yet_covered")
        exporters_not: list[str] = []
    else:
        exporters_not = list(raw_exporters_not)

    # Bidirectional discovery parity: every specification.json and case_meta.json on disk MUST be in manifest
    disk_std_specs = {
        str(p.relative_to(root)).replace("\\", "/")
        for cat in STANDARD_CATEGORIES
        if (root / cat).is_dir()
        for p in (root / cat).rglob("specification.json")
    }
    disk_adv_metas = {
        str(p.relative_to(root)).replace("\\", "/")
        for sub in ("adversarial", "discrimination")
        if (root / sub).is_dir()
        for p in (root / sub).rglob("case_meta.json")
    }
    for extra in sorted(disk_std_specs - manifest_std_specs):
        errors.append(f"unlisted_disk_standard_part:{extra}")
    for missing in sorted(manifest_std_specs - disk_std_specs):
        errors.append(f"manifest_standard_missing_on_disk:{missing}")
    for extra in sorted(disk_adv_metas - manifest_adv_metas):
        errors.append(f"unlisted_disk_adversarial_case:{extra}")
    for missing in sorted(manifest_adv_metas - disk_adv_metas):
        errors.append(f"manifest_adversarial_missing_on_disk:{missing}")

    return _holdout_integrity_result(
        ok=len(errors) == 0 and (len(std_entries) + len(adv_entries)) > 0,
        split_name=str(manifest.get("split_name", root.name)),
        protocol_version=manifest.get("protocol_version"),
        standard_parts_count=len(std_entries),
        adversarial_cases_count=len(adv_entries),
        checked_hashes=checked_hashes,
        checked_three_source_parts=checked_three_source,
        exporters_covered=exporters_cov,
        exporters_not_yet_covered=exporters_not,
        errors=errors,
    )


def run_holdout_evaluation(
    holdout_dir: Path | str,
    *,
    cadparts_bin: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run full benchmark + baseline evaluation on an external private holdout split.

    Fail-closed: if `verify_holdout_manifest(holdout_dir)` fails, evaluation is aborted
    immediately without producing misleading scores.
    Returns `(full_report, redacted_public_summary)` where `redacted_public_summary`
    contains zero local paths and only aggregate/category/exporter metrics safe to publish.
    """
    from brep_witness_bench.adapters.step_witness_adapter import (
        resolve_cadparts_bin,
        run_step_witness_adapter,
    )
    from brep_witness_bench.baselines import run_naive_baselines

    root = Path(holdout_dir).resolve()
    integrity = verify_holdout_manifest(root)
    safe_split_name = _sanitize_public_label(
        integrity.get("split_name"), fallback="private_holdout", allow_slash=False
    )
    safe_proto = (
        _sanitize_public_label(integrity.get("protocol_version"), fallback="[redacted]", allow_slash=False)
        if integrity.get("protocol_version") is not None
        else None
    )
    safe_exporters_cov = _sanitize_public_label_list(integrity.get("exporters_covered"), allow_slash=True)
    safe_exporters_not = _sanitize_public_label_list(integrity.get("exporters_not_yet_covered"), allow_slash=True)

    if not integrity["ok"]:
        empty_std = {"total": 0, "pass": 0, "fail": 0, "not_verified": 0, "pass_rate": None, "avg_elapsed_ms": 0.0}
        empty_adv = {
            "overall": {
                "tp": 0, "fp": 0, "tn": 0, "fn": 0, "precision": None, "recall": None,
                "f1_score": None, "not_verified": 0, "total_cases": 0, "avg_elapsed_ms": 0.0,
            },
            "by_category": {},
        }
        redacted_integrity = {
            "ok": False,
            "protocol_version": safe_proto,
            "standard_parts_count": integrity["standard_parts_count"],
            "adversarial_cases_count": integrity["adversarial_cases_count"],
            "checked_hashes": integrity["checked_hashes"],
            "checked_three_source_parts": integrity["checked_three_source_parts"],
            "exporters_covered": safe_exporters_cov,
            "exporters_not_yet_covered": safe_exporters_not,
            "error_count": integrity["error_count"],
            "error_codes": sorted({str(e).split(":", 1)[0] for e in integrity["errors"]}),
        }
        blocked_full = {
            "status": "integrity_failed",
            "split_name": integrity["split_name"],
            "holdout_integrity": integrity,
            "suite_results": None,
            "baselines": {},
            "by_exporter": {},
        }
        blocked_summary = {
            "benchmark_name": "BRep Witness Benchmark",
            "status": "integrity_failed",
            "split_name": safe_split_name,
            "holdout_policy": "Private blind holdout kept strictly outside public repository & PyPI/Release archives; evaluation blocked because holdout_manifest.json integrity check failed.",
            "environment": _collect_env_info(),
            "holdout_integrity": redacted_integrity,
            "standard_summary": empty_std,
            "adversarial_summary": empty_adv,
            "by_exporter": {},
            "baselines_summary": {},
        }
        return blocked_full, blocked_summary

    suite_res = run_benchmark_suite(root, suite="all")
    baselines_res = run_naive_baselines(root)

    sw_bin = resolve_cadparts_bin(cadparts_bin)
    explicit_bin_missing = cadparts_bin is not None and sw_bin is None
    if sw_bin is not None:
        baselines_res["step_witness_v1"] = run_step_witness_adapter(
            root, cadparts_bin=sw_bin, schema_version=1
        )
        baselines_res["step_witness_v2"] = run_step_witness_adapter(
            root, cadparts_bin=sw_bin, schema_version=2, include_holes_only=True
        )
    elif explicit_bin_missing:
        baselines_res["step_witness_v1"] = {
            "tool": "STEP Witness (cadparts-witness)",
            "schema_version": 1,
            "available": False,
            "error": "explicit_cadparts_bin_not_found",
        }
        baselines_res["step_witness_v2"] = {
            "tool": "STEP Witness (cadparts-witness schema v2)",
            "schema_version": 2,
            "available": False,
            "error": "explicit_cadparts_bin_not_found",
        }

    # Aggregate breakdown by exporter verified against actual STEP header schema
    by_exporter_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0}
    )
    pub_exporter_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0}
    )
    meta_by_cid: dict[str, tuple[dict[str, Any], Path]] = {}
    for sub in ("adversarial", "discrimination"):
        sub_dir = root / sub
        if not sub_dir.is_dir():
            continue
        for mp in sorted(sub_dir.rglob("case_meta.json")):
            m = json.loads(mp.read_text(encoding="utf-8"))
            meta_by_cid[m["case_id"]] = (m, mp.parent / m["candidate_step"])

    step_schema_notices: list[str] = []
    pub_step_schema_notices: list[str] = []
    category_remaps: dict[str, str] = {}
    for r in suite_res["adversarial_results"]:
        cid = r["case_id"]
        m_info = meta_by_cid.get(cid)
        if m_info is not None:
            meta, step_p = m_info
            raw_exp = str(meta.get("exporter", "unknown"))
            ap_label, raw_schema = _read_step_header_protocol(step_p)
            base_exp = raw_exp.replace(" AP242", "").replace(" AP214", "").replace(" AP203", "")
            if "AP242" in raw_exp and ap_label != "STEP AP242":
                step_schema_notices.append(
                    f"{cid}: case_meta exporter label '{raw_exp}' differs from actual STEP header '{ap_label} / {raw_schema}'; grouped under observed '{ap_label}'."
                )
                safe_cid = _sanitize_public_label(cid, allow_slash=False)
                safe_raw_exp = _sanitize_public_label(raw_exp, allow_slash=True)
                safe_ap_label = _sanitize_public_label(ap_label, allow_slash=True)
                safe_raw_schema = _sanitize_public_label(raw_schema, allow_slash=True)
                pub_step_schema_notices.append(
                    f"{safe_cid}: case_meta exporter label '{safe_raw_exp}' differs from actual STEP header '{safe_ap_label} / {safe_raw_schema}'; grouped under observed '{safe_ap_label}'."
                )
            raw_cat = str(r.get("error_category", ""))
            if "ap242" in raw_cat.lower() and ap_label == "STEP AP203":
                category_remaps[raw_cat] = raw_cat.lower().replace("ap242", "ap203")
            exp_key = f"{base_exp} [{ap_label}]"
        else:
            exp_key = "unknown"
        pub_exp_key = _sanitize_public_label(exp_key)
        out = r["outcome"].lower()
        for bucket in (by_exporter_counts[exp_key], pub_exporter_counts[pub_exp_key]):
            if out in bucket:
                bucket[out] += 1
            else:
                bucket["not_verified"] += 1

    by_exporter = {}
    for exp_name, cnt in sorted(by_exporter_counts.items()):
        m = _compute_prf(cnt["tp"], cnt["fp"], cnt["tn"], cnt["fn"])
        m["not_verified"] = cnt["not_verified"]
        m["total"] = sum(cnt.values())
        by_exporter[exp_name] = m

    pub_by_exporter = {}
    for exp_name, cnt in sorted(pub_exporter_counts.items()):
        m = _compute_prf(cnt["tp"], cnt["fp"], cnt["tn"], cnt["fn"])
        m["not_verified"] = cnt["not_verified"]
        m["total"] = sum(cnt.values())
        pub_by_exporter[exp_name] = m

    # Sanitized public summary (ZERO absolute paths, ZERO stderr, ZERO private STEP payloads)
    pub_baselines: dict[str, Any] = {}
    baseline_error_codes: list[str] = []
    for k in ("naive_volume_only", "naive_volume_plus_bbox", "brep_witness_full"):
        b = baselines_res[k]
        pub_baselines[k] = {
            "baseline": b["baseline"],
            "total_cases": b["total_cases"],
            "elapsed_ms": b["elapsed_ms"],
            "metrics": b["metrics"],
            "missed_count": len(b["missed_error_cases"]),
        }
    for k in ("step_witness_v1", "step_witness_v2"):
        if k not in baselines_res:
            continue
        sw = baselines_res[k]
        if not sw.get("available") or "in_scope_metrics" not in sw:
            baseline_error_codes.append(f"{k}_unavailable_or_failed")
            pub_baselines[k] = {"tool": sw.get("tool", k), "status": "error", "error_code": f"{k}_failed"}
            continue
        if sw.get("error") or sw.get("error_cases", 0) > 0:
            baseline_error_codes.append(f"{k}_execution_error")
        entry: dict[str, Any] = {
            "tool": sw["tool"],
            "schema_version": sw["schema_version"],
            "cadparts_version": sw.get("cadparts_version"),
            "total_cases": sw["total_cases"],
            "adapter_prefiltered_cases": sw["adapter_prefiltered_cases"],
            "adapter_prefilter_breakdown": sw["adapter_prefilter_breakdown"],
            "tool_executed_cases": sw["tool_executed_cases"],
            "tool_unsupported_cases": sw["tool_unsupported_cases"],
            "error_cases": sw["error_cases"],
            "scored_in_scope_cases": sw["scored_in_scope_cases"],
            "scored_coverage_ratio": sw["scored_coverage_ratio"],
            "in_scope_metrics": sw["in_scope_metrics"],
            "full_suite_error_detection_rate": sw["full_suite_error_detection_rate"],
            "batch_elapsed_ms": sw["batch_elapsed_ms"],
            "batch_elapsed_note": sw.get("batch_elapsed_note"),
        }
        if "holes_only_attribution" in sw:
            hoa = sw["holes_only_attribution"]
            if hoa.get("status") != "ok":
                baseline_error_codes.append(f"{k}_holes_only_failed")
                entry["holes_only_attribution"] = {
                    "status": "error",
                    "error_code": "holes_only_rerun_failed",
                    "rerun_elapsed_ms": hoa.get("rerun_elapsed_ms"),
                    "no_volume_metrics": None,
                    "no_volume_full_error_detection_rate": None,
                    "tp_detected_by": None,
                }
            else:
                entry["holes_only_attribution"] = hoa
        pub_baselines[k] = entry

    eval_status = "baseline_error" if baseline_error_codes else "completed"

    # Remap stale protocol category labels and sanitize/merge colliding category keys before recomputing metrics
    pub_cat_counts: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "not_verified": 0, "total_ms": 0.0}
    )
    if suite_res["adversarial_results"]:
        for r in suite_res["adversarial_results"]:
            raw_cat = str(r.get("error_category", ""))
            pub_cat = _sanitize_public_label(category_remaps.get(raw_cat, raw_cat), allow_slash=False)
            c = pub_cat_counts[pub_cat]
            out = r["outcome"].lower()
            if out in ("tp", "fp", "tn", "fn"):
                c[out] += 1
            else:
                c["not_verified"] += 1
            c["total_ms"] += float(r.get("elapsed_ms", 0.0))
    else:
        for cat, metrics in suite_res["adversarial_summary"]["by_category"].items():
            pub_cat = _sanitize_public_label(category_remaps.get(cat, cat), allow_slash=False)
            c = pub_cat_counts[pub_cat]
            c["tp"] += int(metrics.get("tp", 0))
            c["fp"] += int(metrics.get("fp", 0))
            c["tn"] += int(metrics.get("tn", 0))
            c["fn"] += int(metrics.get("fn", 0))
            c["not_verified"] += int(metrics.get("not_verified", 0))
            n_m = int(metrics.get("count", 0))
            c["total_ms"] += float(metrics.get("avg_elapsed_ms", 0.0)) * n_m

    pub_by_cat: dict[str, dict[str, Any]] = {}
    for pub_cat, cnt in sorted(pub_cat_counts.items()):
        m = _compute_prf(cnt["tp"], cnt["fp"], cnt["tn"], cnt["fn"])
        m["not_verified"] = cnt["not_verified"]
        n_cat = cnt["tp"] + cnt["fp"] + cnt["tn"] + cnt["fn"] + cnt["not_verified"]
        m["count"] = n_cat
        m["avg_elapsed_ms"] = round(cnt["total_ms"] / max(1, n_cat), 2)
        pub_by_cat[pub_cat] = m

    pub_adv_summary = {
        "overall": suite_res["adversarial_summary"]["overall"],
        "by_category": pub_by_cat,
    }

    full_report = {
        "status": eval_status,
        "baseline_error_codes": baseline_error_codes,
        "split_name": integrity["split_name"],
        "holdout_integrity": integrity,
        "step_schema_notices": step_schema_notices,
        "suite_results": suite_res,
        "baselines": baselines_res,
        "by_exporter": by_exporter,
    }

    redacted_summary = {
        "benchmark_name": "BRep Witness Benchmark",
        "status": eval_status,
        "baseline_error_codes": baseline_error_codes,
        "split_name": safe_split_name,
        "holdout_policy": "Private blind holdout kept strictly outside public repository & PyPI/Release archives; only sanitized aggregate metrics are published.",
        "environment": suite_res["environment"],
        "holdout_integrity": {
            "ok": integrity["ok"],
            "protocol_version": safe_proto,
            "standard_parts_count": integrity["standard_parts_count"],
            "adversarial_cases_count": integrity["adversarial_cases_count"],
            "checked_hashes": integrity["checked_hashes"],
            "checked_three_source_parts": integrity["checked_three_source_parts"],
            "exporters_covered": safe_exporters_cov,
            "exporters_not_yet_covered": safe_exporters_not,
            "error_count": integrity["error_count"],
        },
        "step_schema_notices": pub_step_schema_notices,
        "standard_summary": suite_res["standard_summary"],
        "adversarial_summary": pub_adv_summary,
        "by_exporter": pub_by_exporter,
        "baselines_summary": pub_baselines,
    }
    return full_report, redacted_summary
