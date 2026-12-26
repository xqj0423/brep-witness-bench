"""Independent closed-form analytical mathematical ground truth calculator.

Strictly independent of SOLIDWORKS, Parasolid, and Open CASCADE: every formula is
derived directly from analytical geometry and calculus so CAD outputs are never
compared against the same API that produced them.
"""

from __future__ import annotations

import math
from typing import Any

from brep_witness_bench.models import BoundingBoxMm, ExpectedHoleSpec, ProvenanceKind, ValueRecord


def _vr(value: Any, unit: str | None, formula: str) -> ValueRecord:
    return ValueRecord(
        value=value,
        unit=unit,
        provenance=ProvenanceKind.ANALYTICAL_THEORY,
        formula_or_method=formula,
    )


def _r(x: float, nd: int = 6) -> float:
    return round(float(x), nd)


def compute_analytical_truth(part_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Return analytical theory records, expected spec fields, and any NOT_VERIFIED fields."""
    pi = math.pi
    records: dict[str, ValueRecord] = {}
    spec_fields: dict[str, Any] = {}
    not_verified: list[str] = []

    if part_id == "A01_rect_block":
        L, W, H = params["length_mm"], params["width_mm"], params["height_mm"]
        vol = L * W * H
        area = 2.0 * (L * W + L * H + W * H)
        c = [_r(L / 2), _r(W / 2), _r(H / 2)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L * W * H")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*(L*W + L*H + W*H)")
        records["centroid_mm"] = _vr(c, "mm", "C = (L/2, W/2, H/2)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "A02_cylinder":
        D, H = params["diameter_mm"], params["height_mm"]
        R = D / 2.0
        vol = pi * R * R * H
        area = 2.0 * pi * R * (R + H)
        c = [0.0, 0.0, _r(H / 2)]
        bbox = BoundingBoxMm(min_mm=[-R, -R, 0.0], max_mm=[R, R, H], size_mm=[D, D, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = pi * R^2 * H")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*pi*R*(R + H)")
        records["centroid_mm"] = _vr(c, "mm", "C = (0, 0, H/2)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-R,R] x [-R,R] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "A03_cone_frustum":
        R1, R2, H = params["bottom_radius_mm"], params["top_radius_mm"], params["height_mm"]
        vol = (pi * H / 3.0) * (R1 * R1 + R1 * R2 + R2 * R2)
        slant = math.hypot(H, R1 - R2)
        area = pi * (R1 * R1 + R2 * R2 + (R1 + R2) * slant)
        zc = (H / 4.0) * (R1 * R1 + 2.0 * R1 * R2 + 3.0 * R2 * R2) / (R1 * R1 + R1 * R2 + R2 * R2)
        c = [0.0, 0.0, _r(zc)]
        rmax = max(R1, R2)
        bbox = BoundingBoxMm(min_mm=[-rmax, -rmax, 0.0], max_mm=[rmax, rmax, H], size_mm=[2 * rmax, 2 * rmax, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (pi*H/3)*(R1^2 + R1*R2 + R2^2)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = pi*(R1^2 + R2^2 + (R1+R2)*sqrt(H^2+(R1-R2)^2))")
        records["centroid_mm"] = _vr(c, "mm", "z_c = (H/4)*(R1^2 + 2*R1*R2 + 3*R2^2)/(R1^2 + R1*R2 + R2^2)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-R1,R1] x [-R1,R1] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "A04_sphere":
        R = params["diameter_mm"] / 2.0
        vol = (4.0 / 3.0) * pi * R**3
        area = 4.0 * pi * R**2
        c = [0.0, 0.0, 0.0]
        bbox = BoundingBoxMm(min_mm=[-R, -R, -R], max_mm=[R, R, R], size_mm=[2 * R, 2 * R, 2 * R])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (4/3)*pi*R^3")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 4*pi*R^2")
        records["centroid_mm"] = _vr(c, "mm", "C = (0, 0, 0)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-R,R]^3")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "A05_hollow_tube":
        Ro = params["outer_diameter_mm"] / 2.0
        Ri = params["inner_diameter_mm"] / 2.0
        L = params["length_mm"]
        vol = pi * (Ro**2 - Ri**2) * L
        area = 2.0 * pi * (Ro + Ri) * L + 2.0 * pi * (Ro**2 - Ri**2)
        c = [0.0, 0.0, _r(L / 2)]
        bbox = BoundingBoxMm(min_mm=[-Ro, -Ro, 0.0], max_mm=[Ro, Ro, L], size_mm=[2 * Ro, 2 * Ro, L])
        holes = [ExpectedHoleSpec(center_mm=[0.0, 0.0, L / 2], axis=[0.0, 0.0, 1.0], diameter_mm=2 * Ri, depth_mm=L, hole_kind="through")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = pi*(Ro^2 - Ri^2)*L")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*pi*(Ro+Ri)*L + 2*pi*(Ro^2-Ri^2)")
        records["centroid_mm"] = _vr(c, "mm", "C = (0, 0, L/2)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-Ro,Ro] x [-Ro,Ro] x [0,L]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "B01_single_through_hole":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        D = params["hole_diameter_mm"]
        hx, hy = params["hole_x_mm"], params["hole_y_mm"]
        R = D / 2.0
        v_plate = L * W * T
        v_hole = pi * R * R * T
        vol = v_plate - v_hole
        area = 2.0 * (L * W + L * T + W * T) - 2.0 * pi * R * R + 2.0 * pi * R * T
        cx = (v_plate * (L / 2) - v_hole * hx) / vol
        cy = (v_plate * (W / 2) - v_hole * hy) / vol
        c = [_r(cx), _r(cy), _r(T / 2)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [ExpectedHoleSpec(center_mm=[hx, hy, T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D, depth_mm=T, hole_kind="through")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - pi*(D/2)^2*T")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2(LW+LT+WT) - 2*pi*R^2 + 2*pi*R*T")
        records["centroid_mm"] = _vr(c, "mm", "Weighted subtraction centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "B02_blind_hole":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        D, depth = params["hole_diameter_mm"], params["hole_depth_mm"]
        hx, hy = params["hole_x_mm"], params["hole_y_mm"]
        R = D / 2.0
        v_box = L * W * T
        v_hole = pi * R * R * depth
        vol = v_box - v_hole
        # Blind hole removes top disk pi*R^2, adds bottom disk pi*R^2 (net 0) + cylinder wall 2*pi*R*depth
        area = 2.0 * (L * W + L * T + W * T) + 2.0 * pi * R * depth
        cx = (v_box * (L / 2) - v_hole * hx) / vol
        cy = (v_box * (W / 2) - v_hole * hy) / vol
        cz = (v_box * (T / 2) - v_hole * (T - depth / 2)) / vol
        c = [_r(cx), _r(cy), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [ExpectedHoleSpec(center_mm=[hx, hy, T - depth / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D, depth_mm=depth, hole_kind="blind")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - pi*(D/2)^2*depth")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2(LW+LT+WT) + pi*D*depth")
        records["centroid_mm"] = _vr(c, "mm", "Weighted subtraction centroid (blind from Z=T)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "B03_stepped_hole":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        D_cb, d_cb, D_th = params["upper_diameter_mm"], params["upper_depth_mm"], params["lower_diameter_mm"]
        hx, hy = params["hole_x_mm"], params["hole_y_mm"]
        R_cb, R_th = D_cb / 2.0, D_th / 2.0
        h_lo = T - d_cb
        v_box = L * W * T
        v_up = pi * R_cb**2 * d_cb
        v_lo = pi * R_th**2 * h_lo
        vol = v_box - v_up - v_lo
        # Top loses pi*R_cb^2, step floor adds pi*(R_cb^2 - R_th^2), bottom loses pi*R_th^2 -> net -2*pi*R_th^2
        area = 2.0 * (L * W + L * T + W * T) - 2.0 * pi * R_th**2 + 2.0 * pi * R_cb * d_cb + 2.0 * pi * R_th * h_lo
        cz = (v_box * (T / 2) - v_up * (T - d_cb / 2) - v_lo * (h_lo / 2)) / vol
        c = [_r((v_box * (L / 2) - (v_up + v_lo) * hx) / vol), _r((v_box * (W / 2) - (v_up + v_lo) * hy) / vol), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [
            ExpectedHoleSpec(center_mm=[hx, hy, T - d_cb / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_cb, depth_mm=d_cb, hole_kind="stepped_segment"),
            ExpectedHoleSpec(center_mm=[hx, hy, h_lo / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_th, depth_mm=h_lo, hole_kind="stepped_segment"),
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - pi*R_cb^2*d_cb - pi*R_th^2*(T-d_cb)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box - 2*pi*R_th^2 + 2*pi*R_cb*d_cb + 2*pi*R_th*(T-d_cb)")
        records["centroid_mm"] = _vr(c, "mm", "Weighted subtraction of two coaxial cylinders")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "B04_countersunk_hole":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        D_th, D_cs, angle_deg = params["through_diameter_mm"], params["countersink_diameter_mm"], params["countersink_angle_deg"]
        hx, hy = params["hole_x_mm"], params["hole_y_mm"]
        R_th, R_cs = D_th / 2.0, D_cs / 2.0
        half_rad = math.radians(angle_deg / 2.0)
        h_cs = (R_cs - R_th) / math.tan(half_rad)
        h_cyl = T - h_cs
        v_box = L * W * T
        v_cone = (pi * h_cs / 3.0) * (R_cs**2 + R_cs * R_th + R_th**2)
        v_cyl = pi * R_th**2 * h_cyl
        vol = v_box - v_cone - v_cyl
        slant = math.hypot(h_cs, R_cs - R_th)
        area = 2.0 * (L * W + L * T + W * T) - pi * R_cs**2 - pi * R_th**2 + pi * (R_cs + R_th) * slant + 2.0 * pi * R_th * h_cyl
        # Frustum centroid from top (Z=T downward): z_from_large = (h/4)*(R1^2+2R1R2+3R2^2)/(R1^2+R1R2+R2^2)
        z_cone = T - (h_cs / 4.0) * (R_cs**2 + 2 * R_cs * R_th + 3 * R_th**2) / (R_cs**2 + R_cs * R_th + R_th**2)
        cz = (v_box * (T / 2) - v_cone * z_cone - v_cyl * (h_cyl / 2)) / vol
        c = [_r((v_box * (L / 2) - (v_cone + v_cyl) * hx) / vol), _r((v_box * (W / 2) - (v_cone + v_cyl) * hy) / vol), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [ExpectedHoleSpec(center_mm=[hx, hy, h_cyl / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_th, depth_mm=h_cyl, hole_kind="through")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - V_frustum - pi*R_th^2*(T-h_cs)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box - pi*(R_cs^2+R_th^2) + A_cone_lat + 2*pi*R_th*h_cyl")
        records["centroid_mm"] = _vr(c, "mm", "Weighted subtraction of frustum + through bore")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id in ("B05_asymmetric_multi_hole_plate", "D01_linear_pattern_1d", "D02_linear_pattern_2d", "D05_pattern_skip_instance", "F01_same_vol_hole_pos", "F03_same_hole_count_diff_dia"):
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        h_list = params["holes"]  # list of {x, y, d}
        v_box = L * W * T
        v_holes = sum(pi * (h["d"] / 2.0) ** 2 * T for h in h_list)
        vol = v_box - v_holes
        area = (
            2.0 * (L * W + L * T + W * T)
            - sum(2.0 * pi * (h["d"] / 2.0) ** 2 for h in h_list)
            + sum(pi * h["d"] * T for h in h_list)
        )
        cx = (v_box * (L / 2) - sum(pi * (h["d"] / 2.0) ** 2 * T * h["x"] for h in h_list)) / vol
        cy = (v_box * (W / 2) - sum(pi * (h["d"] / 2.0) ** 2 * T * h["y"] for h in h_list)) / vol
        c = [_r(cx), _r(cy), _r(T / 2)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [
            ExpectedHoleSpec(center_mm=[h["x"], h["y"], T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=h["d"], depth_mm=T, hole_kind="through")
            for h in h_list
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - sum(pi*(D_i/2)^2*T)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box + sum(pi*D_i*T - 2*pi*(D_i/2)^2)")
        records["centroid_mm"] = _vr(c, "mm", "Weighted subtraction across all holes")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "C01_single_edge_fillet":
        L, W, H, R = params["length_mm"], params["width_mm"], params["height_mm"], params["fillet_radius_mm"]
        a_rem = R * R * (1.0 - pi / 4.0)
        vol = L * W * H - H * a_rem
        area = 2.0 * (L * W + L * H + W * H) - 2.0 * a_rem + H * R * (pi / 2.0 - 2.0)
        # Centroid of spandrel at corner (L, W): offset from corner = R * (10 - 3*pi)/(3*(4 - pi))? Exact:
        # Moment of square [0,R]^2 about corner (0,0) = R^3/2; quarter circle centered at (R,R) has centroid at (R - 4R/(3pi))
        # Distance from corner (L,W) inward along X and Y:
        d_in = (R * R * (R / 2.0) - (pi * R * R / 4.0) * (R - 4.0 * R / (3.0 * pi))) / a_rem
        v_box = L * W * H
        v_rem = H * a_rem
        cx = (v_box * (L / 2) - v_rem * (L - d_in)) / vol
        cy = (v_box * (W / 2) - v_rem * (W - d_in)) / vol
        c = [_r(cx), _r(cy), _r(H / 2)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*H - H*R^2*(1 - pi/4)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box - 2*R^2*(1-pi/4) + H*R*(pi/2 - 2)")
        records["centroid_mm"] = _vr(c, "mm", "Exact analytical spandrel subtraction centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[], expected_fillet_radii_mm=[R])

    elif part_id == "C02_multi_edge_fillet":
        L, W, T, R = params["length_mm"], params["width_mm"], params["thickness_mm"], params["fillet_radius_mm"]
        h_list = params["holes"]
        a_rem_4 = 4.0 * R * R * (1.0 - pi / 4.0)
        v_holes = sum(pi * (h["d"] / 2.0) ** 2 * T for h in h_list)
        vol = L * W * T - T * a_rem_4 - v_holes
        area = (
            2.0 * (L * W - a_rem_4)
            + T * (2.0 * (L + W) - 8.0 * R + 2.0 * pi * R)
            - sum(2.0 * pi * (h["d"] / 2.0) ** 2 for h in h_list)
            + sum(pi * h["d"] * T for h in h_list)
        )
        # Symmetric 4 corners + symmetric 4 holes -> exact center
        c = [_r(L / 2), _r(W / 2), _r(T / 2)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [ExpectedHoleSpec(center_mm=[h["x"], h["y"], T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=h["d"], depth_mm=T, hole_kind="through") for h in h_list]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (L*W - 4*R^2*(1-pi/4) - sum(pi*r_i^2))*T")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*A_face + P_outer*T + sum(pi*D_i*T)")
        records["centroid_mm"] = _vr(c, "mm", "Symmetric 4-corner fillet and 4-hole plate centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes, expected_fillet_radii_mm=[R])

    elif part_id == "C03_internal_fillet":
        # L-section in XZ extruded along Y in [0, W]: base [0,L]x[0,T1], upright [0,L_up]x[T1,H_tot], internal fillet R at (L_up, T1)
        L, W, T1, L_up, H_tot, R = (
            params["length_mm"], params["width_mm"], params["base_height_mm"],
            params["upright_length_mm"], params["total_height_mm"], params["fillet_radius_mm"],
        )
        a_add = R * R * (1.0 - pi / 4.0)
        a_base = L * T1
        a_up = L_up * (H_tot - T1)
        a_tot = a_base + a_up + a_add
        vol = a_tot * W
        perim = L + H_tot + L_up + (H_tot - T1 - R) + (L - L_up - R) + T1 + (pi / 2.0) * R
        area = 2.0 * a_tot + perim * W
        d_out = (R * R * (R / 2.0) - (pi * R * R / 4.0) * (R - 4.0 * R / (3.0 * pi))) / a_add
        cx = (a_base * (L / 2) + a_up * (L_up / 2) + a_add * (L_up + d_out)) / a_tot
        cz = (a_base * (T1 / 2) + a_up * (T1 + (H_tot - T1) / 2) + a_add * (T1 + d_out)) / a_tot
        c = [_r(cx), _r(W / 2), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H_tot], size_mm=[L, W, H_tot])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (L*T1 + L_up*(H_tot-T1) + R^2*(1-pi/4))*W")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*A_xz + P_xz*W")
        records["centroid_mm"] = _vr(c, "mm", "Exact composite L-section + internal fillet centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H_tot]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[], expected_fillet_radii_mm=[R])

    elif part_id in ("C04_equal_chamfer", "C05_asymmetric_chamfer"):
        L, W, H = params["length_mm"], params["width_mm"], params["height_mm"]
        d_y = params["chamfer_y_mm"]
        d_z = params["chamfer_z_mm"]
        a_tri = 0.5 * d_y * d_z
        vol = L * (W * H - a_tri)
        hyp = math.hypot(d_y, d_z)
        area = 2.0 * (L * W + L * H + W * H) - 2.0 * a_tri + L * (hyp - d_y - d_z)
        # Triangle cut at corner (Y=0, Z=H): centroid at (Y = d_y/3, Z = H - d_z/3)
        a_rect = W * H
        a_rem = a_rect - a_tri
        cy = (a_rect * (W / 2) - a_tri * (d_y / 3.0)) / a_rem
        cz = (a_rect * (H / 2) - a_tri * (H - d_z / 3.0)) / a_rem
        c = [_r(L / 2), _r(cy), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*(W*H - 0.5*d_y*d_z)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box - d_y*d_z + L*(sqrt(d_y^2+d_z^2) - d_y - d_z)")
        records["centroid_mm"] = _vr(c, "mm", "Exact triangle-subtraction centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(
            expected_volume_mm3=vol,
            expected_surface_area_mm2=area,
            expected_centroid_mm=c,
            expected_bbox_mm=bbox,
            expected_holes=[],
            expected_chamfer_sizes_mm=[{"d_y_mm": d_y, "d_z_mm": d_z}],
        )

    elif part_id == "D03_circular_pattern":
        D_out, D_in, T = params["outer_diameter_mm"], params["center_bore_mm"], params["thickness_mm"]
        pcd, n_bolts, d_bolt = params["pcd_mm"], params["bolt_count"], params["bolt_diameter_mm"]
        phase_deg = params.get("start_angle_deg", 0.0)
        Ro, Ri, Rb = D_out / 2.0, D_in / 2.0, d_bolt / 2.0
        vol = T * (pi * Ro**2 - pi * Ri**2 - n_bolts * pi * Rb**2)
        area = (
            2.0 * (pi * Ro**2 - pi * Ri**2 - n_bolts * pi * Rb**2)
            + 2.0 * pi * Ro * T
            + 2.0 * pi * Ri * T
            + n_bolts * 2.0 * pi * Rb * T
        )
        c = [0.0, 0.0, _r(T / 2)]
        bbox = BoundingBoxMm(min_mm=[-Ro, -Ro, 0.0], max_mm=[Ro, Ro, T], size_mm=[D_out, D_out, T])
        holes = [ExpectedHoleSpec(center_mm=[0.0, 0.0, T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_in, depth_mm=T, hole_kind="through")]
        for k in range(n_bolts):
            ang = math.radians(phase_deg + 360.0 * k / n_bolts)
            holes.append(
                ExpectedHoleSpec(
                    center_mm=[_r((pcd / 2.0) * math.cos(ang), 5), _r((pcd / 2.0) * math.sin(ang), 5), T / 2],
                    axis=[0.0, 0.0, 1.0],
                    diameter_mm=d_bolt,
                    depth_mm=T,
                    hole_kind="through",
                )
            )
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = T*pi*(Ro^2 - Ri^2 - n*Rb^2)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = 2*A_face + 2*pi*T*(Ro + Ri + n*Rb)")
        records["centroid_mm"] = _vr(c, "mm", "Symmetric polar pattern centroid = (0, 0, T/2)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-Ro,Ro] x [-Ro,Ro] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "D04_asymmetric_mirror":
        # Base plate X in [-50, 50], Y in [0, 60], Z in [0, 12]
        # Asymmetric boss on +X: X in [15, 35], Y in [10, 26], Z in [12, 22], mirrored to [-35, -15], Y in [10, 26]
        # Two holes on +X: (25, 18, D=8 through Z=0..22) and (38, 45, D=10 through Z=0..12), mirrored to -X
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        bx1, bx2, by1, by2, bh = params["boss_x1_mm"], params["boss_x2_mm"], params["boss_y1_mm"], params["boss_y2_mm"], params["boss_height_mm"]
        h_list = params["holes"]  # mirrored pairs already expanded
        bw, bd = bx2 - bx1, by2 - by1
        v_base = L * W * T
        v_bosses = 2.0 * bw * bd * bh
        v_holes = sum(pi * (h["d"] / 2.0) ** 2 * h["depth"] for h in h_list)
        vol = v_base + v_bosses - v_holes
        # Area: base + 2 * boss side walls (top face of boss replaces covered base area -> net 0) + hole walls - 2*hole disks
        area = (
            2.0 * (L * W + L * T + W * T)
            + 2.0 * (2.0 * (bw + bd) * bh)
            + sum(pi * h["d"] * h["depth"] - 2.0 * pi * (h["d"] / 2.0) ** 2 for h in h_list)
        )
        # Symmetric in X (about X=0)
        cy_num = (
            v_base * (W / 2)
            + v_bosses * ((by1 + by2) / 2.0)
            - sum(pi * (h["d"] / 2.0) ** 2 * h["depth"] * h["y"] for h in h_list)
        )
        cz_num = (
            v_base * (T / 2)
            + v_bosses * (T + bh / 2.0)
            - sum(pi * (h["d"] / 2.0) ** 2 * h["depth"] * (h["depth"] / 2.0) for h in h_list)
        )
        c = [0.0, _r(cy_num / vol), _r(cz_num / vol)]
        bbox = BoundingBoxMm(min_mm=[-L / 2, 0.0, 0.0], max_mm=[L / 2, W, T + bh], size_mm=[L, W, T + bh])
        holes = [
            ExpectedHoleSpec(center_mm=[h["x"], h["y"], h["depth"] / 2.0], axis=[0.0, 0.0, 1.0], diameter_mm=h["d"], depth_mm=h["depth"], hole_kind="through")
            for h in h_list
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T + 2*bw*bd*bh - sum(V_holes)")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_base + 2*P_boss*bh + sum(A_hole_wall - 2*A_disk)")
        records["centroid_mm"] = _vr(c, "mm", "Mirror-symmetric in X (cx=0), composite Y/Z centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-L/2,L/2] x [0,W] x [0,T+bh]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "E01_keyed_stepped_shaft":
        # 3 concentric cylinders along Z: (D1,L1), (D2,L2), (D3,L3) + rectangular keyway cut from +Y on step 1
        # Keyway spans X in [-kw/2, kw/2], Y in [R1 - kd, R1], Z in [kz1, kz2]
        D1, L1 = params["d1_mm"], params["l1_mm"]
        D2, L2 = params["d2_mm"], params["l2_mm"]
        D3, L3 = params["d3_mm"], params["l3_mm"]
        kw, kd, kz1, kz2 = params["key_width_mm"], params["key_depth_mm"], params["key_z1_mm"], params["key_z2_mm"]
        R1, R2, R3 = D1 / 2.0, D2 / 2.0, D3 / 2.0
        kl = kz2 - kz1
        # Exact cross-section area removed from circle of radius R1 by horizontal chord y_bot = R1 - kd and vertical lines x = +/- kw/2:
        # Integral from -kw/2 to +kw/2 of (sqrt(R1^2 - x^2) - (R1 - kd)) dx
        # Analytical integral: 2 * [ (x/2)*sqrt(R1^2-x^2) + (R1^2/2)*asin(x/R1) ]_{0}^{kw/2} - kw*(R1 - kd)
        hx = kw / 2.0
        y_edge = math.sqrt(R1 * R1 - hx * hx)
        a_under_arc = hx * y_edge + R1 * R1 * math.asin(hx / R1)
        a_key = a_under_arc - kw * (R1 - kd)
        v_key = a_key * kl
        v1, v2, v3 = pi * R1**2 * L1, pi * R2**2 * L2, pi * R3**2 * L3
        vol = v1 + v2 + v3 - v_key
        # Exact surface area:
        # Stepped shaft without keyway: 2*pi*(R1*L1 + R2*L2 + R3*L3) + 2*pi*R2^2 (since R2 > R1, R3: left face pi*R1^2 + step1 pi*(R2^2-R1^2) + step2 pi*(R2^2-R3^2) + right face pi*R3^2 = 2*pi*R2^2)
        arc_removed = 2.0 * R1 * math.asin(hx / R1)
        wall_h = y_edge - (R1 - kd)
        area_shaft = 2.0 * pi * (R1 * L1 + R2 * L2 + R3 * L3) + 2.0 * pi * max(R1, R2, R3) ** 2
        area = area_shaft - arc_removed * kl + (kw + 2.0 * wall_h) * kl + 2.0 * a_key
        # Centroid Z & Y:
        # Moment of keyway section in Y: integral_{-hx}^{hx} 0.5*( (R1^2 - x^2) - (R1 - kd)^2 ) dx
        y_bot = R1 - kd
        my_key = (R1**2 - y_bot**2) * hx - (hx**3) / 3.0  # exact integral of 0.5*(R1^2-x^2-y_bot^2) over [-hx, hx] is 2 * 0.5 * [...]
        cy = (-my_key * kl) / vol
        cz = (v1 * (L1 / 2) + v2 * (L1 + L2 / 2) + v3 * (L1 + L2 + L3 / 2) - v_key * ((kz1 + kz2) / 2)) / vol
        c = [0.0, _r(cy), _r(cz)]
        rmax = max(R1, R2, R3)
        Ltot = L1 + L2 + L3
        bbox = BoundingBoxMm(min_mm=[-rmax, -rmax, 0.0], max_mm=[rmax, rmax, Ltot], size_mm=[2 * rmax, 2 * rmax, Ltot])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = sum(pi*R_i^2*L_i) - kl*(hx*sqrt(R1^2-hx^2)+R1^2*asin(hx/R1)-kw*(R1-kd))")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "Exact analytical stepped shaft + rectangular keyway surface area")
        records["centroid_mm"] = _vr(c, "mm", "Exact analytical integral centroid including keyway shift in Y")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-Rmax,Rmax] x [-Rmax,Rmax] x [0,Ltot]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "E02_flange":
        Df, Tf = params["flange_od_mm"], params["flange_thickness_mm"]
        Dh, Htot = params["hub_od_mm"], params["total_height_mm"]
        Db = params["bore_id_mm"]
        pcd, nb, dbolt = params["pcd_mm"], params["bolt_count"], params["bolt_diameter_mm"]
        Rf, Rh, Rb, Rblt = Df / 2.0, Dh / 2.0, Db / 2.0, dbolt / 2.0
        Hh = Htot - Tf
        v_flange = pi * (Rf**2 - Rb**2) * Tf - nb * pi * Rblt**2 * Tf
        v_hub = pi * (Rh**2 - Rb**2) * Hh
        vol = v_flange + v_hub
        area = (
            2.0 * pi * (Rf**2 - Rb**2)
            - 2.0 * nb * pi * Rblt**2
            + 2.0 * pi * Rf * Tf
            + 2.0 * pi * Rh * Hh
            + 2.0 * pi * Rb * Htot
            + nb * 2.0 * pi * Rblt * Tf
        )
        cz = (v_flange * (Tf / 2) + v_hub * (Tf + Hh / 2)) / vol
        c = [0.0, 0.0, _r(cz)]
        bbox = BoundingBoxMm(min_mm=[-Rf, -Rf, 0.0], max_mm=[Rf, Rf, Htot], size_mm=[Df, Df, Htot])
        holes = [ExpectedHoleSpec(center_mm=[0.0, 0.0, Htot / 2], axis=[0.0, 0.0, 1.0], diameter_mm=Db, depth_mm=Htot, hole_kind="through")]
        for k in range(nb):
            ang = math.radians(360.0 * k / nb)
            holes.append(
                ExpectedHoleSpec(
                    center_mm=[_r((pcd / 2.0) * math.cos(ang), 5), _r((pcd / 2.0) * math.sin(ang), 5), Tf / 2],
                    axis=[0.0, 0.0, 1.0],
                    diameter_mm=dbolt,
                    depth_mm=Tf,
                    hole_kind="through",
                )
            )
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = pi*(Rf^2-Rb^2)*Tf + pi*(Rh^2-Rb^2)*(Htot-Tf) - nb*pi*Rblt^2*Tf")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "Exact analytical flange + hub + bore + bolt holes area")
        records["centroid_mm"] = _vr(c, "mm", "Axisymmetric Z centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[-Rf,Rf] x [-Rf,Rf] x [0,Htot]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "E03_bearing_housing":
        # Base plate X in [0, L], Y in [0, W], Z in [0, Tb]
        # Bearing tower centered at X=L/2, width 2*Rt, rect Z in [Tb, Zc] + semicircle top radius Rt centered at (L/2, Zc), full depth Y in [0, W]
        # Horizontal bearing bore D_bore along Y at (L/2, Zc)
        # 2 vertical base mounting holes D_mnt along Z at (mx1, W/2) and (mx2, W/2)
        L, W, Tb = params["base_length_mm"], params["width_mm"], params["base_thickness_mm"]
        Rt, Zc, D_bore = params["tower_radius_mm"], params["bore_center_z_mm"], params["bore_diameter_mm"]
        D_mnt, mx1, mx2 = params["mount_hole_diameter_mm"], params["mount_x1_mm"], params["mount_x2_mm"]
        Rb = D_bore / 2.0
        Rm = D_mnt / 2.0
        a_base = L * Tb
        a_rect = (2.0 * Rt) * (Zc - Tb)
        a_semi = 0.5 * pi * Rt**2
        a_bore = pi * Rb**2
        v_xz = (a_base + a_rect + a_semi - a_bore) * W
        v_mnt = 2.0 * pi * Rm**2 * Tb
        vol = v_xz - v_mnt
        # Surface area: 2*A_xz + perimeter_xz * W + bore wall + 2*mount hole walls - 4*mount disks
        a_xz = a_base + a_rect + a_semi - a_bore
        perim_xz = L + 2.0 * Tb + (L - 2.0 * Rt) + 2.0 * (Zc - Tb) + pi * Rt
        area = 2.0 * a_xz + perim_xz * W + 2.0 * pi * Rb * W + 2.0 * (2.0 * pi * Rm * Tb - 2.0 * pi * Rm**2)
        cz_num = (
            a_base * W * (Tb / 2.0)
            + a_rect * W * (Tb + (Zc - Tb) / 2.0)
            + a_semi * W * (Zc + 4.0 * Rt / (3.0 * pi))
            - a_bore * W * Zc
            - v_mnt * (Tb / 2.0)
        )
        c = [_r(L / 2.0), _r(W / 2.0), _r(cz_num / vol)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, Zc + Rt], size_mm=[L, W, Zc + Rt])
        holes = [
            ExpectedHoleSpec(center_mm=[L / 2.0, W / 2.0, Zc], axis=[0.0, 1.0, 0.0], diameter_mm=D_bore, depth_mm=W, hole_kind="through"),
            ExpectedHoleSpec(center_mm=[mx1, W / 2.0, Tb / 2.0], axis=[0.0, 0.0, 1.0], diameter_mm=D_mnt, depth_mm=Tb, hole_kind="through"),
            ExpectedHoleSpec(center_mm=[mx2, W / 2.0, Tb / 2.0], axis=[0.0, 0.0, 1.0], diameter_mm=D_mnt, depth_mm=Tb, hole_kind="through"),
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (L*Tb + 2*Rt*(Zc-Tb) + 0.5*pi*Rt^2 - pi*Rb^2)*W - 2*pi*Rm^2*Tb")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "Exact analytical pillow-block bearing housing surface area")
        records["centroid_mm"] = _vr(c, "mm", "Exact composite centroid (symmetric in X and Y)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,Zc+Rt]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "E04_l_bracket":
        # Horizontal leg [0,L]x[0,W]x[0,T], vertical leg [0,T]x[0,W]x[0,H], internal fillet R at (X=T, Z=T)
        # 2 base holes (axis Z) + 2 wall holes (axis X)
        L, W, H, T, R = params["length_mm"], params["width_mm"], params["height_mm"], params["thickness_mm"], params["fillet_radius_mm"]
        D_h = params["hole_diameter_mm"]
        Rh = D_h / 2.0
        base_holes = params["base_holes_xy"]
        wall_holes = params["wall_holes_yz"]
        a_fil = R * R * (1.0 - pi / 4.0)
        a_sec = L * T + T * (H - T) + a_fil
        v_solid = a_sec * W
        n_h = len(base_holes) + len(wall_holes)
        v_h = n_h * pi * Rh**2 * T
        vol = v_solid - v_h
        perim = L + H + T + (H - T - R) + (L - T - R) + T + (pi / 2.0) * R
        area = 2.0 * a_sec + perim * W + n_h * (2.0 * pi * Rh * T - 2.0 * pi * Rh**2)
        d_out = (R * R * (R / 2.0) - (pi * R * R / 4.0) * (R - 4.0 * R / (3.0 * pi))) / a_fil
        cx_num = (
            L * T * W * (L / 2)
            + T * (H - T) * W * (T / 2)
            + a_fil * W * (T + d_out)
            - sum(pi * Rh**2 * T * x for x, _ in base_holes)
            - len(wall_holes) * pi * Rh**2 * T * (T / 2)
        )
        cz_num = (
            L * T * W * (T / 2)
            + T * (H - T) * W * (T + (H - T) / 2)
            + a_fil * W * (T + d_out)
            - len(base_holes) * pi * Rh**2 * T * (T / 2)
            - sum(pi * Rh**2 * T * z for _, z in wall_holes)
        )
        c = [_r(cx_num / vol), _r(W / 2.0), _r(cz_num / vol)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        holes = [
            ExpectedHoleSpec(center_mm=[x, y, T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_h, depth_mm=T, hole_kind="through")
            for x, y in base_holes
        ] + [
            ExpectedHoleSpec(center_mm=[T / 2, y, z], axis=[1.0, 0.0, 0.0], diameter_mm=D_h, depth_mm=T, hole_kind="through")
            for y, z in wall_holes
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = (L*T + T*(H-T) + R^2*(1-pi/4))*W - n_h*pi*Rh^2*T")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "Exact L-bracket + internal fillet + 4 orthogonal holes area")
        records["centroid_mm"] = _vr(c, "mm", "Exact composite centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes, expected_fillet_radii_mm=[R])

    elif part_id == "E05_ribbed_bracket":
        # Base [0,L]x[0,W]x[0,Tb], back wall [0,Tw]x[0,W]x[0,H]
        # Triangular gusset rib thickness Tr centered at Y=W/2, vertices in XZ: (Tw, Tb), (Tw+rl, Tb), (Tw, Tb+rh)
        # 2 base holes D_h at base_holes_xy
        L, W, Tb, Tw, H = params["length_mm"], params["width_mm"], params["base_thickness_mm"], params["wall_thickness_mm"], params["height_mm"]
        rl, rh, Tr = params["rib_length_mm"], params["rib_height_mm"], params["rib_thickness_mm"]
        D_h = params["hole_diameter_mm"]
        Rh = D_h / 2.0
        bholes = params["base_holes_xy"]
        v_base = L * W * Tb
        v_wall = Tw * W * (H - Tb)
        a_rib = 0.5 * rl * rh
        v_rib = a_rib * Tr
        v_holes = len(bholes) * pi * Rh**2 * Tb
        vol = v_base + v_wall + v_rib - v_holes
        # Area: L-body + 2*a_rib + hyp*Tr - (rl+rh)*Tr (contact faces on base & wall removed!) + holes
        a_l_sec = L * Tb + Tw * (H - Tb)
        perim_l = 2.0 * (L + H)
        hyp = math.hypot(rl, rh)
        area = (
            2.0 * a_l_sec + perim_l * W
            + 2.0 * a_rib + hyp * Tr - (rl + rh) * Tr
            + len(bholes) * (2.0 * pi * Rh * Tb - 2.0 * pi * Rh**2)
        )
        cx = (v_base * (L / 2) + v_wall * (Tw / 2) + v_rib * (Tw + rl / 3.0) - sum(pi * Rh**2 * Tb * x for x, _ in bholes)) / vol
        cz = (v_base * (Tb / 2) + v_wall * (Tb + (H - Tb) / 2) + v_rib * (Tb + rh / 3.0) - v_holes * (Tb / 2)) / vol
        c = [_r(cx), _r(W / 2.0), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        holes = [
            ExpectedHoleSpec(center_mm=[x, y, Tb / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D_h, depth_mm=Tb, hole_kind="through")
            for x, y in bholes
        ]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*Tb + Tw*W*(H-Tb) + 0.5*rl*rh*Tr - n*pi*Rh^2*Tb")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "Exact analytical L-body + triangular gusset rib + holes area")
        records["centroid_mm"] = _vr(c, "mm", "Exact composite centroid with triangle rib (Tw+rl/3, W/2, Tb+rh/3)")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "F02_same_bbox_internal_struct":
        # Block [0,80]x[0,60]x[0,24] with top pocket [15,65]x[15,45]x[12,24] (50x30x12) + center boss D=16, H=10 rising from Z=12 to Z=22
        L, W, H = params["length_mm"], params["width_mm"], params["height_mm"]
        pl, pw, pd = params["pocket_length_mm"], params["pocket_width_mm"], params["pocket_depth_mm"]
        bd, bh = params["boss_diameter_mm"], params["boss_height_mm"]
        Rb = bd / 2.0
        v_box = L * W * H
        v_pock = pl * pw * pd
        v_boss = pi * Rb**2 * bh
        vol = v_box - v_pock + v_boss
        area = 2.0 * (L * W + L * H + W * H) + 2.0 * (pl + pw) * pd + 2.0 * pi * Rb * bh
        cz = (v_box * (H / 2) - v_pock * (H - pd / 2) + v_boss * (H - pd + bh / 2)) / vol
        c = [_r(L / 2), _r(W / 2), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, H], size_mm=[L, W, H])
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*H - pl*pw*pd + pi*Rb^2*bh")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box + 2*(pl+pw)*pd + 2*pi*Rb*bh")
        records["centroid_mm"] = _vr(c, "mm", "Symmetric in X/Y, exact Z centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,H]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=[])

    elif part_id == "F04_same_outer_diff_blind_depth":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        D, depth = params["hole_diameter_mm"], params["hole_depth_mm"]
        hx, hy = params["hole_x_mm"], params["hole_y_mm"]
        R = D / 2.0
        v_box = L * W * T
        v_hole = pi * R**2 * depth
        vol = v_box - v_hole
        area = 2.0 * (L * W + L * T + W * T) + 2.0 * pi * R * depth
        cz = (v_box * (T / 2) - v_hole * (T - depth / 2)) / vol
        c = [_r(L / 2), _r(W / 2), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T], size_mm=[L, W, T])
        holes = [ExpectedHoleSpec(center_mm=[hx, hy, T - depth / 2], axis=[0.0, 0.0, 1.0], diameter_mm=D, depth_mm=depth, hole_kind="blind")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T - pi*(D/2)^2*depth")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box + pi*D*depth")
        records["centroid_mm"] = _vr(c, "mm", "Symmetric X/Y, blind depth Z shift")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    elif part_id == "F05_same_vol_area_diff_feature_pos":
        L, W, T = params["length_mm"], params["width_mm"], params["thickness_mm"]
        bx1, bx2, by1, by2, bh = params["boss_x1_mm"], params["boss_x2_mm"], params["boss_y1_mm"], params["boss_y2_mm"], params["boss_height_mm"]
        hx, hy, hd = params["hole_x_mm"], params["hole_y_mm"], params["hole_diameter_mm"]
        bw, bd, Rh = bx2 - bx1, by2 - by1, hd / 2.0
        v_box = L * W * T
        v_boss = bw * bd * bh
        v_hole = pi * Rh**2 * T
        vol = v_box + v_boss - v_hole
        area = 2.0 * (L * W + L * T + W * T) + 2.0 * (bw + bd) * bh + pi * hd * T - 2.0 * pi * Rh**2
        cx = (v_box * (L / 2) + v_boss * ((bx1 + bx2) / 2) - v_hole * hx) / vol
        cy = (v_box * (W / 2) + v_boss * ((by1 + by2) / 2) - v_hole * hy) / vol
        cz = (v_box * (T / 2) + v_boss * (T + bh / 2) - v_hole * (T / 2)) / vol
        c = [_r(cx), _r(cy), _r(cz)]
        bbox = BoundingBoxMm(min_mm=[0.0, 0.0, 0.0], max_mm=[L, W, T + bh], size_mm=[L, W, T + bh])
        holes = [ExpectedHoleSpec(center_mm=[hx, hy, T / 2], axis=[0.0, 0.0, 1.0], diameter_mm=hd, depth_mm=T, hole_kind="through")]
        records["volume_mm3"] = _vr(_r(vol), "mm^3", "V = L*W*T + bw*bd*bh - pi*(hd/2)^2*T")
        records["surface_area_mm2"] = _vr(_r(area), "mm^2", "A = A_box + 2*(bw+bd)*bh + pi*hd*T - 2*pi*Rh^2")
        records["centroid_mm"] = _vr(c, "mm", "Asymmetric boss + hole composite centroid")
        records["bbox_mm"] = _vr(bbox.model_dump(), "mm", "[0,L] x [0,W] x [0,T+bh]")
        spec_fields.update(expected_volume_mm3=vol, expected_surface_area_mm2=area, expected_centroid_mm=c, expected_bbox_mm=bbox, expected_holes=holes)

    else:
        not_verified.extend(["volume_mm3", "surface_area_mm2", "centroid_mm", "bbox_mm"])

    return {
        "analytical_theory": records,
        "spec_fields": spec_fields,
        "not_verified_fields": not_verified,
    }
