"""Independent Open CASCADE (OCP) geometry inspection, boolean diff, and sampling engine.

Pure Python + OCP/NumPy/SciPy: runs completely offline on Windows and Linux without SOLIDWORKS.
"""

from __future__ import annotations

import math
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex, BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import (
    GeomAbs_BSplineSurface,
    GeomAbs_Cone,
    GeomAbs_Cylinder,
    GeomAbs_Plane,
    GeomAbs_Sphere,
    GeomAbs_Torus,
)
from OCP.gp import gp_Pnt, gp_Trsf
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import (
    TopAbs_EDGE,
    TopAbs_FACE,
    TopAbs_IN,
    TopAbs_OUT,
    TopAbs_SHELL,
    TopAbs_SOLID,
    TopAbs_VERTEX,
)
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape
from scipy.spatial import cKDTree

from brep_witness_bench.models import (
    BoundingBoxMm,
    ChamferFaceFeature,
    ConicalFeature,
    CylindricalBossFeature,
    FilletArcFeature,
    GeometryInspection,
    HoleFeature,
    SphericalFeature,
)


def parse_step_metadata(step_path: Path) -> tuple[str | None, str | None]:
    """Extract STEP FILE_SCHEMA and length unit directly from STEP ASCII header/body."""
    raw = step_path.read_text(encoding="latin-1", errors="ignore")
    head = raw[:8192]
    m_schema = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", head, re.I)
    schema = m_schema.group(1) if m_schema else None

    unit: str | None = None
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", raw, re.I):
        unit = "inch"
    elif re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", raw, re.I):
        unit = "mm"
    elif re.search(r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.\s*\)", raw, re.I):
        unit = "m"
    elif re.search(r"SI_UNIT\s*\(\s*\.CENTI\.\s*,\s*\.METRE\.\s*\)", raw, re.I):
        unit = "cm"
    return schema, unit


def load_step_shape(step_path: Path) -> TopoDS_Shape:
    """Read a STEP file into an Open CASCADE TopoDS_Shape (in mm, OCP default)."""
    if not step_path.is_file():
        raise FileNotFoundError(f"STEP file not found: {step_path}")
    reader = STEPControl_Reader()
    status = reader.ReadFile(str(step_path))
    if status != IFSelect_RetDone:
        raise ValueError(f"Failed to read STEP file ({status}): {step_path}")
    reader.TransferRoots()
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError(f"Transferred STEP shape is null: {step_path}")
    return shape


def _count_subshapes(shape: TopoDS_Shape, top_abs_type: Any) -> int:
    exp = TopExp_Explorer(shape, top_abs_type)
    count = 0
    while exp.More():
        count += 1
        exp.Next()
    return count


def _as_solid(shape: TopoDS_Shape) -> Any:
    fn = getattr(TopoDS, "Solid_s", None) or TopoDS.Solid
    return fn(shape)


def _as_face(shape: TopoDS_Shape) -> Any:
    fn = getattr(TopoDS, "Face_s", None) or TopoDS.Face
    return fn(shape)


def _get_solids(shape: TopoDS_Shape) -> list[Any]:
    solids = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids.append(_as_solid(exp.Current()))
        exp.Next()
    return solids


def compute_volume_mm3(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return float(props.Mass())


def compute_surface_area_mm2(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, props)
    return float(props.Mass())


def compute_centroid_mm(shape: TopoDS_Shape) -> list[float]:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    c = props.CentreOfMass()
    return [round(float(c.X()), 6), round(float(c.Y()), 6), round(float(c.Z()), 6)]


def compute_exact_bbox_mm(shape: TopoDS_Shape) -> BoundingBoxMm:
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, True, False)
    pmin = box.CornerMin()
    pmax = box.CornerMax()
    mins = [round(float(pmin.X()), 6), round(float(pmin.Y()), 6), round(float(pmin.Z()), 6)]
    maxs = [round(float(pmax.X()), 6), round(float(pmax.Y()), 6), round(float(pmax.Z()), 6)]
    sizes = [round(maxs[i] - mins[i], 6) for i in range(3)]
    return BoundingBoxMm(min_mm=mins, max_mm=maxs, size_mm=sizes)


def _classify_point_in_solids(solids: list[Any], pt: np.ndarray, tol: float = 1e-5) -> str:
    """Return 'IN' if point lies inside any solid, 'OUT' if outside all solids, else 'ON'."""
    gp_pt = gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2]))
    any_on = False
    for solid in solids:
        clf = BRepClass3d_SolidClassifier(solid, gp_pt, tol)
        st = clf.State()
        if st == TopAbs_IN:
            return "IN"
        if st != TopAbs_OUT:
            any_on = True
    return "ON" if any_on else "OUT"


def _canonicalize_axis(origin: np.ndarray, direction: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Normalize axis direction with deterministic sign and project origin to closest point to (0,0,0)."""
    d = direction / np.linalg.norm(direction)
    # Deterministic sign: first non-zero component positive
    for c in d:
        if abs(c) > 1e-6:
            if c < 0:
                d = -d
            break
    # Canonical origin on axis = point closest to world origin (0,0,0)
    o_proj = origin - np.dot(origin, d) * d
    return o_proj, d


def _line_distance(o1: np.ndarray, d1: np.ndarray, o2: np.ndarray) -> float:
    v = o2 - o1
    perp = v - np.dot(v, d1) * d1
    return float(np.linalg.norm(perp))


def _classify_cylinder_concavity(
    solids: list[Any],
    surf: BRepAdaptor_Surface,
    u_mid: float,
    v_mid: float,
    axis_origin: np.ndarray,
    axis_dir: np.ndarray,
    radius: float,
) -> str:
    """Classify a cylindrical face as concave (hole/internal) vs convex (boss/external) via solid probe."""
    p = surf.Value(u_mid, v_mid)
    pt = np.array([p.X(), p.Y(), p.Z()], dtype=float)
    # Radial vector pointing away from axis
    rel = pt - axis_origin
    radial = rel - np.dot(rel, axis_dir) * axis_dir
    r_norm = float(np.linalg.norm(radial))
    if r_norm < 1e-9:
        return "unknown"
    r_unit = radial / r_norm

    for eps in (min(0.15, 0.08 * radius), min(0.03, 0.015 * radius), 0.005):
        p_in = pt - eps * r_unit
        p_out = pt + eps * r_unit
        st_in = _classify_point_in_solids(solids, p_in)
        st_out = _classify_point_in_solids(solids, p_out)
        if st_in == "OUT" and st_out == "IN":
            return "concave"
        if st_in == "IN" and st_out == "OUT":
            return "convex"
    return "unknown"


def _merge_angular_intervals(intervals: list[tuple[float, float]]) -> float:
    """Compute total angular coverage in degrees (mod 2*pi) from UV angle intervals."""
    normed: list[tuple[float, float]] = []
    two_pi = 2.0 * math.pi
    for a, b in intervals:
        lo, hi = min(a, b), max(a, b)
        span = hi - lo
        if span >= two_pi - 1e-4:
            return 360.0
        a_m = lo % two_pi
        b_m = a_m + span
        if b_m <= two_pi:
            normed.append((a_m, b_m))
        else:
            normed.append((a_m, two_pi))
            normed.append((0.0, b_m - two_pi))
    if not normed:
        return 0.0
    normed.sort()
    merged = [list(normed[0])]
    for s, e in normed[1:]:
        if s <= merged[-1][1] + 1e-4:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    total_rad = sum(e - s for s, e in merged)
    return min(360.0, math.degrees(total_rad))


def _analyze_cylinders_and_features(
    shape: TopoDS_Shape, solids: list[Any]
) -> tuple[
    dict[str, int],
    list[HoleFeature],
    list[CylindricalBossFeature],
    list[FilletArcFeature],
    list[ConicalFeature],
    list[SphericalFeature],
    list[ChamferFaceFeature],
]:
    surface_counts: dict[str, int] = {
        "plane": 0,
        "cylinder": 0,
        "cone": 0,
        "sphere": 0,
        "torus": 0,
        "bspline": 0,
        "other": 0,
    }
    raw_cyls: list[dict[str, Any]] = []
    cones: list[ConicalFeature] = []
    spheres: list[SphericalFeature] = []
    chamfers: list[ChamferFaceFeature] = []

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _as_face(exp.Current())
        surf = BRepAdaptor_Surface(face, True)
        stype = surf.GetType()

        if stype == GeomAbs_Plane:
            surface_counts["plane"] += 1
            pln = surf.Plane()
            n_dir = pln.Axis().Direction()
            n = np.array([n_dir.X(), n_dir.Y(), n_dir.Z()], dtype=float)
            n = n / np.linalg.norm(n)
            # Check if oblique relative to all principal axes -> chamfer candidate
            max_dot = max(abs(n[0]), abs(n[1]), abs(n[2]))
            angle_deg = math.degrees(math.acos(min(1.0, max_dot)))
            if 10.0 <= angle_deg <= 80.0:
                fprops = GProp_GProps()
                BRepGProp.SurfaceProperties_s(face, fprops)
                area = float(fprops.Mass())
                fc = fprops.CentreOfMass()
                fb = compute_exact_bbox_mm(face)
                chamfers.append(
                    ChamferFaceFeature(
                        normal=[round(float(v), 5) for v in n],
                        area_mm2=round(area, 4),
                        angle_to_principal_deg=round(angle_deg, 3),
                        centroid_mm=[round(float(fc.X()), 4), round(float(fc.Y()), 4), round(float(fc.Z()), 4)],
                        bbox_size_mm=[round(v, 5) for v in fb.size_mm],
                    )
                )

        elif stype == GeomAbs_Cylinder:
            surface_counts["cylinder"] += 1
            cyl = surf.Cylinder()
            ax = cyl.Axis()
            loc = ax.Location()
            d = ax.Direction()
            o_raw = np.array([loc.X(), loc.Y(), loc.Z()], dtype=float)
            d_raw = np.array([d.X(), d.Y(), d.Z()], dtype=float)
            radius = float(cyl.Radius())
            u1, u2, v1, v2 = BRepTools.UVBounds_s(face)

            # Project actual 3D bounds along canonical axis
            o_can, d_can = _canonicalize_axis(o_raw, d_raw)
            sign_flip = 1.0 if np.dot(d_raw, d_can) >= 0 else -1.0
            p_v1 = surf.Value(0.5 * (u1 + u2), v1)
            p_v2 = surf.Value(0.5 * (u1 + u2), v2)
            t1 = float(np.dot(np.array([p_v1.X(), p_v1.Y(), p_v1.Z()]) - o_can, d_can))
            t2 = float(np.dot(np.array([p_v2.X(), p_v2.Y(), p_v2.Z()]) - o_can, d_can))
            t_min, t_max = min(t1, t2), max(t1, t2)

            concavity = _classify_cylinder_concavity(
                solids, surf, 0.5 * (u1 + u2), 0.5 * (v1 + v2), o_can, d_can, radius
            )
            raw_cyls.append(
                {
                    "o_can": o_can,
                    "d_can": d_can,
                    "radius": radius,
                    "concavity": concavity,
                    "u_interval": (float(u1), float(u2)) if sign_flip > 0 else (-float(u2), -float(u1)),
                    "t_min": t_min,
                    "t_max": t_max,
                }
            )

        elif stype == GeomAbs_Cone:
            surface_counts["cone"] += 1
            cone = surf.Cone()
            ax = cone.Axis()
            d = ax.Direction()
            d_vec = np.array([d.X(), d.Y(), d.Z()], dtype=float)
            d_vec = d_vec / np.linalg.norm(d_vec)
            apex = cone.Apex()
            u1, u2, v1, v2 = BRepTools.UVBounds_s(face)
            p1 = surf.Value(0.5 * (u1 + u2), v1)
            p2 = surf.Value(0.5 * (u1 + u2), v2)
            ap = np.array([apex.X(), apex.Y(), apex.Z()], dtype=float)
            pt1 = np.array([p1.X(), p1.Y(), p1.Z()], dtype=float)
            pt2 = np.array([p2.X(), p2.Y(), p2.Z()], dtype=float)
            r1 = float(np.linalg.norm((pt1 - ap) - np.dot(pt1 - ap, d_vec) * d_vec))
            r2 = float(np.linalg.norm((pt2 - ap) - np.dot(pt2 - ap, d_vec) * d_vec))
            height = abs(float(np.dot(pt2 - pt1, d_vec)))

            # Probe concavity at midpoint
            pm = surf.Value(0.5 * (u1 + u2), 0.5 * (v1 + v2))
            ptm = np.array([pm.X(), pm.Y(), pm.Z()], dtype=float)
            rad_v = (ptm - ap) - np.dot(ptm - ap, d_vec) * d_vec
            conc = "unknown"
            if np.linalg.norm(rad_v) > 1e-6:
                ru = rad_v / np.linalg.norm(rad_v)
                eps = min(0.1, 0.05 * max(r1, r2, 0.5))
                s_in = _classify_point_in_solids(solids, ptm - eps * ru)
                s_out = _classify_point_in_solids(solids, ptm + eps * ru)
                if s_in == "OUT" and s_out == "IN":
                    conc = "concave_countersink"
                elif s_in == "IN" and s_out == "OUT":
                    conc = "convex_frustum"

            cones.append(
                ConicalFeature(
                    apex_mm=[round(float(v), 4) for v in ap],
                    axis=[round(float(v), 6) for v in d_vec],
                    semi_angle_deg=round(abs(math.degrees(float(cone.SemiAngle()))), 4),
                    min_radius_mm=round(min(r1, r2), 5),
                    max_radius_mm=round(max(r1, r2), 5),
                    height_mm=round(height, 5),
                    concavity=conc,
                )
            )

        elif stype == GeomAbs_Sphere:
            surface_counts["sphere"] += 1
            sph = surf.Sphere()
            loc = sph.Location()
            c = np.array([loc.X(), loc.Y(), loc.Z()], dtype=float)
            r = float(sph.Radius())
            u1, u2, v1, v2 = BRepTools.UVBounds_s(face)
            pm = surf.Value(0.5 * (u1 + u2), 0.5 * (v1 + v2))
            ptm = np.array([pm.X(), pm.Y(), pm.Z()], dtype=float)
            ru = (ptm - c) / max(1e-9, float(np.linalg.norm(ptm - c)))
            eps = min(0.1, 0.05 * r)
            s_in = _classify_point_in_solids(solids, ptm - eps * ru)
            s_out = _classify_point_in_solids(solids, ptm + eps * ru)
            conc = "convex_sphere" if (s_in == "IN" and s_out == "OUT") else (
                "concave_cavity" if (s_in == "OUT" and s_out == "IN") else "unknown"
            )
            spheres.append(
                SphericalFeature(
                    center_mm=[round(float(v), 5) for v in c],
                    radius_mm=round(r, 5),
                    concavity=conc,
                )
            )

        elif stype == GeomAbs_Torus:
            surface_counts["torus"] += 1
        elif stype == GeomAbs_BSplineSurface:
            surface_counts["bspline"] += 1
        else:
            surface_counts["other"] += 1

        exp.Next()

    # Group split cylindrical faces sharing axis, radius, concavity, and overlapping/adjacent axial span
    groups: list[dict[str, Any]] = []
    for c in raw_cyls:
        matched = None
        for g in groups:
            if g["concavity"] != c["concavity"]:
                continue
            if abs(g["radius"] - c["radius"]) > 1e-3:
                continue
            if abs(float(np.dot(g["d_can"], c["d_can"]))) < 0.9999:
                continue
            if _line_distance(g["o_can"], g["d_can"], c["o_can"]) > 1e-2:
                continue
            # Check axial overlap or adjacency (within 0.05 mm)
            if c["t_min"] <= g["t_max"] + 0.05 and c["t_max"] >= g["t_min"] - 0.05:
                matched = g
                break
        if matched is None:
            groups.append(
                {
                    "o_can": c["o_can"],
                    "d_can": c["d_can"],
                    "radius": c["radius"],
                    "concavity": c["concavity"],
                    "u_intervals": [c["u_interval"]],
                    "t_min": c["t_min"],
                    "t_max": c["t_max"],
                    "face_count": 1,
                }
            )
        else:
            matched["u_intervals"].append(c["u_interval"])
            matched["t_min"] = min(matched["t_min"], c["t_min"])
            matched["t_max"] = max(matched["t_max"], c["t_max"])
            matched["face_count"] += 1

    holes: list[HoleFeature] = []
    bosses: list[CylindricalBossFeature] = []
    fillet_arcs: list[FilletArcFeature] = []

    for g in groups:
        cov_deg = _merge_angular_intervals(g["u_intervals"])
        length = g["t_max"] - g["t_min"]
        t_mid = 0.5 * (g["t_min"] + g["t_max"])
        center = g["o_can"] + t_mid * g["d_can"]
        r = g["radius"]

        if g["concavity"] == "concave" and cov_deg >= 355.0:
            # Classify through vs blind using multi-scale micro probes just beyond both axial ends
            # so thin-floor blind holes (e.g., 0.05-0.10 mm remaining wall) are never skipped over!
            probe_eps_list = sorted({0.005, 0.02, 0.05, min(0.25, max(0.05, 0.05 * length))})

            def _is_end_capped(
                t_end: float,
                sign_out: float,
                origin: np.ndarray = g["o_can"],
                axis_dir: np.ndarray = g["d_can"],
                eps_list: list[float] = probe_eps_list,
            ) -> str:
                seen_out = False
                for eps in eps_list:
                    pt = origin + (t_end + sign_out * eps) * axis_dir
                    st = _classify_point_in_solids(solids, pt)
                    if st == "IN":
                        return "IN"
                    if st == "OUT":
                        seen_out = True
                return "OUT" if seen_out else "ON"

            st_neg = _is_end_capped(g["t_min"], -1.0)
            st_pos = _is_end_capped(g["t_max"], +1.0)
            if st_neg == "OUT" and st_pos == "OUT":
                hkind = "through"
            elif (st_neg == "IN" and st_pos == "OUT") or (st_neg == "OUT" and st_pos == "IN"):
                hkind = "blind"
            elif st_neg == "IN" and st_pos == "IN":
                hkind = "internal_cavity"
            else:
                hkind = "unknown"

            holes.append(
                HoleFeature(
                    center_mm=[round(float(v), 5) for v in center],
                    axis=[round(float(v), 6) for v in g["d_can"]],
                    diameter_mm=round(2.0 * r, 5),
                    radius_mm=round(r, 5),
                    depth_mm=round(length, 5),
                    axial_min_mm=round(float(g["t_min"]), 5),
                    axial_max_mm=round(float(g["t_max"]), 5),
                    hole_kind=hkind,
                    angular_coverage_deg=round(cov_deg, 2),
                    face_count=g["face_count"],
                )
            )
        elif g["concavity"] == "convex" and cov_deg >= 355.0:
            bosses.append(
                CylindricalBossFeature(
                    center_mm=[round(float(v), 5) for v in center],
                    axis=[round(float(v), 6) for v in g["d_can"]],
                    diameter_mm=round(2.0 * r, 5),
                    radius_mm=round(r, 5),
                    length_mm=round(length, 5),
                    angular_coverage_deg=round(cov_deg, 2),
                    face_count=g["face_count"],
                )
            )
        else:
            # Partial cylindrical arc -> fillet or curved wall
            fillet_arcs.append(
                FilletArcFeature(
                    radius_mm=round(r, 5),
                    concavity=(
                        "concave_internal"
                        if g["concavity"] == "concave"
                        else ("convex_external" if g["concavity"] == "convex" else "unknown")
                    ),
                    angular_coverage_deg=round(cov_deg, 2),
                    axis=[round(float(v), 6) for v in g["d_can"]],
                    length_mm=round(length, 5),
                )
            )

    # Mark coaxial stepped/counterbore holes ONLY when they connect directly (open passage, no solid septum!)
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            h1, h2 = holes[i], holes[j]
            d1 = np.array(h1.axis)
            d2 = np.array(h2.axis)
            if abs(float(np.dot(d1, d2))) > 0.9999:
                c1 = np.array(h1.center_mm)
                c2 = np.array(h2.center_mm)
                if _line_distance(c1, d1, c2) < 0.05 and abs(h1.diameter_mm - h2.diameter_mm) > 0.05:
                    t1_lo, t1_hi = h1.axial_min_mm, h1.axial_max_mm
                    t2_lo, t2_hi = h2.axial_min_mm, h2.axial_max_mm
                    if (
                        t1_lo is not None
                        and t1_hi is not None
                        and t2_lo is not None
                        and t2_hi is not None
                    ):
                        # Require tight axial contact/overlap (<= 0.05 mm) AND open void (not solid septum) on axis at junction
                        gap = max(t1_lo - t2_hi, t2_lo - t1_hi)
                        if gap > 0.05:
                            continue
                        o_axis, d_axis = _canonicalize_axis(c1, d1)
                        t_junc = (
                            0.5 * (t1_hi + t2_lo)
                            if t1_hi <= t2_lo + 0.05
                            else 0.5 * (t2_hi + t1_lo)
                        )
                        junc_pt = o_axis + t_junc * d_axis
                        if _classify_point_in_solids(solids, junc_pt) == "IN":
                            continue
                    h1.is_stepped_member = True
                    h2.is_stepped_member = True
                    if h1.hole_kind == "through":
                        h1.hole_kind = "stepped_segment"
                    if h2.hole_kind == "through":
                        h2.hole_kind = "stepped_segment"

    holes.sort(key=lambda h: (h.center_mm[0], h.center_mm[1], h.center_mm[2], h.diameter_mm))
    bosses.sort(key=lambda b: (b.center_mm[0], b.center_mm[1], b.center_mm[2], b.diameter_mm))
    return surface_counts, holes, bosses, fillet_arcs, cones, spheres, chamfers


def inspect_step_file(step_path: Path | str) -> GeometryInspection:
    """Run full independent OCP geometry inspection on a STEP file."""
    t0 = time.perf_counter()
    p = Path(step_path)
    schema, unit = parse_step_metadata(p)
    shape = load_step_shape(p)

    analyzer = BRepCheck_Analyzer(shape)
    valid = bool(analyzer.IsValid())
    solids = _get_solids(shape)
    solid_count = len(solids)
    shell_count = _count_subshapes(shape, TopAbs_SHELL)
    face_count = _count_subshapes(shape, TopAbs_FACE)
    edge_count = _count_subshapes(shape, TopAbs_EDGE)
    vertex_count = _count_subshapes(shape, TopAbs_VERTEX)

    is_closed = solid_count > 0
    for s in solids:
        sh_exp = TopExp_Explorer(s, TopAbs_SHELL)
        has_shell = False
        while sh_exp.More():
            has_shell = True
            sh = sh_exp.Current()
            if not (bool(sh.Closed()) or bool(BRep_Tool.IsClosed_s(sh))):
                is_closed = False
            sh_exp.Next()
        if not has_shell:
            is_closed = False
    vol = compute_volume_mm3(shape)
    area = compute_surface_area_mm2(shape)
    centroid = compute_centroid_mm(shape)
    bbox = compute_exact_bbox_mm(shape)

    surf_counts, holes, bosses, fillets, cones, spheres, chamfers = _analyze_cylinders_and_features(
        shape, solids
    )

    limitations: list[str] = []
    if surf_counts.get("bspline", 0) > 0:
        limitations.append(
            f"Contains {surf_counts['bspline']} B-Spline/freeform faces; analytic feature extraction only covers analytic surfaces."
        )
    if solid_count == 0:
        limitations.append("No closed B-Rep solid found; concavity-based hole classification is unreliable.")

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return GeometryInspection(
        file_path=str(p),
        step_schema=schema,
        step_length_unit=unit,
        topology_valid=valid,
        is_closed=is_closed,
        solid_count=solid_count,
        shell_count=shell_count,
        face_count=face_count,
        edge_count=edge_count,
        vertex_count=vertex_count,
        surface_type_counts=surf_counts,
        volume_mm3=round(vol, 6),
        surface_area_mm2=round(area, 6),
        centroid_mm=centroid,
        bbox_mm=bbox,
        holes=holes,
        bosses=bosses,
        fillet_arcs=fillets,
        cones=cones,
        spheres=spheres,
        chamfer_candidates=chamfers,
        limitations=limitations,
        elapsed_ms=elapsed_ms,
    )


def tessellate_shape(
    shape: TopoDS_Shape, linear_deflection: float = 0.25, angular_deflection: float = 0.5
) -> tuple[np.ndarray, np.ndarray]:
    """Tessellate a TopoDS_Shape into (vertices Nx3 float64, triangles Mx3 int32)."""
    BRepMesh_IncrementalMesh(shape, linear_deflection, False, angular_deflection, True)
    verts: list[list[float]] = []
    tris: list[list[int]] = []
    offset = 0

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _as_face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is not None:
            trsf = loc.Transformation()
            n_nodes = tri.NbNodes()
            for i in range(1, n_nodes + 1):
                pt = tri.Node(i).Transformed(trsf)
                verts.append([float(pt.X()), float(pt.Y()), float(pt.Z())])
            reversed_face = face.Orientation() == 1  # TopAbs_REVERSED == 1
            n_tris = tri.NbTriangles()
            for i in range(1, n_tris + 1):
                t = tri.Triangle(i)
                i1, i2, i3 = t.Get()
                if reversed_face:
                    tris.append([offset + i1 - 1, offset + i3 - 1, offset + i2 - 1])
                else:
                    tris.append([offset + i1 - 1, offset + i2 - 1, offset + i3 - 1])
            offset += n_nodes
        exp.Next()

    if not verts or not tris:
        return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.int32)
    return np.asarray(verts, dtype=np.float64), np.asarray(tris, dtype=np.int32)


def sample_surface_points(
    shape: TopoDS_Shape, n_points: int = 4000, seed: int = 42, linear_deflection: float | None = None
) -> np.ndarray:
    """Deterministically sample points uniformly by surface area on the tessellated B-Rep."""
    bbox = compute_exact_bbox_mm(shape)
    diag = math.sqrt(sum(s * s for s in bbox.size_mm))
    defl = linear_deflection if linear_deflection is not None else max(0.02, min(0.25, diag * 0.0015))
    verts, tris = tessellate_shape(shape, linear_deflection=defl, angular_deflection=0.35)
    if len(tris) == 0:
        return np.zeros((0, 3), dtype=np.float64)

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    areas = 0.5 * np.linalg.norm(cross, axis=1)
    total_area = float(np.sum(areas))
    if total_area <= 0.0:
        return v0[:n_points]

    rng = np.random.default_rng(seed)
    probs = areas / total_area
    chosen = rng.choice(len(tris), size=n_points, p=probs)
    r1 = np.sqrt(rng.random(n_points))[:, None]
    r2 = rng.random(n_points)[:, None]
    pts = (1.0 - r1) * v0[chosen] + r1 * (1.0 - r2) * v1[chosen] + (r1 * r2) * v2[chosen]
    return pts


def _extract_boundary_faces_compound(shape: TopoDS_Shape) -> TopoDS_Compound:
    """Build a TopoDS_Compound of boundary faces ONLY (excluding solid interiors).

    Critical for exact boundary-to-boundary distance: BRepExtrema_DistShapeShape(vertex, solid)
    returns 0.0 for points strictly inside a solid, which would miss internal closed cavities!
    Measuring distance against the boundary face compound gives true surface distance.
    """
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        builder.Add(comp, _as_face(exp.Current()))
        exp.Next()
    return comp


def sample_exact_brep_points(
    shape: TopoDS_Shape, max_points: int = 360, seed: int = 42
) -> np.ndarray:
    """Sample points lying EXACTLY on EVERY B-Rep face (guaranteeing full face coverage)."""
    bbox = compute_exact_bbox_mm(shape)
    diag = math.sqrt(sum(s * s for s in bbox.size_mm))
    defl = max(0.01, min(0.15, diag * 0.001))
    BRepMesh_IncrementalMesh(shape, defl, False, 0.35, True)

    per_face_pts: list[np.ndarray] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = _as_face(exp.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        fpts: list[list[float]] = []
        if tri is not None:
            trsf = loc.Transformation()
            n_nodes = tri.NbNodes()
            # Mesh vertices lie strictly on the true analytic B-Rep surface!
            step = max(1, n_nodes // 40)
            for i in range(1, n_nodes + 1, step):
                pt = tri.Node(i).Transformed(trsf)
                fpts.append([float(pt.X()), float(pt.Y()), float(pt.Z())])
            # Also include planar face triangle centroids (exact on planes)
            surf = BRepAdaptor_Surface(face, True)
            if surf.GetType() == GeomAbs_Plane and tri.NbTriangles() > 0:
                n_t = tri.NbTriangles()
                tstep = max(1, n_t // 12)
                for i in range(1, n_t + 1, tstep):
                    i1, i2, i3 = tri.Triangle(i).Get()
                    p1 = tri.Node(i1).Transformed(trsf)
                    p2 = tri.Node(i2).Transformed(trsf)
                    p3 = tri.Node(i3).Transformed(trsf)
                    fpts.append([
                        (p1.X() + p2.X() + p3.X()) / 3.0,
                        (p1.Y() + p2.Y() + p3.Y()) / 3.0,
                        (p1.Z() + p2.Z() + p3.Z()) / 3.0,
                    ])
        if not fpts:
            # Never silently skip a face that failed tessellation/sampling
            return np.zeros((0, 3), dtype=np.float64)
        per_face_pts.append(np.asarray(fpts, dtype=np.float64))
        exp.Next()

    if not per_face_pts:
        return np.zeros((0, 3), dtype=np.float64)

    rng = np.random.default_rng(seed)
    n_faces = len(per_face_pts)
    # Guarantee at least 3 exact points per face so small internal cavities or fillets are never dropped
    effective_budget = max(max_points, 3 * n_faces)
    quota_per_face = max(3, effective_budget // max(1, n_faces))
    chosen: list[np.ndarray] = []
    for arr in per_face_pts:
        if len(arr) <= quota_per_face:
            chosen.append(arr)
        else:
            idx = rng.choice(len(arr), size=quota_per_face, replace=False)
            chosen.append(arr[idx])
    return np.vstack(chosen)


def compute_exact_brep_surface_distances(
    shape_a: TopoDS_Shape, shape_b: TopoDS_Shape, max_points: int = 300
) -> tuple[float, float, float]:
    """Compute exact symmetric point-to-B-Rep BOUNDARY surface distances (Hausdorff, mean, p95) in mm."""
    pts_a = sample_exact_brep_points(shape_a, max_points=max_points, seed=42)
    pts_b = sample_exact_brep_points(shape_b, max_points=max_points, seed=43)
    if len(pts_a) == 0 or len(pts_b) == 0:
        return float("inf"), float("inf"), float("inf")

    faces_a = _extract_boundary_faces_compound(shape_a)
    faces_b = _extract_boundary_faces_compound(shape_b)

    d_ab: list[float] = []
    for pt in pts_a:
        v = BRepBuilderAPI_MakeVertex(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2]))).Vertex()
        ex = BRepExtrema_DistShapeShape(v, faces_b)
        if not ex.IsDone():
            return float("inf"), float("inf"), float("inf")
        d_ab.append(float(ex.Value()))

    d_ba: list[float] = []
    for pt in pts_b:
        v = BRepBuilderAPI_MakeVertex(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2]))).Vertex()
        ex = BRepExtrema_DistShapeShape(v, faces_a)
        if not ex.IsDone():
            return float("inf"), float("inf"), float("inf")
        d_ba.append(float(ex.Value()))

    arr_ab = np.asarray(d_ab, dtype=np.float64)
    arr_ba = np.asarray(d_ba, dtype=np.float64)
    both = np.concatenate([arr_ab, arr_ba])
    hausdorff = float(max(np.max(arr_ab), np.max(arr_ba)))
    mean_d = float(0.5 * (np.mean(arr_ab) + np.mean(arr_ba)))
    p95 = float(np.percentile(both, 95))
    return round(hausdorff, 6), round(mean_d, 6), round(p95, 6)


def compute_surface_distances(
    pts_a: np.ndarray, pts_b: np.ndarray
) -> tuple[float, float, float]:
    """Compute symmetric (hausdorff_max_mm, chamfer_mean_mm, p95_mm) between point clouds."""
    if len(pts_a) == 0 or len(pts_b) == 0:
        return float("inf"), float("inf"), float("inf")
    tree_a = cKDTree(pts_a)
    tree_b = cKDTree(pts_b)
    d_ab, _ = tree_b.query(pts_a, k=1)
    d_ba, _ = tree_a.query(pts_b, k=1)
    both = np.concatenate([d_ab, d_ba])
    hausdorff = float(max(np.max(d_ab), np.max(d_ba)))
    mean_d = float(0.5 * (np.mean(d_ab) + np.mean(d_ba)))
    p95 = float(np.percentile(both, 95))
    return round(hausdorff, 6), round(mean_d, 6), round(p95, 6)


def compute_boolean_symmetric_diff(
    shape_a: TopoDS_Shape, shape_b: TopoDS_Shape
) -> dict[str, Any]:
    """Compute bidirectional boolean differences A\\B, B\\A, symmetric diff volume, and IoU."""
    vol_a = compute_volume_mm3(shape_a)
    try:
        cut_ab = BRepAlgoAPI_Cut(shape_a, shape_b)
        cut_ab.Build()
        if not cut_ab.IsDone():
            return {"status": "CUT_AB_FAILED", "a_minus_b": None, "b_minus_a": None, "sym_diff": None, "iou": None}
        vol_ab = max(0.0, compute_volume_mm3(cut_ab.Shape()))

        cut_ba = BRepAlgoAPI_Cut(shape_b, shape_a)
        cut_ba.Build()
        if not cut_ba.IsDone():
            return {"status": "CUT_BA_FAILED", "a_minus_b": round(vol_ab, 6), "b_minus_a": None, "sym_diff": None, "iou": None}
        vol_ba = max(0.0, compute_volume_mm3(cut_ba.Shape()))

        sym_diff = vol_ab + vol_ba
        vol_inter = max(0.0, vol_a - vol_ab)
        vol_union = max(1e-12, vol_a + vol_ba)
        iou = max(0.0, min(1.0, vol_inter / vol_union))
        return {
            "status": "OK",
            "a_minus_b": round(vol_ab, 6),
            "b_minus_a": round(vol_ba, 6),
            "sym_diff": round(sym_diff, 6),
            "iou": round(iou, 6),
        }
    except Exception as exc:
        return {"status": f"ERROR:{type(exc).__name__}:{exc}", "a_minus_b": None, "b_minus_a": None, "sym_diff": None, "iou": None}


def _apply_rigid_transform(shape: TopoDS_Shape, rot_mat: np.ndarray, trans: np.ndarray) -> TopoDS_Shape:
    """Apply 3x3 rotation matrix R and translation t (p' = R p + t) to a TopoDS_Shape."""
    trsf = gp_Trsf()
    trsf.SetValues(
        float(rot_mat[0, 0]), float(rot_mat[0, 1]), float(rot_mat[0, 2]), float(trans[0]),
        float(rot_mat[1, 0]), float(rot_mat[1, 1]), float(rot_mat[1, 2]), float(trans[1]),
        float(rot_mat[2, 0]), float(rot_mat[2, 1]), float(rot_mat[2, 2]), float(trans[2]),
    )
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _icp_refine(src: np.ndarray, dst: np.ndarray, max_iter: int = 20) -> tuple[np.ndarray, np.ndarray]:
    """Simple SVD-based rigid ICP refinement mapping src -> dst."""
    R_tot = np.eye(3)
    t_tot = np.zeros(3)
    cur = src.copy()
    tree = cKDTree(dst)
    for _ in range(max_iter):
        dists, idx = tree.query(cur, k=1)
        matched = dst[idx]
        c_src = np.mean(cur, axis=0)
        c_dst = np.mean(matched, axis=0)
        H = (cur - c_src).T @ (matched - c_dst)
        U, _, Vt = np.linalg.svd(H)
        R = Vt.T @ U.T
        if np.linalg.det(R) < 0:
            Vt[-1, :] *= -1
            R = Vt.T @ U.T
        t = c_dst - R @ c_src
        cur = (cur @ R.T) + t
        R_tot = R @ R_tot
        t_tot = R @ t_tot + t
        if float(np.mean(dists)) < 1e-4:
            break
    return R_tot, t_tot


def _principal_inertia_frame(shape: TopoDS_Shape) -> tuple[np.ndarray, np.ndarray]:
    """Compute exact analytical centroid and right-handed 3x3 principal inertia axes matrix."""
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    cm = props.CentreOfMass()
    c = np.array([float(cm.X()), float(cm.Y()), float(cm.Z())], dtype=float)
    pp = props.PrincipalProperties()
    a1 = pp.FirstAxisOfInertia()
    a2 = pp.SecondAxisOfInertia()
    a3 = pp.ThirdAxisOfInertia()
    v1 = np.array([float(a1.X()), float(a1.Y()), float(a1.Z())], dtype=float)
    v2 = np.array([float(a2.X()), float(a2.Y()), float(a2.Z())], dtype=float)
    v3 = np.array([float(a3.X()), float(a3.Y()), float(a3.Z())], dtype=float)
    frame = np.column_stack([v1 / np.linalg.norm(v1), v2 / np.linalg.norm(v2), v3 / np.linalg.norm(v3)])
    if np.linalg.det(frame) < 0:
        frame[:, 2] *= -1.0
    return c, frame


def estimate_rigid_alignment(
    expected_shape: TopoDS_Shape, actual_shape: TopoDS_Shape, n_points: int = 2500
) -> tuple[TopoDS_Shape, np.ndarray, np.ndarray, float]:
    """Align actual_shape onto expected_shape via exact analytical principal inertia axes
    (+ 24 proper axis/sign permutations, falling back to ICP only if residual > 0.05 mm)."""
    c_exp, vec_exp = _principal_inertia_frame(expected_shape)
    c_act, vec_act = _principal_inertia_frame(actual_shape)

    pts_exp = sample_exact_brep_points(expected_shape, max_points=300, seed=101)
    pts_act = sample_exact_brep_points(actual_shape, max_points=300, seed=202)
    pts_exp_dense = sample_surface_points(expected_shape, n_points=n_points, seed=101)
    pts_act_dense = sample_surface_points(actual_shape, n_points=n_points, seed=202)

    sign_flips = [
        np.diag([1.0, 1.0, 1.0]),
        np.diag([1.0, -1.0, -1.0]),
        np.diag([-1.0, 1.0, -1.0]),
        np.diag([-1.0, -1.0, 1.0]),
    ]
    candidates: list[np.ndarray] = [np.eye(3)]
    perms = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]]
    for p in perms:
        P = vec_act[:, p].copy()
        if np.linalg.det(P) < 0:
            P[:, 2] *= -1.0
        for sf in sign_flips:
            candidates.append(vec_exp @ sf @ P.T)

    # First screen candidates quickly using dense KDTree, then verify top 4 with exact BRepExtrema
    tree_exp = cKDTree(pts_exp_dense)
    scored: list[tuple[float, np.ndarray, np.ndarray]] = []
    for R0 in candidates:
        t0 = c_exp - R0 @ c_act
        pts_try = (pts_act_dense @ R0.T) + t0
        d, _ = tree_exp.query(pts_try, k=1)
        scored.append((float(np.mean(d)), R0, t0))
    scored.sort(key=lambda x: x[0])

    # Score top 4 exact analytical candidates via exact BRepExtrema on boundary faces
    exp_faces = _extract_boundary_faces_compound(expected_shape)
    best_exact = float("inf")
    best_R = scored[0][1]
    best_t = scored[0][2]
    for _, R0, t0 in scored[:4]:
        pts_try = (pts_act[:80] @ R0.T) + t0
        dists = []
        for pt in pts_try:
            v = BRepBuilderAPI_MakeVertex(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2]))).Vertex()
            ex = BRepExtrema_DistShapeShape(v, exp_faces)
            if ex.IsDone():
                dists.append(float(ex.Value()))
        score = float(np.max(dists)) if dists else float("inf")
        if score < best_exact:
            best_exact = score
            best_R = R0
            best_t = t0

    R_final, t_final = best_R, best_t
    # Only run ICP if analytical inertia alignment still has residual > 0.05 mm
    if best_exact > 0.05 and len(pts_exp) > 0:
        pts_init = (pts_act_dense @ best_R.T) + best_t
        R_icp, t_icp = _icp_refine(pts_init, pts_exp_dense, max_iter=25)
        R_final = R_icp @ best_R
        t_final = R_icp @ best_t + t_icp

    tr = float(np.trace(R_final))
    cos_a = max(-1.0, min(1.0, 0.5 * (tr - 1.0)))
    rot_deg = math.degrees(math.acos(cos_a))

    aligned_shape = _apply_rigid_transform(actual_shape, R_final, t_final)
    return aligned_shape, R_final, t_final, round(rot_deg, 4)


def export_compact_mesh_json(
    step_path: Path | str, max_triangles: int = 3500
) -> dict[str, Any]:
    """Export a lightweight mesh dict (verts, faces, bbox) for standalone HTML 3D Canvas viewer."""
    shape = load_step_shape(Path(step_path))
    bbox = compute_exact_bbox_mm(shape)
    diag = math.sqrt(sum(s * s for s in bbox.size_mm))
    defl = max(0.08, diag * 0.006)
    verts, tris = tessellate_shape(shape, linear_deflection=defl, angular_deflection=0.55)
    # If too dense, coarsen once
    if len(tris) > max_triangles:
        verts, tris = tessellate_shape(shape, linear_deflection=defl * 2.5, angular_deflection=0.85)

    # Deduplicate vertices to shrink HTML payload
    if len(verts) > 0:
        rounded = np.round(verts, 3)
        uniq_v, inv = np.unique(rounded, axis=0, return_inverse=True)
        new_tris = inv[tris]
        verts_list = [[round(float(x), 2) for x in v] for v in uniq_v]
        tris_list = [[int(a), int(b), int(c)] for a, b, c in new_tris]
    else:
        verts_list, tris_list = [], []

    return {
        "verts": verts_list,
        "tris": tris_list,
        "bbox_min": bbox.min_mm,
        "bbox_max": bbox.max_mm,
    }
