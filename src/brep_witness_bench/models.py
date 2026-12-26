"""Structured Pydantic data models for BRep Witness Benchmark."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


def resolve_within_root(
    root: Path, rel: Any, *, allow_benchmarks_prefix: bool = True
) -> tuple[Path | None, str | None]:
    """Resolve a relative path strictly inside `root`. Rejects absolute paths, traversal, and symlink escapes."""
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
    root_res = root.resolve()
    candidate = (root_res / Path(*parts)).resolve(strict=False)
    try:
        candidate.relative_to(root_res)
    except ValueError:
        return None, f"path_escapes_root:{rel_norm}"
    if candidate == root_res:
        return None, f"path_equals_root:{rel_norm}"
    return candidate, None


class ProvenanceKind(str, Enum):
    ANALYTICAL_THEORY = "analytical_theory"
    SOLIDWORKS_MEASURED = "solidworks_measured"
    OCP_INDEPENDENT = "ocp_independent"
    REFERENCE_ONLY = "reference_only"
    NOT_VERIFIED = "NOT_VERIFIED"

    def __str__(self) -> str:
        return self.value


class Verdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    NOT_VERIFIED = "NOT_VERIFIED"

    def __str__(self) -> str:
        return self.value


class BoundingBoxMm(BaseModel):
    min_mm: list[float] = Field(..., min_length=3, max_length=3)
    max_mm: list[float] = Field(..., min_length=3, max_length=3)
    size_mm: list[float] = Field(..., min_length=3, max_length=3)


class HoleFeature(BaseModel):
    center_mm: list[float] = Field(..., min_length=3, max_length=3)
    axis: list[float] = Field(..., min_length=3, max_length=3)
    diameter_mm: float
    radius_mm: float
    depth_mm: float
    axial_min_mm: float | None = None
    axial_max_mm: float | None = None
    hole_kind: str = "unknown"  # through | blind | stepped_segment | internal_bore | unknown
    angular_coverage_deg: float = 360.0
    face_count: int = 1
    is_stepped_member: bool = False


class CylindricalBossFeature(BaseModel):
    center_mm: list[float] = Field(..., min_length=3, max_length=3)
    axis: list[float] = Field(..., min_length=3, max_length=3)
    diameter_mm: float
    radius_mm: float
    length_mm: float
    angular_coverage_deg: float = 360.0
    face_count: int = 1


class FilletArcFeature(BaseModel):
    radius_mm: float
    concavity: str  # concave_internal | convex_external
    angular_coverage_deg: float
    axis: list[float] = Field(..., min_length=3, max_length=3)
    length_mm: float


class ConicalFeature(BaseModel):
    apex_mm: list[float]
    axis: list[float]
    semi_angle_deg: float
    min_radius_mm: float
    max_radius_mm: float
    height_mm: float
    concavity: str  # concave_countersink | convex_frustum | unknown


class SphericalFeature(BaseModel):
    center_mm: list[float]
    radius_mm: float
    concavity: str  # convex_sphere | concave_cavity | unknown


class ChamferFaceFeature(BaseModel):
    normal: list[float]
    area_mm2: float
    angle_to_principal_deg: float
    centroid_mm: list[float]
    bbox_size_mm: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])


class GeometryInspection(BaseModel):
    file_path: str
    step_schema: str | None = None
    step_length_unit: str | None = None
    topology_valid: bool
    is_closed: bool
    solid_count: int
    shell_count: int
    face_count: int
    edge_count: int
    vertex_count: int
    surface_type_counts: dict[str, int] = Field(default_factory=dict)
    volume_mm3: float
    surface_area_mm2: float
    centroid_mm: list[float]
    bbox_mm: BoundingBoxMm
    holes: list[HoleFeature] = Field(default_factory=list)
    bosses: list[CylindricalBossFeature] = Field(default_factory=list)
    fillet_arcs: list[FilletArcFeature] = Field(default_factory=list)
    cones: list[ConicalFeature] = Field(default_factory=list)
    spheres: list[SphericalFeature] = Field(default_factory=list)
    chamfer_candidates: list[ChamferFaceFeature] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    elapsed_ms: float = 0.0


class ExpectedHoleSpec(BaseModel):
    center_mm: list[float] = Field(..., min_length=3, max_length=3)
    axis: list[float] = Field(default_factory=lambda: [0.0, 0.0, 1.0])
    diameter_mm: float
    depth_mm: float | None = None
    hole_kind: str | None = None  # through | blind | stepped_segment | internal_bore


class ToleranceSpec(BaseModel):
    volume_abs_mm3: float = 1.0
    volume_rel: float = 1e-3
    surface_area_abs_mm2: float = 2.0
    surface_area_rel: float = 2e-3
    centroid_mm: float = 0.05
    bbox_mm: float = 0.05
    hole_center_mm: float = 0.05
    hole_diameter_mm: float = 0.05
    hole_depth_mm: float = 0.05
    hole_axis_deg: float = 0.5
    fillet_radius_mm: float = 0.05
    symmetric_diff_mm3: float = 1.0
    surface_distance_mm: float = 0.05


class PartSpecification(BaseModel):
    part_id: str
    name: str
    category: str
    test_purpose: str
    units: str = "mm"
    coordinate_system: str = "Right-handed Cartesian (X right, Y up/back, Z up/front), origin at part datum"
    design_parameters: dict[str, Any] = Field(default_factory=dict)
    expected_solid_count: int = 1
    expected_volume_mm3: float | None = None
    expected_surface_area_mm2: float | None = None
    expected_centroid_mm: list[float] | None = None
    expected_bbox_mm: BoundingBoxMm | None = None
    expected_holes: list[ExpectedHoleSpec] | None = None
    expected_fillet_radii_mm: list[float] | None = None
    expected_chamfer_sizes_mm: list[dict[str, Any]] | None = None
    expected_pattern_params: dict[str, Any] | None = None
    tolerances: ToleranceSpec = Field(default_factory=ToleranceSpec)
    provenance_notes: dict[str, str] = Field(default_factory=dict)


class ValueRecord(BaseModel):
    value: Any = None
    unit: str | None = None
    provenance: ProvenanceKind = ProvenanceKind.NOT_VERIFIED
    formula_or_method: str | None = None


class GroundTruthDocument(BaseModel):
    part_id: str
    name: str
    category: str
    units: str = "mm"
    coordinate_system: str
    design_parameters: dict[str, Any]
    design_intent: str
    tolerances: ToleranceSpec
    analytical_theory: dict[str, ValueRecord] = Field(default_factory=dict)
    solidworks_measured: dict[str, ValueRecord] = Field(default_factory=dict)
    ocp_independent: dict[str, ValueRecord] = Field(default_factory=dict)
    reference_only: dict[str, ValueRecord] = Field(default_factory=dict)
    not_verified_fields: list[str] = Field(default_factory=list)


class CheckItem(BaseModel):
    name: str
    status: Verdict
    expected: Any = None
    actual: Any = None
    delta: Any = None
    tolerance: Any = None
    unit: str | None = None
    detail: str = ""


class ValidationReport(BaseModel):
    model_path: str
    spec_path: str | None = None
    verdict: Verdict
    checks: list[CheckItem] = Field(default_factory=list)
    inspection: GeometryInspection
    failed_checks: list[str] = Field(default_factory=list)
    not_verified_checks: list[str] = Field(default_factory=list)
    elapsed_ms: float = 0.0


class AlignmentInfo(BaseModel):
    applied: bool = False
    translation_mm: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    rotation_deg: float = 0.0
    rotation_matrix: list[list[float]] | None = None


class CompareReport(BaseModel):
    expected_path: str
    actual_path: str
    mode: str  # strict | rigid_aligned
    verdict: Verdict
    strict_pass: bool
    aligned_pass: bool | None = None
    volume_diff_mm3: float
    surface_area_diff_mm2: float
    centroid_distance_mm: float
    bbox_max_diff_mm: float
    solid_count_match: bool
    shell_count_match: bool = True
    hole_count_match: bool
    max_hole_center_err_mm: float | None = None
    max_hole_diameter_err_mm: float | None = None
    vol_expected_minus_actual_mm3: float | None = None
    vol_actual_minus_expected_mm3: float | None = None
    symmetric_diff_volume_mm3: float | None = None
    boolean_iou: float | None = None
    boolean_status: str = "OK"
    hausdorff_distance_mm: float | None = None
    mean_surface_distance_mm: float | None = None
    p95_surface_distance_mm: float | None = None
    alignment: AlignmentInfo = Field(default_factory=AlignmentInfo)
    checks: list[CheckItem] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    expected_inspection: GeometryInspection
    actual_inspection: GeometryInspection
    elapsed_ms: float = 0.0


class AgentTaskSpec(BaseModel):
    task_id: str
    title_zh: str
    title_en: str
    prompt_zh: str
    prompt_en: str
    category: str
    difficulty: str = "medium"
    parameters: dict[str, Any]
    geometric_constraints: list[str]
    tolerances: ToleranceSpec = Field(default_factory=ToleranceSpec)
    specification: PartSpecification
    reference_step_relpath: str
    scoring_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "geometry_validity": 0.20,
            "dimensional_accuracy": 0.25,
            "feature_completeness": 0.20,
            "geometric_consistency": 0.25,
            "parameter_satisfaction": 0.10,
        }
    )
    step_verifiable_scope: list[str] = Field(default_factory=list)
    step_unverifiable_scope: list[str] = Field(default_factory=list)


class AgentEvalReport(BaseModel):
    task_id: str
    candidate_step: str
    reference_step: str | None = None
    verdict: Verdict
    total_score: float
    subscores: dict[str, float]
    validation: ValidationReport
    comparison: CompareReport | None = None
    step_verifiable_scope: list[str]
    step_unverifiable_scope: list[str]
    elapsed_ms: float = 0.0
