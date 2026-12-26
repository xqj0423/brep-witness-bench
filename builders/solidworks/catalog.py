"""Parametric catalog of 30 standard benchmark parts (Groups A-F), 5 Group F decoys,
22 controlled adversarial error models (ADV01-ADV22), and 5 equivalent models (EQ01-EQ05).

Every part is built parametrically in SOLIDWORKS 2026 (MMGS unless testing wrong units)
with clean coordinate conventions (Front Plane = XY, extruded along +Z by default).
"""

from __future__ import annotations

import math
from typing import Any

from builders.solidworks import sw_core as sw

# ---------------------------------------------------------------------------
# Reusable SOLIDWORKS feature primitives
# ---------------------------------------------------------------------------

def _sketch_poly_and_revolve_z(
    doc: Any,
    pts_yz_mm: list[tuple[float, float]],
    axis_z_len_mm: float = 60.0,
) -> Any:
    """Draw a closed polygon in Right plane (X=0, Y, Z) and revolve 360 deg around +Z."""
    sm = sw.com_val(doc, "SketchManager")
    fm = sw.com_val(doc, "FeatureManager")
    sk = sw.open_sketch_on_plane(doc, "Right")

    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        # Centerline along Z axis: (0, 0, 0) -> (0, 0, axis_z_len_mm)
        p_a = sw.model_to_sketch_pt(sk, (0.0, 0.0, 0.0))
        p_b = sw.model_to_sketch_pt(sk, (0.0, 0.0, axis_z_len_mm))
        cl = sm.CreateCenterLine(p_a[0], p_a[1], 0.0, p_b[0], p_b[1], 0.0)
        if cl is None:
            raise RuntimeError("CreateCenterLine failed")

        spts = [sw.model_to_sketch_pt(sk, (0.0, y, z)) for y, z in pts_yz_mm]
        for i in range(len(spts)):
            a = spts[i]
            b = spts[(i + 1) % len(spts)]
            seg = sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
            if seg is None:
                raise RuntimeError(f"CreateLine failed for segment {i}")
    finally:
        sm.AddToDB = old_db
    sk.MergePoints(1e-6)
    sk_feat = sw.close_sketch(doc)

    doc.ClearSelection2(True)
    sk_feat.Select2(False, 0)
    feat = fm.FeatureRevolve2(
        True, True, False, False, False, False,
        0, 0, sw.deg(360.0), 0.0,
        False, False, 0.0, 0.0, 0, 0.0, 0.0, True, True, True,
    )
    if feat is None:
        raise RuntimeError("FeatureRevolve2 failed")
    doc.ForceRebuild3(False)
    return feat


def _build_plate_with_through_holes(
    doc: Any,
    length_mm: float,
    width_mm: float,
    thickness_mm: float,
    holes: list[dict[str, float]],
    fillet_r_mm: float | None = None,
    fillet_in_sketch: bool = False,
    origin_xy: tuple[float, float] = (0.0, 0.0),
) -> None:
    """Extrude plate [ox, ox+L] x [oy, oy+W] x [0, T], optionally fillet 4 vertical corners, cut holes."""
    ox, oy = origin_xy
    if fillet_r_mm and fillet_in_sketch:
        # Build rounded rectangle directly in 2D sketch (equivalent geometry, different feature tree!)
        sm = sw.com_val(doc, "SketchManager")
        sk = sw.open_sketch_on_plane(doc, "Front")
        r = fillet_r_mm
        old_db = sm.AddToDB
        sm.AddToDB = True
        try:
            # 4 straight sides + 4 quarter-circle corner arcs in XY
            lines = [
                ((ox + r, oy, 0), (ox + length_mm - r, oy, 0)),
                ((ox + length_mm, oy + r, 0), (ox + length_mm, oy + width_mm - r, 0)),
                ((ox + length_mm - r, oy + width_mm, 0), (ox + r, oy + width_mm, 0)),
                ((ox, oy + width_mm - r, 0), (ox, oy + r, 0)),
            ]
            for p1, p2 in lines:
                a = sw.model_to_sketch_pt(sk, p1)
                b = sw.model_to_sketch_pt(sk, p2)
                sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
            arcs = [
                ((ox + length_mm - r, oy + r, 0), (ox + length_mm - r, oy, 0), (ox + length_mm, oy + r, 0)),
                ((ox + length_mm - r, oy + width_mm - r, 0), (ox + length_mm, oy + width_mm - r, 0), (ox + length_mm - r, oy + width_mm, 0)),
                ((ox + r, oy + width_mm - r, 0), (ox + r, oy + width_mm, 0), (ox, oy + width_mm - r, 0)),
                ((ox + r, oy + r, 0), (ox, oy + r, 0), (ox + r, oy, 0)),
            ]
            for c, p1, p2 in arcs:
                sc = sw.model_to_sketch_pt(sk, c)
                s1 = sw.model_to_sketch_pt(sk, p1)
                s2 = sw.model_to_sketch_pt(sk, p2)
                sm.CreateArc(sc[0], sc[1], 0.0, s1[0], s1[1], 0.0, s2[0], s2[1], 0.0, 1)
        finally:
            sm.AddToDB = old_db
        sk.MergePoints(1e-6)
        sk_feat = sw.close_sketch(doc)
        sw.extrude_boss(doc, sk_feat, thickness_mm)
    else:
        sk = sw.open_sketch_on_plane(doc, "Front")
        sw.draw_rect_fully_defined(doc, sk, (ox, oy, 0.0), (ox + length_mm, oy + width_mm, 0.0))
        sk_feat = sw.close_sketch(doc)
        sw.extrude_boss(doc, sk_feat, thickness_mm)
        if fillet_r_mm:
            edges = [
                sw.find_edge_by_endpoints(doc, (ox, oy, 0.0), (ox, oy, thickness_mm)),
                sw.find_edge_by_endpoints(doc, (ox + length_mm, oy, 0.0), (ox + length_mm, oy, thickness_mm)),
                sw.find_edge_by_endpoints(doc, (ox + length_mm, oy + width_mm, 0.0), (ox + length_mm, oy + width_mm, thickness_mm)),
                sw.find_edge_by_endpoints(doc, (ox, oy + width_mm, 0.0), (ox, oy + width_mm, thickness_mm)),
            ]
            sw.add_const_fillet(doc, edges, fillet_r_mm, tangent_prop=False)

    if holes:
        top_face = sw.find_planar_face(
            doc, (0.0, 0.0, 1.0), contains_mm=(ox + length_mm / 2.0, oy + width_mm / 2.0, thickness_mm)
        )
        sk_h = sw.open_sketch_on_face(doc, top_face)
        for h in holes:
            sw.draw_circle_fully_defined(doc, sk_h, (h["x"], h["y"], thickness_mm), h["d"], origin_mm=(0.0, 0.0, thickness_mm))
        sk_h_feat = sw.close_sketch(doc)
        sw.extrude_cut(doc, sk_h_feat, through_all=True)


def _find_circular_edge_at_z(doc: Any, z_mm: float, radius_mm: float, tol_mm: float = 0.25) -> Any:
    """Find a circular edge lying in plane Z=z_mm with the given radius."""
    for body in doc.GetBodies2(0, True) or ():
        for edge in sw.com_val(body, "GetEdges") or ():
            curve = sw.com_val(edge, "GetCurve")
            if not sw.com_val(curve, "IsCircle"):
                continue
            cp = sw.com_val(curve, "CircleParams")
            # CircleParams: (cx, cy, cz, ax, ay, az, r) in meters
            cz = float(cp[2]) * 1000.0
            r = float(cp[6]) * 1000.0
            if abs(cz - z_mm) <= tol_mm and abs(r - radius_mm) <= tol_mm:
                return edge
    raise RuntimeError(f"Circular edge at Z={z_mm}, R={radius_mm} not found")


def _build_l_profile_y_extrude(
    doc: Any,
    length_mm: float,
    width_mm: float,
    base_h_mm: float,
    upright_l_mm: float,
    total_h_mm: float,
    fillet_r_mm: float | None = None,
) -> None:
    """Build an L-shaped extrusion spanning X in [0,L], Y in [0,W], Z in [0,total_h]."""
    # Base rectangle on Front plane -> extrude along +Z by base_h
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk1, (0.0, 0.0, 0.0), (length_mm, width_mm, 0.0))
    f1 = sw.close_sketch(doc)
    sw.extrude_boss(doc, f1, base_h_mm)

    # Upright step on top face Z=base_h -> extrude along +Z by (total_h - base_h)
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(upright_l_mm / 2.0, width_mm / 2.0, base_h_mm))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_rect_fully_defined(doc, sk2, (0.0, 0.0, base_h_mm), (upright_l_mm, width_mm, base_h_mm), origin_mm=(0.0, 0.0, base_h_mm))
    f2 = sw.close_sketch(doc)
    sw.extrude_boss(doc, f2, total_h_mm - base_h_mm, merge=True)

    if fillet_r_mm:
        inner_edge = sw.find_edge_by_endpoints(doc, (upright_l_mm, 0.0, base_h_mm), (upright_l_mm, width_mm, base_h_mm))
        sw.add_const_fillet(doc, [inner_edge], fillet_r_mm, tangent_prop=False)


# ---------------------------------------------------------------------------
# Builders for each of the 30 Standard Benchmark Parts
# ---------------------------------------------------------------------------

def build_A01(doc: Any, p: dict[str, Any]) -> None:
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (p["length_mm"], p["width_mm"], 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), p["height_mm"])


def build_A02(doc: Any, p: dict[str, Any]) -> None:
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk, (0.0, 0.0, 0.0), p["diameter_mm"])
    sw.extrude_boss(doc, sw.close_sketch(doc), p["height_mm"])


def build_A03(doc: Any, p: dict[str, Any]) -> None:
    r1, r2, h = p["bottom_radius_mm"], p["top_radius_mm"], p["height_mm"]
    _sketch_poly_and_revolve_z(doc, [(0.0, 0.0), (r1, 0.0), (r2, h), (0.0, h)], axis_z_len_mm=h + 10.0)


def build_A04(doc: Any, p: dict[str, Any]) -> None:
    r = p["diameter_mm"] / 2.0
    sm = sw.com_val(doc, "SketchManager")
    fm = sw.com_val(doc, "FeatureManager")
    sk = sw.open_sketch_on_plane(doc, "Right")
    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        pa = sw.model_to_sketch_pt(sk, (0.0, 0.0, -r))
        pb = sw.model_to_sketch_pt(sk, (0.0, 0.0, r))
        pc = sw.model_to_sketch_pt(sk, (0.0, 0.0, 0.0))
        pm = sw.model_to_sketch_pt(sk, (0.0, r, 0.0))
        sm.CreateCenterLine(pa[0], pa[1], 0.0, pb[0], pb[1], 0.0)
        sm.CreateLine(pa[0], pa[1], 0.0, pb[0], pb[1], 0.0)
        # 3-point arc through (0,0,-r) -> (0,r,0) -> (0,0,r)
        sm.Create3PointArc(pa[0], pa[1], 0.0, pb[0], pb[1], 0.0, pm[0], pm[1], 0.0)
        _ = pc
    finally:
        sm.AddToDB = old_db
    sk.MergePoints(1e-6)
    sk_feat = sw.close_sketch(doc)
    doc.ClearSelection2(True)
    sk_feat.Select2(False, 0)
    feat = fm.FeatureRevolve2(
        True, True, False, False, False, False,
        0, 0, sw.deg(360.0), 0.0,
        False, False, 0.0, 0.0, 0, 0.0, 0.0, True, True, True,
    )
    if feat is None:
        raise RuntimeError("Sphere FeatureRevolve2 failed")
    doc.ForceRebuild3(False)


def build_A05(doc: Any, p: dict[str, Any]) -> None:
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk, (0.0, 0.0, 0.0), p["outer_diameter_mm"])
    sw.draw_circle_fully_defined(doc, sk, (0.0, 0.0, 0.0), p["inner_diameter_mm"])
    sw.extrude_boss(doc, sw.close_sketch(doc), p["length_mm"])


def build_B01(doc: Any, p: dict[str, Any]) -> None:
    _build_plate_with_through_holes(
        doc, p["length_mm"], p["width_mm"], p["thickness_mm"],
        [{"x": p["hole_x_mm"], "y": p["hole_y_mm"], "d": p["hole_diameter_mm"]}],
    )


def build_B02(doc: Any, p: dict[str, Any]) -> None:
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (p["length_mm"], p["width_mm"], 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), p["thickness_mm"])
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_circle_fully_defined(doc, sk2, (p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]), p["hole_diameter_mm"], origin_mm=(0.0, 0.0, p["thickness_mm"]))
    sw.extrude_cut(doc, sw.close_sketch(doc), depth_mm=p["hole_depth_mm"], through_all=False)


def build_B03(doc: Any, p: dict[str, Any]) -> None:
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (p["length_mm"], p["width_mm"], 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), p["thickness_mm"])
    # 1. Through lower bore
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]))
    sk_lo = sw.open_sketch_on_face(doc, top_f)
    sw.draw_circle_fully_defined(doc, sk_lo, (p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]), p["lower_diameter_mm"], origin_mm=(0.0, 0.0, p["thickness_mm"]))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)
    # 2. Upper counterbore
    top_f2 = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(5.0, 5.0, p["thickness_mm"]))
    sk_up = sw.open_sketch_on_face(doc, top_f2)
    sw.draw_circle_fully_defined(doc, sk_up, (p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]), p["upper_diameter_mm"], origin_mm=(0.0, 0.0, p["thickness_mm"]))
    sw.extrude_cut(doc, sw.close_sketch(doc), depth_mm=p["upper_depth_mm"], through_all=False)


def build_B04(doc: Any, p: dict[str, Any]) -> None:
    _build_plate_with_through_holes(
        doc, p["length_mm"], p["width_mm"], p["thickness_mm"],
        [{"x": p["hole_x_mm"], "y": p["hole_y_mm"], "d": p["through_diameter_mm"]}],
    )
    r_th = p["through_diameter_mm"] / 2.0
    r_cs = p["countersink_diameter_mm"] / 2.0
    half_rad = math.radians(p["countersink_angle_deg"] / 2.0)
    d_rad = r_cs - r_th
    h_cs = d_rad / math.tan(half_rad)
    # Apply chamfer on top circular edge (at Z=thickness): Distance-Distance with d_rad on top face and h_cs down cylinder wall
    edge = _find_circular_edge_at_z(doc, p["thickness_mm"], r_th)
    fm = sw.com_val(doc, "FeatureManager")
    if abs(p["countersink_angle_deg"] - 90.0) < 1e-4:
        sw.add_equal_chamfer(doc, edge, d_rad)
    else:
        # Distance-Distance chamfer: verify top opening radius matches r_cs
        for flip, swap in ((False, False), (True, False), (False, True)):
            e = _find_circular_edge_at_z(doc, p["thickness_mm"], r_th)
            doc.ClearSelection2(True)
            sw.select_ent(e, append=False)
            opts = 4 | (1 if flip else 0)
            w = sw.mm(h_cs if swap else d_rad)
            od = sw.mm(d_rad if swap else h_cs)
            feat = fm.InsertFeatureChamfer(opts, 2, w, 0.0, od, 0.0, 0.0, 0.0)
            doc.ClearSelection2(True)
            if feat is None:
                continue
            doc.ForceRebuild3(False)
            try:
                _find_circular_edge_at_z(doc, p["thickness_mm"], r_cs, tol_mm=0.15)
                break
            except RuntimeError:
                doc.ClearSelection2(True)
                feat.Select2(False, 0)
                doc.Extension.DeleteSelection2(0)
                doc.ClearSelection2(True)
                doc.ForceRebuild3(False)


def build_plate_holes(doc: Any, p: dict[str, Any]) -> None:
    _build_plate_with_through_holes(
        doc, p["length_mm"], p["width_mm"], p["thickness_mm"], p["holes"],
        fillet_r_mm=p.get("fillet_radius_mm"),
    )


def build_C01(doc: Any, p: dict[str, Any]) -> None:
    build_A01(doc, p)
    e = sw.find_edge_by_endpoints(doc, (p["length_mm"], p["width_mm"], 0.0), (p["length_mm"], p["width_mm"], p["height_mm"]))
    sw.add_const_fillet(doc, [e], p["fillet_radius_mm"], tangent_prop=False)


def build_C03(doc: Any, p: dict[str, Any]) -> None:
    _build_l_profile_y_extrude(
        doc, p["length_mm"], p["width_mm"], p["base_height_mm"],
        p["upright_length_mm"], p["total_height_mm"], fillet_r_mm=p["fillet_radius_mm"],
    )


def build_C04(doc: Any, p: dict[str, Any]) -> None:
    build_A01(doc, p)
    e = sw.find_edge_by_endpoints(doc, (0.0, 0.0, p["height_mm"]), (p["length_mm"], 0.0, p["height_mm"]))
    sw.add_equal_chamfer(doc, e, p["chamfer_y_mm"])


def build_C05(doc: Any, p: dict[str, Any]) -> None:
    build_A01(doc, p)
    sw.add_measured_asym_chamfer(
        doc,
        (0.0, 0.0, p["height_mm"]),
        (p["length_mm"], 0.0, p["height_mm"]),
        ref_face_normal=(0.0, 0.0, 1.0),
        ref_face_pt=(p["length_mm"] / 2.0, p["width_mm"] - 5.0, p["height_mm"]),
        d_ref_mm=p["chamfer_y_mm"],
        d_other_mm=p["chamfer_z_mm"],
    )


def build_D03(doc: Any, p: dict[str, Any]) -> None:
    # Disc + center bore
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk, (0.0, 0.0, 0.0), p["outer_diameter_mm"])
    sw.draw_circle_fully_defined(doc, sk, (0.0, 0.0, 0.0), p["center_bore_mm"])
    sw.extrude_boss(doc, sw.close_sketch(doc), p["thickness_mm"])
    # Bolt circle holes
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["outer_diameter_mm"] / 2.0 - 4.0, 0.0, p["thickness_mm"]))
    sk_h = sw.open_sketch_on_face(doc, top_f)
    phase = p.get("start_angle_deg", 0.0)
    r_pcd = p["pcd_mm"] / 2.0
    for k in range(p["bolt_count"]):
        ang = math.radians(phase + 360.0 * k / p["bolt_count"])
        sw.draw_circle_fully_defined(
            doc, sk_h, (r_pcd * math.cos(ang), r_pcd * math.sin(ang), p["thickness_mm"]),
            p["bolt_diameter_mm"], origin_mm=(0.0, 0.0, p["thickness_mm"]),
        )
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def build_D04(doc: Any, p: dict[str, Any], translate_instead_of_mirror: bool = False) -> None:
    L, W, T = p["length_mm"], p["width_mm"], p["thickness_mm"]
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (-L / 2.0, 0.0, 0.0), (L / 2.0, W, 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), T)

    bx1, bx2, by1, by2, bh = p["boss_x1_mm"], p["boss_x2_mm"], p["boss_y1_mm"], p["boss_y2_mm"], p["boss_height_mm"]
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(0.0, W / 2.0, T))
    sk_b = sw.open_sketch_on_face(doc, top_f)
    # +X boss
    sw.draw_rect_fully_defined(doc, sk_b, (bx1, by1, T), (bx2, by2, T), origin_mm=(0.0, 0.0, T))
    # Mirrored -X boss (or wrong translated boss in ADV12!)
    if translate_instead_of_mirror:
        # Wrong mirror direction: reflected across Y=W/2 instead of X=0 (same volume & area, wrong mirror plane!)
        sw.draw_rect_fully_defined(doc, sk_b, (-bx2, W - by2, T), (-bx1, W - by1, T), origin_mm=(0.0, 0.0, T))
    else:
        sw.draw_rect_fully_defined(doc, sk_b, (-bx2, by1, T), (-bx1, by2, T), origin_mm=(0.0, 0.0, T))
    sw.extrude_boss(doc, sw.close_sketch(doc), bh, merge=True)

    # Cut through holes from bottom face Z=0 through all
    bot_f = sw.find_planar_face(doc, (0.0, 0.0, -1.0), contains_mm=(0.0, W / 2.0, 0.0))
    sk_h = sw.open_sketch_on_face(doc, bot_f)
    for h in p["holes"]:
        hx = h["x"]
        hy = (W - h["y"]) if (translate_instead_of_mirror and hx < 0) else h["y"]
        sw.draw_circle_fully_defined(doc, sk_h, (hx, hy, 0.0), h["d"], origin_mm=(0.0, 0.0, 0.0))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def build_E01(doc: Any, p: dict[str, Any]) -> None:
    d1, l1 = p["d1_mm"], p["l1_mm"]
    d2, l2 = p["d2_mm"], p["l2_mm"]
    d3, l3 = p["d3_mm"], p["l3_mm"]
    # Step 1: Z in [0, l1]
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk1, (0.0, 0.0, 0.0), d1)
    sw.extrude_boss(doc, sw.close_sketch(doc), l1)
    # Step 2: Z in [l1, l1+l2]
    f1 = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(0.0, 0.0, l1))
    sk2 = sw.open_sketch_on_face(doc, f1)
    sw.draw_circle_fully_defined(doc, sk2, (0.0, 0.0, l1), d2, origin_mm=(0.0, 0.0, l1))
    sw.extrude_boss(doc, sw.close_sketch(doc), l2, merge=True)
    # Step 3: Z in [l1+l2, l1+l2+l3]
    f2 = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(0.0, 0.0, l1 + l2))
    sk3 = sw.open_sketch_on_face(doc, f2)
    sw.draw_circle_fully_defined(doc, sk3, (0.0, 0.0, l1 + l2), d3, origin_mm=(0.0, 0.0, l1 + l2))
    sw.extrude_boss(doc, sw.close_sketch(doc), l3, merge=True)

    # Keyway cut: sketch on Front plane? Keyway spans X in [-kw/2, kw/2], Y in [R1-kd, R1+5], Z in [kz1, kz2]
    # Use Top plane (Y=0) -> wait: Top plane is XZ plane (Y=0), extruded cut in +Y? Easier: sketch on Z=0 face (Wait: kz1>0!).
    # Sketch on Top plane (XZ, Y=0) rectangle X in [-kw/2, kw/2], Z in [kz1, kz2], then cut from Y = R1 - kd upward?
    # Even cleaner: sketch on Right plane? No! Create an offset cut from Top plane (Y=0):
    # Wait: FeatureCut4 has StartCondition=Offset (FromOffset=3)! Let's test or use even simpler:
    # Sketch on Z=0 face? Wait: if keyway starts at Z=0 (`kz1=0`), a blind cut from Z=0 of depth `kz2` with rect X in [-kw/2, kw/2], Y in [R1-kd, R1+4] is 100% EXACT and trivial!
    # Wait: what if kz1 > 0? We can create a reference plane at Y = R1 or use a cut with StartCondition=Offset!
    # Let's check: an open-end keyway (`kz1=0, kz2=20`) OR enclosed pocket keyway (`kz1=5, kz2=25`) via Top plane + StartOffset!
    # Actually: open-end keyway starting at shaft end Z=0 (`kz1=0, kz2=20`) is standard DIN 6885 end-milled keyway AND has exact closed-form area (only 1 end wall + open end -> wait, let's check math_truth.py!).
    # Wait: in math_truth.py we wrote `2.0 * a_key` (which is for an enclosed slot with TWO end walls at kz1 and kz2!).
    # Let's make sure the SW cut matches `kz1 > 0` (2 end walls!) by sketching on Top plane (XZ, Y=0) and cutting with StartCondition=Offset (`from_offset = R1 - kd`) in +Y through all!
    r1 = d1 / 2.0
    kw, kd, kz1, kz2 = p["key_width_mm"], p["key_depth_mm"], p["key_z1_mm"], p["key_z2_mm"]
    sk_k = sw.open_sketch_on_plane(doc, "Top")
    sw.draw_rect_fully_defined(doc, sk_k, (-kw / 2.0, 0.0, kz1), (kw / 2.0, 0.0, kz2))
    sk_k_feat = sw.close_sketch(doc)

    # Cut from Top plane (Y=0) with StartCondition = Offset (3) by (r1 - kd) in +Y direction, Through All!
    # Note: Top plane normal is +Y in SW. Check direction: FeatureCut4 arg `Dir` flips cut direction; `StartCondition=3, StartOffset=mm(r1-kd)`.
    fm = sw.com_val(doc, "FeatureManager")
    doc.ClearSelection2(True)
    sk_k_feat.Select2(False, 0)
    # Try +Y direction first (FlipDir=False, StartCondition=3=swStartOffset, StartOffset=mm(r1-kd), FlipStartOffset=False)
    # FeatureCut4 signature:
    # (Sd, Flip, Dir, T1, T2, D1, D2, Dchk1, Dchk2, Ddir1, Ddir2, Dang1, Dang2,
    #  OffsetReverse1, OffsetReverse2, TranslateSurface1, TranslateSurface2, NormalCut,
    #  UseFeatScope, UseAutoSelect, AssemblyFeatureScope, AutoSelectComponents, PropagateFeatureToParts,
    #  T0, StartOffset, FlipStartOffset, OptimizeGeometry)
    # Wait: in SW Top plane normal points +Y, and FeatureCut4 default cut goes -Y (downward), so Dir=True cuts +Y!
    # Let's verify via volume change after cut and flip if volume didn't decrease!
    v_before = sw.measure_sw_doc(doc)["volume_mm3"]
    feat = fm.FeatureCut4(
        True, False, True, 1, 0, 0.0, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False, False,
        True, True, True, True, False,
        3, sw.mm(r1 - kd), False, False,
    )
    doc.ForceRebuild3(False)
    v_after = sw.measure_sw_doc(doc)["volume_mm3"]
    if feat is None or (v_before - v_after) < 1.0:
        if feat is not None:
            doc.ClearSelection2(True)
            feat.Select2(False, 0)
            doc.Extension.DeleteSelection2(0)
            doc.ForceRebuild3(False)
        doc.ClearSelection2(True)
        sk_k_feat.Select2(False, 0)
        feat = fm.FeatureCut4(
            True, False, False, 1, 0, 0.0, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, False,
            True, True, True, True, False,
            3, sw.mm(r1 - kd), True, False,
        )
        doc.ForceRebuild3(False)
        v_after2 = sw.measure_sw_doc(doc)["volume_mm3"]
        if feat is None or (v_before - v_after2) < 1.0:
            raise RuntimeError(f"Keyway cut did not remove material (v_before={v_before}, v_after={v_after2})")


def build_E02(doc: Any, p: dict[str, Any], merge_hub: bool = True) -> None:
    Tf = p["flange_thickness_mm"]
    Hh = p["total_height_mm"] - Tf
    # Base flange disc
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk1, (0.0, 0.0, 0.0), p["flange_od_mm"])
    sw.extrude_boss(doc, sw.close_sketch(doc), Tf)
    # Raised hub
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(0.0, 0.0, Tf))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_circle_fully_defined(doc, sk2, (0.0, 0.0, Tf), p["hub_od_mm"], origin_mm=(0.0, 0.0, Tf))
    sw.extrude_boss(doc, sw.close_sketch(doc), Hh, merge=merge_hub)
    # Central through bore (from bottom face Z=0 through all so it cuts both merged or unmerged bodies!)
    bot_f = sw.find_planar_face(doc, (0.0, 0.0, -1.0), contains_mm=(0.0, 0.0, 0.0))
    sk3 = sw.open_sketch_on_face(doc, bot_f)
    sw.draw_circle_fully_defined(doc, sk3, (0.0, 0.0, 0.0), p["bore_id_mm"])
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)
    # 6 bolt holes on flange ring
    flange_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["flange_od_mm"] / 2.0 - 4.0, 0.0, Tf))
    sk4 = sw.open_sketch_on_face(doc, flange_f)
    r_pcd = p["pcd_mm"] / 2.0
    for k in range(p["bolt_count"]):
        ang = math.radians(360.0 * k / p["bolt_count"])
        sw.draw_circle_fully_defined(
            doc, sk4, (r_pcd * math.cos(ang), r_pcd * math.sin(ang), Tf),
            p["bolt_diameter_mm"], origin_mm=(0.0, 0.0, Tf),
        )
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def build_E03(doc: Any, p: dict[str, Any]) -> None:
    L, W, Tb = p["base_length_mm"], p["width_mm"], p["base_thickness_mm"]
    Rt, Zc, Db = p["tower_radius_mm"], p["bore_center_z_mm"], p["bore_diameter_mm"]
    # Draw complete XZ profile on Top plane (Y=0) and extrude along +Y by W!
    # Wait: Top plane normal is +Y; extrude boss with flip_dir=False goes +Y (let's verify bbox Y in [0, W]!).
    sm = sw.com_val(doc, "SketchManager")
    sk = sw.open_sketch_on_plane(doc, "Top")
    cx = L / 2.0
    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        pts = [
            (0.0, 0.0, 0.0),
            (L, 0.0, 0.0),
            (L, 0.0, Tb),
            (cx + Rt, 0.0, Tb),
            (cx + Rt, 0.0, Zc),
        ]
        for i in range(len(pts) - 1):
            a = sw.model_to_sketch_pt(sk, pts[i])
            b = sw.model_to_sketch_pt(sk, pts[i + 1])
            sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
        # Semicircle top from (cx+Rt, 0, Zc) through (cx, 0, Zc+Rt) to (cx-Rt, 0, Zc)
        p_s = sw.model_to_sketch_pt(sk, (cx + Rt, 0.0, Zc))
        p_m = sw.model_to_sketch_pt(sk, (cx, 0.0, Zc + Rt))
        p_e = sw.model_to_sketch_pt(sk, (cx - Rt, 0.0, Zc))
        sm.Create3PointArc(p_s[0], p_s[1], 0.0, p_e[0], p_e[1], 0.0, p_m[0], p_m[1], 0.0)

        pts2 = [
            (cx - Rt, 0.0, Zc),
            (cx - Rt, 0.0, Tb),
            (0.0, 0.0, Tb),
            (0.0, 0.0, 0.0),
        ]
        for i in range(len(pts2) - 1):
            a = sw.model_to_sketch_pt(sk, pts2[i])
            b = sw.model_to_sketch_pt(sk, pts2[i + 1])
            sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
    finally:
        sm.AddToDB = old_db
    sk.MergePoints(1e-6)
    sk_feat = sw.close_sketch(doc)
    feat = sw.extrude_boss(doc, sk_feat, W, flip_dir=False)
    bb = sw.measure_sw_doc(doc)["bbox_mm"]
    if bb["max_mm"][1] < 1.0:
        # Went in -Y, delete and extrude in +Y
        doc.ClearSelection2(True)
        feat.Select2(False, 0)
        doc.Extension.DeleteSelection2(0)
        doc.ForceRebuild3(False)
        sw.extrude_boss(doc, sk_feat, W, flip_dir=True)

    # Horizontal bearing bore along Y (cut from face Y=W)
    front_y = sw.find_planar_face(doc, (0.0, 1.0, 0.0), contains_mm=(cx, W, Zc))
    sk_b = sw.open_sketch_on_face(doc, front_y)
    sw.draw_circle_fully_defined(doc, sk_b, (cx, W, Zc), Db, origin_mm=(0.0, W, 0.0))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)

    # 2 vertical base mounting holes along Z (cut from Z=Tb)
    base_top_l = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["mount_x1_mm"], W / 2.0, Tb))
    sk_m = sw.open_sketch_on_face(doc, base_top_l)
    sw.draw_circle_fully_defined(doc, sk_m, (p["mount_x1_mm"], W / 2.0, Tb), p["mount_hole_diameter_mm"], origin_mm=(0.0, 0.0, Tb))
    sw.draw_circle_fully_defined(doc, sk_m, (p["mount_x2_mm"], W / 2.0, Tb), p["mount_hole_diameter_mm"], origin_mm=(0.0, 0.0, Tb))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def build_E04(doc: Any, p: dict[str, Any]) -> None:
    L, W, H, T, R = p["length_mm"], p["width_mm"], p["height_mm"], p["thickness_mm"], p["fillet_radius_mm"]
    _build_l_profile_y_extrude(doc, L, W, T, T, H, fillet_r_mm=R)
    # 2 base holes (axis Z)
    base_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(L - 10.0, W / 2.0, T))
    sk_bh = sw.open_sketch_on_face(doc, base_f)
    for x, y in p["base_holes_xy"]:
        sw.draw_circle_fully_defined(doc, sk_bh, (x, y, T), p["hole_diameter_mm"], origin_mm=(0.0, 0.0, T))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)
    # 2 wall holes (axis X) cut from X=0 outward (+X) through vertical wall
    wall_f = sw.find_planar_face(doc, (-1.0, 0.0, 0.0), contains_mm=(0.0, W / 2.0, H - 10.0))
    sk_wh = sw.open_sketch_on_face(doc, wall_f)
    for y, z in p["wall_holes_yz"]:
        sw.draw_circle_fully_defined(doc, sk_wh, (0.0, y, z), p["hole_diameter_mm"], origin_mm=(0.0, 0.0, 0.0))
    sw.extrude_cut(doc, sw.close_sketch(doc), depth_mm=T + 2.0, through_all=False)


def build_E05(doc: Any, p: dict[str, Any]) -> None:
    L, W, Tb, Tw, H = p["length_mm"], p["width_mm"], p["base_thickness_mm"], p["wall_thickness_mm"], p["height_mm"]
    rl, rh, Tr = p["rib_length_mm"], p["rib_height_mm"], p["rib_thickness_mm"]
    _build_l_profile_y_extrude(doc, L, W, Tb, Tw, H, fillet_r_mm=None)

    # Triangular gusset rib: sketch on Y=0 (Top plane), offset-extrude from Y = (W-Tr)/2 by Tr!
    # Simpler & 100% exact: sketch triangle on Top plane (Y=0), extrude with StartCondition=Offset ((W-Tr)/2), depth=Tr!
    sm = sw.com_val(doc, "SketchManager")
    fm = sw.com_val(doc, "FeatureManager")
    sk_r = sw.open_sketch_on_plane(doc, "Top")
    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        tri_pts = [
            sw.model_to_sketch_pt(sk_r, (Tw, 0.0, Tb)),
            sw.model_to_sketch_pt(sk_r, (Tw + rl, 0.0, Tb)),
            sw.model_to_sketch_pt(sk_r, (Tw, 0.0, Tb + rh)),
        ]
        for i in range(3):
            a, b = tri_pts[i], tri_pts[(i + 1) % 3]
            sm.CreateLine(a[0], a[1], 0.0, b[0], b[1], 0.0)
    finally:
        sm.AddToDB = old_db
    sk_r.MergePoints(1e-6)
    sk_r_feat = sw.close_sketch(doc)

    y_start = (W - Tr) / 2.0
    doc.ClearSelection2(True)
    sk_r_feat.Select2(False, 0)
    # Try +Y offset first, check centroid Y / volume
    v_before = sw.measure_sw_doc(doc)["volume_mm3"]
    feat = fm.FeatureExtrusion3(
        True, False, False, 0, 0, sw.mm(Tr), 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        True, True, True,
        3, sw.mm(y_start), False,
    )
    doc.ForceRebuild3(False)
    bb = sw.measure_sw_doc(doc)["bbox_mm"]
    v_after = sw.measure_sw_doc(doc)["volume_mm3"]
    if feat is None or bb["min_mm"][1] < -0.5 or (v_after - v_before) < 10.0:
        if feat is not None:
            doc.ClearSelection2(True)
            feat.Select2(False, 0)
            doc.Extension.DeleteSelection2(0)
            doc.ForceRebuild3(False)
        doc.ClearSelection2(True)
        sk_r_feat.Select2(False, 0)
        feat = fm.FeatureExtrusion3(
            True, False, True, 0, 0, sw.mm(Tr), 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False,
            True, True, True,
            3, sw.mm(y_start), True,
        )
        doc.ForceRebuild3(False)
        if feat is None:
            raise RuntimeError("Rib FeatureExtrusion3 failed")

    # 2 base holes
    base_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(L - 8.0, 8.0, Tb))
    sk_h = sw.open_sketch_on_face(doc, base_f)
    for x, y in p["base_holes_xy"]:
        sw.draw_circle_fully_defined(doc, sk_h, (x, y, Tb), p["hole_diameter_mm"], origin_mm=(0.0, 0.0, Tb))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def build_F02(doc: Any, p: dict[str, Any], decoy: bool = False) -> None:
    L, W, H = p["length_mm"], p["width_mm"], p["height_mm"]
    pl, pw, pd = p["pocket_length_mm"], p["pocket_width_mm"], p["pocket_depth_mm"]
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk1, (0.0, 0.0, 0.0), (L, W, 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), H)
    # Recessed top pocket
    px1, px2 = (L - pl) / 2.0, (L + pl) / 2.0
    py1, py2 = (W - pw) / 2.0, (W + pw) / 2.0
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(L / 2.0, W / 2.0, H))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_rect_fully_defined(doc, sk2, (px1, py1, H), (px2, py2, H), origin_mm=(0.0, 0.0, H))
    sw.extrude_cut(doc, sw.close_sketch(doc), depth_mm=pd, through_all=False)
    # Internal structure inside pocket (Z = H - pd)
    floor_z = H - pd
    floor_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(L / 2.0, W / 2.0, floor_z))
    sk3 = sw.open_sketch_on_face(doc, floor_f)
    if not decoy:
        sw.draw_circle_fully_defined(doc, sk3, (L / 2.0, W / 2.0, floor_z), p["boss_diameter_mm"], origin_mm=(0.0, 0.0, floor_z))
    else:
        # Decoy: rectangular divider wall inside same outer bbox!
        sw.draw_rect_fully_defined(doc, sk3, (L / 2.0 - 4.0, py1, floor_z), (L / 2.0 + 4.0, py2, floor_z), origin_mm=(0.0, 0.0, floor_z))
    sw.extrude_boss(doc, sw.close_sketch(doc), p["boss_height_mm"], merge=True)


def build_F05(doc: Any, p: dict[str, Any]) -> None:
    L, W, T = p["length_mm"], p["width_mm"], p["thickness_mm"]
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk1, (0.0, 0.0, 0.0), (L, W, 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), T)
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(L / 2.0, W / 2.0, T))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_rect_fully_defined(
        doc, sk2, (p["boss_x1_mm"], p["boss_y1_mm"], T), (p["boss_x2_mm"], p["boss_y2_mm"], T), origin_mm=(0.0, 0.0, T)
    )
    sw.extrude_boss(doc, sw.close_sketch(doc), p["boss_height_mm"], merge=True)
    top_f2 = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["hole_x_mm"], p["hole_y_mm"], T))
    sk3 = sw.open_sketch_on_face(doc, top_f2)
    sw.draw_circle_fully_defined(doc, sk3, (p["hole_x_mm"], p["hole_y_mm"], T), p["hole_diameter_mm"], origin_mm=(0.0, 0.0, T))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


# ---------------------------------------------------------------------------
# Master Standard Catalog (30 Parts: Groups A - F)
# ---------------------------------------------------------------------------

STANDARD_CATALOG: list[dict[str, Any]] = [
    # Group A: Primitives (5)
    {
        "part_id": "A01_rect_block",
        "name": "Rectangular Block",
        "category": "primitives",
        "test_purpose": "Baseline orthogonal solid verifying volume, surface area, centroid, exact BBox, and STEP unit fidelity.",
        "params": {"length_mm": 80.0, "width_mm": 50.0, "height_mm": 20.0},
        "builder": build_A01,
    },
    {
        "part_id": "A02_cylinder",
        "name": "Solid Right Cylinder",
        "category": "primitives",
        "test_purpose": "Verifies convex cylindrical boss classification is NEVER confused with a cylindrical hole.",
        "params": {"diameter_mm": 40.0, "height_mm": 60.0},
        "builder": build_A02,
    },
    {
        "part_id": "A03_cone_frustum",
        "name": "Truncated Cone Frustum",
        "category": "primitives",
        "test_purpose": "Verifies revolved conical B-Rep surface detection, frustum volume/area, and non-midpoint Z centroid.",
        "params": {"bottom_radius_mm": 25.0, "top_radius_mm": 12.0, "height_mm": 45.0},
        "builder": build_A03,
    },
    {
        "part_id": "A04_sphere",
        "name": "Solid Sphere",
        "category": "primitives",
        "test_purpose": "Verifies curved spherical surface detection and mathematically optimal exact BBox on non-polyhedral geometry.",
        "params": {"diameter_mm": 50.0},
        "builder": build_A04,
    },
    {
        "part_id": "A05_hollow_tube",
        "name": "Concentric Hollow Tube",
        "category": "primitives",
        "test_purpose": "Verifies simultaneous separation of an outer convex cylindrical boss and an inner concave through-bore.",
        "params": {"outer_diameter_mm": 50.0, "inner_diameter_mm": 30.0, "length_mm": 80.0},
        "builder": build_A05,
    },
    # Group B: Holes & Cuts (5)
    {
        "part_id": "B01_single_through_hole",
        "name": "Single Through-Hole Plate",
        "category": "holes",
        "test_purpose": "Baseline single through-hole extraction (center, diameter, depth, axis, through classification).",
        "params": {"length_mm": 80.0, "width_mm": 60.0, "thickness_mm": 12.0, "hole_diameter_mm": 16.0, "hole_x_mm": 40.0, "hole_y_mm": 30.0},
        "builder": build_B01,
    },
    {
        "part_id": "B02_blind_hole",
        "name": "Flat-Bottom Blind-Hole Block",
        "category": "holes",
        "test_purpose": "Verifies solid-end probing distinguishes a blind hole (depth=15 mm) from a through hole (thickness=25 mm).",
        "params": {"length_mm": 70.0, "width_mm": 50.0, "thickness_mm": 25.0, "hole_diameter_mm": 14.0, "hole_depth_mm": 15.0, "hole_x_mm": 35.0, "hole_y_mm": 25.0},
        "builder": build_B02,
    },
    {
        "part_id": "B03_stepped_hole",
        "name": "Coaxial Stepped Counterbore Block",
        "category": "holes",
        "test_purpose": "Verifies coaxial stepped bore segmentation (D22 x 12 mm + D12 x 18 mm) without merging different diameters.",
        "params": {"length_mm": 80.0, "width_mm": 60.0, "thickness_mm": 30.0, "upper_diameter_mm": 22.0, "upper_depth_mm": 12.0, "lower_diameter_mm": 12.0, "hole_x_mm": 40.0, "hole_y_mm": 30.0},
        "builder": build_B03,
    },
    {
        "part_id": "B04_countersunk_hole",
        "name": "90-Degree Countersunk Plate",
        "category": "holes",
        "test_purpose": "Verifies concave conical countersink + through cylindrical bore combined extraction.",
        "params": {"length_mm": 80.0, "width_mm": 60.0, "thickness_mm": 16.0, "through_diameter_mm": 10.0, "countersink_diameter_mm": 20.0, "countersink_angle_deg": 90.0, "hole_x_mm": 40.0, "hole_y_mm": 30.0},
        "builder": build_B04,
    },
    {
        "part_id": "B05_asymmetric_multi_hole_plate",
        "name": "Asymmetric Multi-Diameter Hole Plate",
        "category": "holes",
        "test_purpose": "Zero rotational/mirror symmetry plate with 5 mixed-diameter holes testing strict coordinate sensitivity.",
        "params": {
            "length_mm": 120.0, "width_mm": 80.0, "thickness_mm": 10.0,
            "holes": [
                {"x": 18.0, "y": 16.0, "d": 8.0},
                {"x": 48.0, "y": 62.0, "d": 10.0},
                {"x": 96.0, "y": 22.0, "d": 12.0},
                {"x": 102.0, "y": 64.0, "d": 8.0},
                {"x": 62.0, "y": 34.0, "d": 14.0},
            ],
        },
        "builder": build_plate_holes,
    },
    # Group C: Fillets & Chamfers (5)
    {
        "part_id": "C01_single_edge_fillet",
        "name": "Single-Edge Filleted Block",
        "category": "fillets",
        "test_purpose": "Verifies 90-deg convex fillet arc (R=8 mm) is classified as fillet_arc and NOT miscounted as a hole.",
        "params": {"length_mm": 70.0, "width_mm": 50.0, "height_mm": 20.0, "fillet_radius_mm": 8.0},
        "builder": build_C01,
    },
    {
        "part_id": "C02_multi_edge_fillet",
        "name": "Four-Corner Filleted Mounting Plate",
        "category": "fillets",
        "test_purpose": "100x60x10 mm plate with 4x R3 vertical outer fillets + 4x D8 through holes (10 mm from edges).",
        "params": {
            "length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "fillet_radius_mm": 3.0,
            "holes": [
                {"x": 10.0, "y": 10.0, "d": 8.0},
                {"x": 90.0, "y": 10.0, "d": 8.0},
                {"x": 90.0, "y": 50.0, "d": 8.0},
                {"x": 10.0, "y": 50.0, "d": 8.0},
            ],
        },
        "builder": build_plate_holes,
    },
    {
        "part_id": "C03_internal_fillet",
        "name": "Stepped Block with Internal Concave Fillet",
        "category": "fillets",
        "test_purpose": "Verifies concave 90-deg internal fillet (R=6 mm) is separated from 360-deg holes.",
        "params": {"length_mm": 80.0, "width_mm": 50.0, "base_height_mm": 20.0, "upright_length_mm": 30.0, "total_height_mm": 45.0, "fillet_radius_mm": 6.0},
        "builder": build_C03,
    },
    {
        "part_id": "C04_equal_chamfer",
        "name": "Equal 45-Degree Chamfered Block",
        "category": "fillets",
        "test_purpose": "Verifies equal 5x5 mm chamfer volume, centroid shift, and oblique planar face detection.",
        "params": {"length_mm": 70.0, "width_mm": 50.0, "height_mm": 20.0, "chamfer_y_mm": 5.0, "chamfer_z_mm": 5.0},
        "builder": build_C04,
    },
    {
        "part_id": "C05_asymmetric_chamfer",
        "name": "Asymmetric 8x4 mm Chamfered Block",
        "category": "fillets",
        "test_purpose": "Verifies directional asymmetric chamfer (8 mm top x 4 mm front) to catch flipped chamfer directions.",
        "params": {"length_mm": 70.0, "width_mm": 50.0, "height_mm": 20.0, "chamfer_y_mm": 8.0, "chamfer_z_mm": 4.0},
        "builder": build_C05,
    },
    # Group D: Patterns & Mirrors (5)
    {
        "part_id": "D01_linear_pattern_1d",
        "name": "1D Linear 5-Hole Rail",
        "category": "patterns",
        "test_purpose": "Verifies 1D linear hole array count (5) and exact pitch (25 mm).",
        "params": {
            "length_mm": 140.0, "width_mm": 40.0, "thickness_mm": 10.0,
            "holes": [{"x": 20.0 + 25.0 * i, "y": 20.0, "d": 8.0} for i in range(5)],
        },
        "builder": build_plate_holes,
    },
    {
        "part_id": "D02_linear_pattern_2d",
        "name": "2D Linear 3x2 Hole Plate",
        "category": "patterns",
        "test_purpose": "Verifies 2D orthogonal grid hole pattern (3x2, pitch 35x30 mm, D=8 mm).",
        "params": {
            "length_mm": 110.0, "width_mm": 60.0, "thickness_mm": 10.0,
            "holes": [{"x": 20.0 + 35.0 * i, "y": 15.0 + 30.0 * j, "d": 8.0} for i in range(3) for j in range(2)],
        },
        "builder": build_plate_holes,
    },
    {
        "part_id": "D03_circular_pattern",
        "name": "Circular 6-Bolt Pattern Disc",
        "category": "patterns",
        "test_purpose": "Verifies polar circular hole pattern (PCD=64 mm, 6x D8, 0 deg phase) + central D24 bore.",
        "params": {"outer_diameter_mm": 90.0, "center_bore_mm": 24.0, "thickness_mm": 12.0, "pcd_mm": 64.0, "bolt_count": 6, "bolt_diameter_mm": 8.0, "start_angle_deg": 0.0},
        "builder": build_D03,
    },
    {
        "part_id": "D04_asymmetric_mirror",
        "name": "YZ-Mirrored Asymmetric Boss & Hole Plate",
        "category": "patterns",
        "test_purpose": "Verifies true planar reflection across X=0 (catching wrong mirror plane or pure translation).",
        "params": {
            "length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 12.0,
            "boss_x1_mm": 15.0, "boss_x2_mm": 35.0, "boss_y1_mm": 10.0, "boss_y2_mm": 26.0, "boss_height_mm": 10.0,
            "holes": [
                {"x": 25.0, "y": 18.0, "d": 8.0, "depth": 22.0},
                {"x": -25.0, "y": 18.0, "d": 8.0, "depth": 22.0},
                {"x": 38.0, "y": 45.0, "d": 10.0, "depth": 12.0},
                {"x": -38.0, "y": 45.0, "d": 10.0, "depth": 12.0},
            ],
        },
        "builder": build_D04,
    },
    {
        "part_id": "D05_pattern_skip_instance",
        "name": "4x2 Hole Grid with 2 Skipped Instances",
        "category": "patterns",
        "test_purpose": "Verifies selective instance skipping in a 4x2 grid (6 active holes; skips (50,42) and (80,18)).",
        "params": {
            "length_mm": 130.0, "width_mm": 60.0, "thickness_mm": 10.0,
            "holes": [
                {"x": x, "y": y, "d": 8.0}
                for x in (20.0, 50.0, 80.0, 110.0)
                for y in (18.0, 42.0)
                if (x, y) not in ((50.0, 42.0), (80.0, 18.0))
            ],
        },
        "builder": build_plate_holes,
    },
    # Group E: Engineering Mechanical Parts (5)
    {
        "part_id": "E01_keyed_stepped_shaft",
        "name": "Stepped Drive Shaft with Keyway",
        "category": "mechanical",
        "test_purpose": "Multi-diameter stepped shaft with milled rectangular keyway testing curved-intersection analytical accuracy.",
        "params": {
            "d1_mm": 24.0, "l1_mm": 30.0, "d2_mm": 36.0, "l2_mm": 40.0, "d3_mm": 20.0, "l3_mm": 25.0,
            "key_width_mm": 6.0, "key_depth_mm": 3.5, "key_z1_mm": 5.0, "key_z2_mm": 25.0,
        },
        "builder": build_E01,
    },
    {
        "part_id": "E02_flange",
        "name": "Hubbed Pipe Flange",
        "category": "mechanical",
        "test_purpose": "Classic flanged hub with concentric through bore and 6-bolt pattern (also reference for unmerged-body error).",
        "params": {"flange_od_mm": 100.0, "flange_thickness_mm": 14.0, "hub_od_mm": 52.0, "total_height_mm": 32.0, "bore_id_mm": 30.0, "pcd_mm": 76.0, "bolt_count": 6, "bolt_diameter_mm": 10.0},
        "builder": build_E02,
    },
    {
        "part_id": "E03_bearing_housing",
        "name": "Pillow-Block Bearing Housing",
        "category": "mechanical",
        "test_purpose": "Verifies multi-axis orthogonal hole detection (Y-axis D32 bearing bore + Z-axis D10 base mounting holes).",
        "params": {
            "base_length_mm": 110.0, "width_mm": 44.0, "base_thickness_mm": 14.0,
            "tower_radius_mm": 26.0, "bore_center_z_mm": 40.0, "bore_diameter_mm": 30.0,
            "mount_hole_diameter_mm": 10.0, "mount_x1_mm": 14.0, "mount_x2_mm": 96.0,
        },
        "builder": build_E03,
    },
    {
        "part_id": "E04_l_bracket",
        "name": "Filleted L-Shaped Mounting Bracket",
        "category": "mechanical",
        "test_purpose": "Verifies Z+X orthogonal hole pairs combined with internal R5 corner fillet.",
        "params": {
            "length_mm": 80.0, "width_mm": 50.0, "height_mm": 60.0, "thickness_mm": 10.0, "fillet_radius_mm": 5.0,
            "hole_diameter_mm": 8.0,
            "base_holes_xy": [[55.0, 15.0], [55.0, 35.0]],
            "wall_holes_yz": [[15.0, 42.0], [35.0, 42.0]],
        },
        "builder": build_E04,
    },
    {
        "part_id": "E05_ribbed_bracket",
        "name": "Gusset-Ribbed Support Bracket",
        "category": "mechanical",
        "test_purpose": "Verifies triangular reinforcing gusset rib, oblique planar top face, and base mounting holes.",
        "params": {
            "length_mm": 90.0, "width_mm": 60.0, "base_thickness_mm": 10.0, "wall_thickness_mm": 12.0, "height_mm": 55.0,
            "rib_length_mm": 58.0, "rib_height_mm": 38.0, "rib_thickness_mm": 8.0,
            "hole_diameter_mm": 9.0, "base_holes_xy": [[65.0, 14.0], [65.0, 46.0]],
        },
        "builder": build_E05,
    },
    # Group F: Geometry Discrimination References (5)
    {
        "part_id": "F01_same_vol_hole_pos",
        "name": "Equal-Volume Hole-Position Pair (Ref)",
        "category": "discrimination",
        "test_purpose": "Reference plate whose paired decoy has IDENTICAL volume, area, bbox, and hole count/diameter but shifted hole centers.",
        "params": {"length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "holes": [{"x": 25.0, "y": 30.0, "d": 12.0}, {"x": 75.0, "y": 30.0, "d": 12.0}]},
        "builder": build_plate_holes,
    },
    {
        "part_id": "F02_same_bbox_internal_struct",
        "name": "Same-BBox Internal Pocket Pair (Ref)",
        "category": "discrimination",
        "test_purpose": "Reference pocketed housing whose paired decoy shares an identical 80x60x24 outer BBox with a different internal feature.",
        "params": {"length_mm": 80.0, "width_mm": 60.0, "height_mm": 24.0, "pocket_length_mm": 50.0, "pocket_width_mm": 30.0, "pocket_depth_mm": 12.0, "boss_diameter_mm": 16.0, "boss_height_mm": 10.0},
        "builder": build_F02,
    },
    {
        "part_id": "F03_same_hole_count_diff_dia",
        "name": "Same-Count Different-Diameter Pair (Ref)",
        "category": "discrimination",
        "test_purpose": "Reference 3-hole plate (3x D10) paired against a 3-hole decoy with one enlarged D12 bore.",
        "params": {"length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "holes": [{"x": 25.0, "y": 30.0, "d": 10.0}, {"x": 50.0, "y": 30.0, "d": 10.0}, {"x": 75.0, "y": 30.0, "d": 10.0}]},
        "builder": build_plate_holes,
    },
    {
        "part_id": "F04_same_outer_diff_blind_depth",
        "name": "Same-Exterior Different-Blind-Depth Pair (Ref)",
        "category": "discrimination",
        "test_purpose": "Reference blind-hole block (depth=12 mm) paired against identical exterior with depth=18 mm.",
        "params": {"length_mm": 70.0, "width_mm": 50.0, "thickness_mm": 24.0, "hole_diameter_mm": 14.0, "hole_depth_mm": 12.0, "hole_x_mm": 35.0, "hole_y_mm": 25.0},
        "builder": build_B02,
    },
    {
        "part_id": "F05_same_vol_area_diff_feature_pos",
        "name": "Same-Volume & Same-Area Swapped Features (Ref)",
        "category": "discrimination",
        "test_purpose": "Reference boss+hole plate paired against a decoy with IDENTICAL volume, area, and outer bbox but Y-flipped feature locations.",
        "params": {"length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "boss_x1_mm": 15.0, "boss_x2_mm": 35.0, "boss_y1_mm": 12.0, "boss_y2_mm": 27.0, "boss_height_mm": 8.0, "hole_x_mm": 75.0, "hole_y_mm": 42.0, "hole_diameter_mm": 10.0},
        "builder": build_F05,
    },
]

STANDARD_BY_ID = {item["part_id"]: item for item in STANDARD_CATALOG}


# ---------------------------------------------------------------------------
# Builders for Group F Decoys (5) + Adversarial Errors (22) + Equivalents (5)
# ---------------------------------------------------------------------------

def _build_adv_stepped_inverted(doc: Any, p: dict[str, Any]) -> None:
    """B03 stepped hole with counterbore cut from bottom Z=0 instead of top Z=30."""
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (p["length_mm"], p["width_mm"], 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), p["thickness_mm"])
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]))
    sk_lo = sw.open_sketch_on_face(doc, top_f)
    sw.draw_circle_fully_defined(doc, sk_lo, (p["hole_x_mm"], p["hole_y_mm"], p["thickness_mm"]), p["lower_diameter_mm"], origin_mm=(0.0, 0.0, p["thickness_mm"]))
    sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)
    # Inverted: cut counterbore from bottom face Z=0!
    bot_f = sw.find_planar_face(doc, (0.0, 0.0, -1.0), contains_mm=(5.0, 5.0, 0.0))
    sk_up = sw.open_sketch_on_face(doc, bot_f)
    sw.draw_circle_fully_defined(doc, sk_up, (p["hole_x_mm"], p["hole_y_mm"], 0.0), p["upper_diameter_mm"])
    sw.extrude_cut(doc, sw.close_sketch(doc), depth_mm=p["upper_depth_mm"], through_all=False)


def _build_adv_wrong_unit_inch(doc: Any, _: dict[str, Any]) -> None:
    """Create 80x50x20 interpreted as inches (25.4x larger) with IPS unit system."""
    doc.Extension.SetUserPreferenceInteger(167, 0, 3)  # swUnitSystem_IPS = 3
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (80.0 * 25.4, 50.0 * 25.4, 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), 20.0 * 25.4)


def _build_adv_coord_rot90z(doc: Any, _: dict[str, Any]) -> None:
    """B05 asymmetric multi-hole plate rotated +90 deg CCW about Z: (x,y) -> (-y, x)."""
    b05 = STANDARD_BY_ID["B05_asymmetric_multi_hole_plate"]["params"]
    L, W, T = b05["length_mm"], b05["width_mm"], b05["thickness_mm"]
    rot_holes = [{"x": -h["y"], "y": h["x"], "d": h["d"]} for h in b05["holes"]]
    _build_plate_with_through_holes(doc, W, L, T, rot_holes, origin_xy=(-W, 0.0))


def _build_adv_equal_vol_cyl(doc: Any, _: dict[str, Any]) -> None:
    """Solid cylinder with EXACT same volume (80,000 mm^3) and height (20 mm) as A01_rect_block."""
    vol = 80.0 * 50.0 * 20.0
    h = 20.0
    d = 2.0 * math.sqrt(vol / (math.pi * h))
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_circle_fully_defined(doc, sk, (40.0, 25.0, 0.0), d)
    sw.extrude_boss(doc, sw.close_sketch(doc), h)


def _build_eq01_two_extrudes(doc: Any, _: dict[str, Any]) -> None:
    """Equivalent to A01_rect_block: two stacked 80x50x10 mm extrusions merged into 1 solid."""
    sk1 = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk1, (0.0, 0.0, 0.0), (80.0, 50.0, 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), 10.0)
    top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(40.0, 25.0, 10.0))
    sk2 = sw.open_sketch_on_face(doc, top_f)
    sw.draw_rect_fully_defined(doc, sk2, (0.0, 0.0, 10.0), (80.0, 50.0, 10.0), origin_mm=(0.0, 0.0, 10.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), 10.0, merge=True)


def _build_eq02_cylinder_revolve(doc: Any, _: dict[str, Any]) -> None:
    """Equivalent to A02_cylinder: revolved 20x60 rectangle instead of extruded circle."""
    _sketch_poly_and_revolve_z(doc, [(0.0, 0.0), (20.0, 0.0), (20.0, 60.0), (0.0, 60.0)], axis_z_len_mm=70.0)


def _build_eq03_individual_cuts(doc: Any, _: dict[str, Any]) -> None:
    """Equivalent to D02_linear_pattern_2d: 6 separate single-hole Cut features instead of 1 batch sketch."""
    d02 = STANDARD_BY_ID["D02_linear_pattern_2d"]["params"]
    sk = sw.open_sketch_on_plane(doc, "Front")
    sw.draw_rect_fully_defined(doc, sk, (0.0, 0.0, 0.0), (d02["length_mm"], d02["width_mm"], 0.0))
    sw.extrude_boss(doc, sw.close_sketch(doc), d02["thickness_mm"])
    T = d02["thickness_mm"]
    for h in d02["holes"]:
        top_f = sw.find_planar_face(doc, (0.0, 0.0, 1.0), contains_mm=(h["x"], h["y"], T))
        sk_h = sw.open_sketch_on_face(doc, top_f)
        sw.draw_circle_fully_defined(doc, sk_h, (h["x"], h["y"], T), h["d"], origin_mm=(0.0, 0.0, T))
        sw.extrude_cut(doc, sw.close_sketch(doc), through_all=True)


def _build_eq04_sketch_fillet(doc: Any, _: dict[str, Any]) -> None:
    """Equivalent to C02_multi_edge_fillet: 4 corner fillets created in 2D sketch instead of 3D FeatureFillet3."""
    c02 = STANDARD_BY_ID["C02_multi_edge_fillet"]["params"]
    _build_plate_with_through_holes(
        doc, c02["length_mm"], c02["width_mm"], c02["thickness_mm"], c02["holes"],
        fillet_r_mm=c02["fillet_radius_mm"], fillet_in_sketch=True,
    )


ADVERSARIAL_CATALOG: list[dict[str, Any]] = [
    # --- Group F Discrimination Decoys (5 Positive Error Cases) ---
    {
        "case_id": "F01_wrong_hole_pos",
        "name": "Equal-Volume Shifted Hole Positions",
        "suite_group": "discrimination",
        "subdir": "discrimination",
        "error_category": "equal_volume_hole_shift",
        "expected_is_error": True,
        "reference_part_id": "F01_same_vol_hole_pos",
        "description": "Identical volume, area, bbox, hole count & diameter; both holes shifted +10 mm in X.",
        "builder": lambda doc, _: build_plate_holes(
            doc, {"length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "holes": [{"x": 35.0, "y": 30.0, "d": 12.0}, {"x": 85.0, "y": 30.0, "d": 12.0}]}
        ),
    },
    {
        "case_id": "F02_wrong_internal_struct",
        "name": "Same-BBox Altered Internal Pocket Feature",
        "suite_group": "discrimination",
        "subdir": "discrimination",
        "error_category": "same_bbox_internal_diff",
        "expected_is_error": True,
        "reference_part_id": "F02_same_bbox_internal_struct",
        "description": "Identical 80x60x24 mm outer BBox; internal circular boss replaced by a rectangular divider rib.",
        "builder": lambda doc, _: build_F02(doc, STANDARD_BY_ID["F02_same_bbox_internal_struct"]["params"], decoy=True),
    },
    {
        "case_id": "F03_wrong_hole_dia",
        "name": "Same-Count Enlarged Center Hole Diameter",
        "suite_group": "discrimination",
        "subdir": "discrimination",
        "error_category": "hole_diameter_error",
        "expected_is_error": True,
        "reference_part_id": "F03_same_hole_count_diff_dia",
        "description": "Same 3 hole centers; middle hole diameter changed from 10 mm to 12 mm.",
        "builder": lambda doc, _: build_plate_holes(
            doc, {"length_mm": 100.0, "width_mm": 60.0, "thickness_mm": 10.0, "holes": [{"x": 25.0, "y": 30.0, "d": 10.0}, {"x": 50.0, "y": 30.0, "d": 12.0}, {"x": 75.0, "y": 30.0, "d": 10.0}]}
        ),
    },
    {
        "case_id": "F04_wrong_blind_depth",
        "name": "Same-Exterior Deeper Blind Hole",
        "suite_group": "discrimination",
        "subdir": "discrimination",
        "error_category": "blind_hole_depth_error",
        "expected_is_error": True,
        "reference_part_id": "F04_same_outer_diff_blind_depth",
        "description": "Identical exterior & opening; blind hole depth increased from 12 mm to 18 mm.",
        "builder": lambda doc, _: build_B02(
            doc, {**STANDARD_BY_ID["F04_same_outer_diff_blind_depth"]["params"], "hole_depth_mm": 18.0}
        ),
    },
    {
        "case_id": "F05_wrong_feature_pos",
        "name": "Same-Volume & Same-Area Y-Flipped Features",
        "suite_group": "discrimination",
        "subdir": "discrimination",
        "error_category": "equal_volume_area_feature_shift",
        "expected_is_error": True,
        "reference_part_id": "F05_same_vol_area_diff_feature_pos",
        "description": "Exact same volume, surface area, and outer bbox; boss and hole positions swapped across Y=30.",
        "builder": lambda doc, _: build_F05(
            doc, {**STANDARD_BY_ID["F05_same_vol_area_diff_feature_pos"]["params"], "boss_y1_mm": 33.0, "boss_y2_mm": 48.0, "hole_y_mm": 18.0}
        ),
    },
    # --- 22 Controlled Adversarial Error Models (Positive) ---
    {
        "case_id": "ADV01_hole_shift_0p01mm",
        "name": "Hole Center Shifted +0.01 mm",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "hole_center_shift_micro",
        "expected_is_error": True,
        "reference_part_id": "B01_single_through_hole",
        "description": "Precision shift: hole center moved +0.01 mm in X (40.00 -> 40.01 mm). Tests micro-tolerance detection boundary.",
        "builder": lambda doc, _: build_B01(doc, {**STANDARD_BY_ID["B01_single_through_hole"]["params"], "hole_x_mm": 40.01}),
    },
    {
        "case_id": "ADV02_hole_shift_0p1mm",
        "name": "Hole Center Shifted +0.10 mm",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "hole_center_shift",
        "expected_is_error": True,
        "reference_part_id": "B01_single_through_hole",
        "description": "Hole center moved +0.10 mm in X (40.0 -> 40.1 mm); volume & surface area unchanged.",
        "builder": lambda doc, _: build_B01(doc, {**STANDARD_BY_ID["B01_single_through_hole"]["params"], "hole_x_mm": 40.1}),
    },
    {
        "case_id": "ADV03_hole_shift_1p0mm",
        "name": "Hole Center Shifted +1.00 mm",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "hole_center_shift",
        "expected_is_error": True,
        "reference_part_id": "B01_single_through_hole",
        "description": "Hole center moved +1.00 mm in X (40.0 -> 41.0 mm); volume & surface area unchanged.",
        "builder": lambda doc, _: build_B01(doc, {**STANDARD_BY_ID["B01_single_through_hole"]["params"], "hole_x_mm": 41.0}),
    },
    {
        "case_id": "ADV04_hole_diameter_change",
        "name": "Hole Diameter +0.5 mm Error",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "hole_diameter_error",
        "expected_is_error": True,
        "reference_part_id": "B01_single_through_hole",
        "description": "Hole diameter enlarged from 16.0 mm to 16.5 mm at exact nominal center.",
        "builder": lambda doc, _: build_B01(doc, {**STANDARD_BY_ID["B01_single_through_hole"]["params"], "hole_diameter_mm": 16.5}),
    },
    {
        "case_id": "ADV05_missing_hole",
        "name": "Missing Corner Hole (3 of 4)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "missing_hole",
        "expected_is_error": True,
        "reference_part_id": "C02_multi_edge_fillet",
        "description": "One mounting hole omitted from 4-hole filleted mounting plate.",
        "builder": lambda doc, _: build_plate_holes(
            doc, {**STANDARD_BY_ID["C02_multi_edge_fillet"]["params"], "holes": STANDARD_BY_ID["C02_multi_edge_fillet"]["params"]["holes"][:3]}
        ),
    },
    {
        "case_id": "ADV06_extra_hole",
        "name": "Extra Center Hole (5 of 4)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "extra_hole",
        "expected_is_error": True,
        "reference_part_id": "C02_multi_edge_fillet",
        "description": "Spurious 5th hole (D=8 mm) added at plate center (50, 30).",
        "builder": lambda doc, _: build_plate_holes(
            doc, {**STANDARD_BY_ID["C02_multi_edge_fillet"]["params"], "holes": STANDARD_BY_ID["C02_multi_edge_fillet"]["params"]["holes"] + [{"x": 50.0, "y": 30.0, "d": 8.0}]}
        ),
    },
    {
        "case_id": "ADV07_blind_to_through",
        "name": "Blind Hole Drilled Through",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "blind_to_through",
        "expected_is_error": True,
        "reference_part_id": "B02_blind_hole",
        "description": "Blind hole (depth=15 mm) mistakenly cut all the way through 25 mm block.",
        "builder": lambda doc, _: build_B01(doc, STANDARD_BY_ID["B02_blind_hole"]["params"]),
    },
    {
        "case_id": "ADV08_fillet_radius_wrong",
        "name": "Wrong Fillet Radius (R5 vs R8)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "fillet_radius_error",
        "expected_is_error": True,
        "reference_part_id": "C01_single_edge_fillet",
        "description": "Single-edge fillet radius reduced from R8 mm to R5 mm.",
        "builder": lambda doc, _: build_C01(doc, {**STANDARD_BY_ID["C01_single_edge_fillet"]["params"], "fillet_radius_mm": 5.0}),
    },
    {
        "case_id": "ADV09_chamfer_direction_wrong",
        "name": "Swapped Asymmetric Chamfer Direction (4x8 vs 8x4)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "chamfer_direction_error",
        "expected_is_error": True,
        "reference_part_id": "C05_asymmetric_chamfer",
        "description": "Asymmetric chamfer legs swapped (4 mm top x 8 mm front): IDENTICAL volume & surface area, wrong orientation!",
        "builder": lambda doc, _: build_C05(doc, {**STANDARD_BY_ID["C05_asymmetric_chamfer"]["params"], "chamfer_y_mm": 4.0, "chamfer_z_mm": 8.0}),
    },
    {
        "case_id": "ADV10_pattern_spacing_wrong",
        "name": "Linear Pattern Pitch Error (24 vs 25 mm)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "pattern_spacing_error",
        "expected_is_error": True,
        "reference_part_id": "D01_linear_pattern_1d",
        "description": "1D 5-hole linear pattern pitch changed from 25 mm to 24 mm (identical volume & surface area!).",
        "builder": lambda doc, _: build_plate_holes(
            doc, {"length_mm": 140.0, "width_mm": 40.0, "thickness_mm": 10.0, "holes": [{"x": 20.0 + 24.0 * i, "y": 20.0, "d": 8.0} for i in range(5)]}
        ),
    },
    {
        "case_id": "ADV11_pattern_count_wrong",
        "name": "Linear Pattern Count Error (4 vs 5 holes)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "pattern_count_error",
        "expected_is_error": True,
        "reference_part_id": "D01_linear_pattern_1d",
        "description": "1D linear pattern has only 4 holes instead of 5.",
        "builder": lambda doc, _: build_plate_holes(
            doc, {"length_mm": 140.0, "width_mm": 40.0, "thickness_mm": 10.0, "holes": [{"x": 20.0 + 25.0 * i, "y": 20.0, "d": 8.0} for i in range(4)]}
        ),
    },
    {
        "case_id": "ADV12_mirror_direction_wrong",
        "name": "Wrong Mirror Plane / Inverted Symmetry",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "mirror_direction",
        "expected_is_error": True,
        "reference_part_id": "D04_asymmetric_mirror",
        "description": "Second half rotated 180 deg (Y-flipped) instead of mirrored across X=0; identical volume & surface area.",
        "builder": lambda doc, _: build_D04(doc, STANDARD_BY_ID["D04_asymmetric_mirror"]["params"], translate_instead_of_mirror=True),
    },
    {
        "case_id": "ADV13_unmerged_bodies",
        "name": "Unmerged Multi-Body Flange (2 solids vs 1)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "unmerged_bodies",
        "expected_is_error": True,
        "reference_part_id": "E02_flange",
        "description": "Raised hub extruded with merge=False: identical outer geometry & volume, but 2 separate solid bodies!",
        "builder": lambda doc, _: build_E02(doc, STANDARD_BY_ID["E02_flange"]["params"], merge_hub=False),
    },
    {
        "case_id": "ADV14_wrong_unit_inch",
        "name": "Wrong Length Unit (Inch / 25.4x Scale)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "wrong_unit",
        "expected_is_error": True,
        "reference_part_id": "A01_rect_block",
        "description": "Model built in IPS (inches) with 80x50x20 inch dimensions (25.4x scale mismatch + inch STEP unit).",
        "builder": _build_adv_wrong_unit_inch,
    },
    {
        "case_id": "ADV15_coord_rotation_90z",
        "name": "Coordinate System Rotated +90 deg Z",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "coordinate_rotation",
        "expected_is_error": True,
        "reference_part_id": "B05_asymmetric_multi_hole_plate",
        "description": "Identical part rotated +90 deg around Z; strict check MUST fail, rigid-aligned diagnostic confirms pure rotation.",
        "builder": _build_adv_coord_rot90z,
    },
    {
        "case_id": "ADV16_equal_volume_shape_swap",
        "name": "Equal-Volume Cylinder Replacing Block",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equal_volume_swap",
        "expected_is_error": True,
        "reference_part_id": "A01_rect_block",
        "description": "Solid cylinder with EXACT 80,000.00 mm^3 volume replacing 80x50x20 mm block.",
        "builder": _build_adv_equal_vol_cyl,
    },
    {
        "case_id": "ADV17_circular_pattern_angle_offset",
        "name": "Circular Bolt Pattern Rotated 15 deg",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "pattern_phase_error",
        "expected_is_error": True,
        "reference_part_id": "D03_circular_pattern",
        "description": "Bolt circle rotated 15 deg: identical volume, surface area, centroid, bbox, and hole count/diameters.",
        "builder": lambda doc, _: build_D03(doc, {**STANDARD_BY_ID["D03_circular_pattern"]["params"], "start_angle_deg": 15.0}),
    },
    {
        "case_id": "ADV18_stepped_hole_inverted",
        "name": "Inverted Stepped Counterbore (Bottom vs Top)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "stepped_hole_inverted",
        "expected_is_error": True,
        "reference_part_id": "B03_stepped_hole",
        "description": "Counterbore cut from Z=0 instead of Z=30: identical volume, surface area, and bbox.",
        "builder": lambda doc, _: _build_adv_stepped_inverted(doc, STANDARD_BY_ID["B03_stepped_hole"]["params"]),
    },
    {
        "case_id": "ADV19_countersink_angle_wrong",
        "name": "Wrong Countersink Angle (120 vs 90 deg)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "countersink_angle_error",
        "expected_is_error": True,
        "reference_part_id": "B04_countersunk_hole",
        "description": "Countersink included angle changed from 90 deg to 120 deg at same D20 top opening.",
        "builder": lambda doc, _: build_B04(doc, {**STANDARD_BY_ID["B04_countersunk_hole"]["params"], "countersink_angle_deg": 120.0}),
    },
    {
        "case_id": "ADV20_pattern_wrong_skip",
        "name": "Wrong Skipped Instance in 4x2 Grid",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "pattern_skip_error",
        "expected_is_error": True,
        "reference_part_id": "D05_pattern_skip_instance",
        "description": "Skips (50,18) instead of (50,42): identical volume, surface area, bbox, and hole count (6).",
        "builder": lambda doc, _: build_plate_holes(
            doc,
            {
                "length_mm": 130.0, "width_mm": 60.0, "thickness_mm": 10.0,
                "holes": [
                    {"x": x, "y": y, "d": 8.0}
                    for x in (20.0, 50.0, 80.0, 110.0)
                    for y in (18.0, 42.0)
                    if (x, y) not in ((50.0, 18.0), (80.0, 18.0))
                ],
            },
        ),
    },
    {
        "case_id": "ADV21_keyway_depth_wrong",
        "name": "Keyway Depth Error (5.0 vs 3.5 mm)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "feature_depth_error",
        "expected_is_error": True,
        "reference_part_id": "E01_keyed_stepped_shaft",
        "description": "Milled keyway cut too deep (5.0 mm instead of 3.5 mm) on D24 shaft step.",
        "builder": lambda doc, _: build_E01(doc, {**STANDARD_BY_ID["E01_keyed_stepped_shaft"]["params"], "key_depth_mm": 5.0}),
    },
    {
        "case_id": "ADV22_plate_thickness_error",
        "name": "Plate Thickness Error (10.5 vs 10.0 mm)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "dimensional_thickness_error",
        "expected_is_error": True,
        "reference_part_id": "C02_multi_edge_fillet",
        "description": "Mounting plate thickness increased from 10.0 mm to 10.5 mm.",
        "builder": lambda doc, _: build_plate_holes(doc, {**STANDARD_BY_ID["C02_multi_edge_fillet"]["params"], "thickness_mm": 10.5}),
    },
    # --- 5 Geometrically Equivalent Models (Negative / True-Negative Controls) ---
    {
        "case_id": "EQ01_block_two_extrudes_merged",
        "name": "Equivalent Block (2 Stacked Merged Extrudes)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equivalent_topology_split",
        "expected_is_error": False,
        "reference_part_id": "A01_rect_block",
        "description": "Identical 80x50x20 mm solid built from two stacked 10 mm extrudes (different feature history/topology).",
        "builder": _build_eq01_two_extrudes,
    },
    {
        "case_id": "EQ02_cylinder_revolve_vs_extrude",
        "name": "Equivalent Cylinder (Revolve vs Extrude)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equivalent_construction_method",
        "expected_is_error": False,
        "reference_part_id": "A02_cylinder",
        "description": "Identical D40x60 mm cylinder constructed via 360 deg Revolve instead of circle Extrude.",
        "builder": _build_eq02_cylinder_revolve,
    },
    {
        "case_id": "EQ03_holes_individual_vs_batch",
        "name": "Equivalent 3x2 Plate (6 Individual Cuts)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equivalent_feature_tree",
        "expected_is_error": False,
        "reference_part_id": "D02_linear_pattern_2d",
        "description": "Identical 3x2 hole plate cut via 6 separate single-hole features instead of one combined sketch.",
        "builder": _build_eq03_individual_cuts,
    },
    {
        "case_id": "EQ04_fillet_in_sketch_vs_feature",
        "name": "Equivalent Filleted Plate (2D Sketch Fillet)",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equivalent_fillet_history",
        "expected_is_error": False,
        "reference_part_id": "C02_multi_edge_fillet",
        "description": "Identical 100x60x10 mm R3 mounting plate with fillets drawn in 2D sketch instead of 3D FeatureFillet3.",
        "builder": _build_eq04_sketch_fillet,
    },
    {
        "case_id": "EQ05_step_ap242_vs_ap214",
        "name": "Equivalent Plate Exported as STEP AP242",
        "suite_group": "adversarial",
        "subdir": "adversarial",
        "error_category": "equivalent_step_protocol",
        "expected_is_error": False,
        "reference_part_id": "B01_single_through_hole",
        "description": "Identical B01 single through-hole plate exported with STEP AP242 instead of AP214.",
        "step_ap": 242,
        "builder": lambda doc, _: build_B01(doc, STANDARD_BY_ID["B01_single_through_hole"]["params"]),
    },
]
