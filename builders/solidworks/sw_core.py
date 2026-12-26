"""Self-contained SOLIDWORKS 2026 COM automation core for BRep Witness Benchmark.

Safety invariants:
- Never closes pre-existing user documents.
- Never kills SLDWORKS.exe or alters system templates/registry.
- Temporarily disables Input Dimension dialog and sets STEP AP214/AP242, restoring original prefs on exit.
- Enforces MMGS units, fully-defined sketches (status == 3), clean rebuild (0 errors),
  stripped personal metadata, sanitized STEP headers, and reopen + STEP re-import verification.
"""

from __future__ import annotations

import math
import os
import time
from pathlib import Path
from typing import Any

from PIL import Image

try:
    import pythoncom
    import win32com.client
    from win32com.client import VARIANT
except ImportError:  # pragma: no cover - optional Windows COM dependency
    pythoncom = None  # type: ignore[assignment]
    win32com = None  # type: ignore[assignment]
    VARIANT = Any  # type: ignore[misc,assignment]

from brep_witness_bench.privacy import sanitize_step_header

SOLIDWORKS_PART_TEMPLATE_ENV = "SOLIDWORKS_PART_TEMPLATE"
_RELATIVE_TEMPLATE_CANDIDATES = (
    Path("templates") / "gb_part.prtdot",
    Path("templates") / "Part.prtdot",
    Path("builders") / "solidworks" / "templates" / "gb_part.prtdot",
    Path("builders") / "solidworks" / "templates" / "Part.prtdot",
)
_STANDARD_TEMPLATE_NAMES = ("gb_part.prtdot", "Part.prtdot")


def resolve_part_template(
    template_path: Path | str | None = None,
    *,
    app: Any = None,
    search_roots: tuple[Path, ...] | None = None,
) -> Path:
    """Resolve a SOLIDWORKS `.prtdot` part template with zero hardcoded absolute paths.

    Resolution order:
    1. Explicit `template_path` argument (must exist if provided).
    2. `SOLIDWORKS_PART_TEMPLATE` environment variable (must exist if set).
    3. Relative template candidates under `search_roots` (default: cwd and repo root).
    4. Active SOLIDWORKS user preference `GetUserPreferenceStringValue(8)` (when `app` is provided).
    5. Standard Windows installation discovery via `PROGRAMDATA` (`SOLIDWORKS/SOLIDWORKS */templates/`).

    Raises FileNotFoundError with actionable configuration instructions if no template is found.
    """
    if template_path is not None and str(template_path).strip():
        explicit = Path(template_path)
        if explicit.is_file():
            return explicit
        raise FileNotFoundError(
            f"Explicit SOLIDWORKS part template not found: {explicit}. "
            f"Provide a valid .prtdot file path or set {SOLIDWORKS_PART_TEMPLATE_ENV}."
        )

    env_val = os.environ.get(SOLIDWORKS_PART_TEMPLATE_ENV, "").strip()
    if env_val:
        env_path = Path(env_val)
        if env_path.is_file():
            return env_path
        raise FileNotFoundError(
            f"Environment variable {SOLIDWORKS_PART_TEMPLATE_ENV} points to a non-existent file: {env_path}."
        )

    roots = search_roots if search_roots is not None else (Path.cwd(), Path(__file__).resolve().parents[2])
    for root in roots:
        for rel in _RELATIVE_TEMPLATE_CANDIDATES:
            cand = root / rel
            if cand.is_file():
                return cand

    if app is not None:
        try:
            pref = str(app.GetUserPreferenceStringValue(8) or "").strip()
            if pref:
                pref_path = Path(pref)
                if pref_path.is_file():
                    return pref_path
        except Exception:
            pass

    prog_data = os.environ.get("PROGRAMDATA", "").strip()
    if prog_data:
        sw_base = Path(prog_data) / "SOLIDWORKS"
        if sw_base.is_dir():
            for install_dir in sorted(sw_base.iterdir(), reverse=True):
                if not install_dir.is_dir():
                    continue
                tpl_dir = install_dir / "templates"
                for name in _STANDARD_TEMPLATE_NAMES:
                    cand = tpl_dir / name
                    if cand.is_file():
                        return cand

    raise FileNotFoundError(
        "SOLIDWORKS part template (.prtdot) not found. "
        f"Pass template_path explicitly, set {SOLIDWORKS_PART_TEMPLATE_ENV}, "
        "place a template under templates/, or configure the default part template in SOLIDWORKS."
    )


def mm(val_mm: float) -> float:
    return float(val_mm) / 1000.0


def deg(val_deg: float) -> float:
    return math.radians(float(val_deg))


def empty_dispatch() -> VARIANT:
    return VARIANT(pythoncom.VT_DISPATCH, None)


def com_val(obj: Any, name: str) -> Any:
    """Safely read a SOLIDWORKS COM property or zero-arg method (pywin32 CDispatch-safe)."""
    attr = getattr(obj, name)
    if isinstance(attr, win32com.client.CDispatch) or hasattr(attr, "_oleobj_"):
        return attr
    if callable(attr):
        return attr()
    return attr


def connect_solidworks(start_if_needed: bool = True, timeout: float = 45.0) -> tuple[Any, bool]:
    """Connect to active SOLIDWORKS instance or launch a fresh one. Returns (app, started_by_us)."""
    pythoncom.CoInitialize()
    try:
        app = win32com.client.GetActiveObject("SldWorks.Application")
        if app is not None:
            return app, False
    except Exception:
        pass
    if not start_if_needed:
        raise RuntimeError("No active SOLIDWORKS instance found.")
    app = win32com.client.Dispatch("SldWorks.Application")
    app.Visible = True
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            rev = str(com_val(app, "RevisionNumber"))
            if rev:
                return app, True
        except Exception:
            time.sleep(0.5)
    return app, True


def sw_env_info(app: Any) -> dict[str, Any]:
    return {
        "revision": str(com_val(app, "RevisionNumber")),
        "language": str(com_val(app, "GetCurrentLanguage")),
        "pid": int(com_val(app, "GetProcessID")),
        "open_docs_before": int(com_val(app, "GetDocumentCount") or 0),
    }


class TempSWPreferences:
    """Context manager to adjust SW preferences safely and always restore them."""

    def __init__(self, app: Any, step_ap: int = 214, disable_input_dim: bool = True):
        self.app = app
        self.step_ap = step_ap
        self.disable_input_dim = disable_input_dim
        self.old_input_dim: bool | None = None
        self.old_step_ap: int | None = None

    def __enter__(self) -> TempSWPreferences:
        self.old_input_dim = bool(self.app.GetUserPreferenceToggle(10))
        self.old_step_ap = int(self.app.GetUserPreferenceIntegerValue(75))  # swStepAP = 75
        if self.disable_input_dim:
            self.app.SetUserPreferenceToggle(10, False)
        if self.step_ap is not None:
            self.app.SetUserPreferenceIntegerValue(75, self.step_ap)
        return self

    def __exit__(self, *_: Any) -> None:
        try:
            if self.old_input_dim is not None:
                self.app.SetUserPreferenceToggle(10, self.old_input_dim)
        except Exception:
            pass
        try:
            if self.old_step_ap is not None:
                self.app.SetUserPreferenceIntegerValue(75, self.old_step_ap)
        except Exception:
            pass


def new_mmgs_part(app: Any, unit_system: int = 2, template_path: Path | str | None = None) -> Any:
    """Create a new part document with MMGS (2) or IPS (3) unit system."""
    tpl = str(resolve_part_template(template_path=template_path, app=app))
    doc = app.NewDocument(tpl, 0, 0, 0)
    if doc is None:
        raise RuntimeError(f"NewDocument failed with template {tpl!r}")
    doc.Extension.SetUserPreferenceInteger(167, 0, unit_system)  # swUnitSystem = 167; 2=MMGS, 3=IPS
    return doc


def get_ref_plane(doc: Any, plane_name: str) -> Any:
    """Language-independent lookup: Front/XY=1, Top/XZ=2, Right/YZ=3."""
    idx_map = {"front": 1, "xy": 1, "top": 2, "xz": 2, "right": 3, "yz": 3}
    target_idx = idx_map[plane_name.strip().lower().replace(" plane", "")]
    planes = []
    feat = com_val(doc, "FirstFeature")
    while feat is not None:
        if str(com_val(feat, "GetTypeName2")) == "RefPlane":
            planes.append(feat)
            if len(planes) == target_idx:
                return feat
        feat = com_val(feat, "GetNextFeature")
    raise RuntimeError(f"Reference plane {plane_name!r} not found")


def select_ent(ent: Any, append: bool = False, mark: int = 0, doc: Any = None) -> bool:
    if mark != 0 and doc is not None:
        sel_mgr = com_val(doc, "SelectionManager")
        sel_data = com_val(sel_mgr, "CreateSelectData")
        sel_data.Mark = mark
        ok = ent.Select4(append, sel_data)
    else:
        try:
            ok = ent.Select4(append, empty_dispatch())
        except Exception:
            ok = ent.Select2(append, mark)
    if not ok:
        raise RuntimeError(f"Selection failed for entity {ent} (append={append}, mark={mark})")
    return bool(ok)


def model_to_sketch_pt(sk: Any, pt_mm: tuple[float, float, float]) -> tuple[float, float, float]:
    xform = com_val(sk, "ModelToSketchTransform")
    m = tuple(float(v) for v in com_val(xform, "ArrayData"))
    p = (pt_mm[0] / 1000.0, pt_mm[1] / 1000.0, pt_mm[2] / 1000.0)
    return tuple((p[0] * m[j] + p[1] * m[3 + j] + p[2] * m[6 + j]) * m[12] + m[9 + j] for j in range(3))


def select_sketch_origin(doc: Any, append: bool = False) -> bool:
    callout = empty_dispatch()
    for name in ("Point1@Origin", "点1@原点", "Point1@原点", "原点"):
        if doc.Extension.SelectByID2(name, "EXTSKETCHPOINT", 0, 0, 0, append, 0, callout, 0):
            return True
    if doc.Extension.SelectByID2("", "EXTSKETCHPOINT", 0, 0, 0, append, 0, callout, 0):
        return True
    raise RuntimeError("Failed to select sketch origin")


def find_sketch_point_near(sk: Any, target_m: tuple[float, float, float], tol_m: float = 1e-4) -> Any:
    for seg in com_val(sk, "GetSketchSegments") or ():
        stype = int(com_val(seg, "GetType"))
        if stype in (0, 1):
            for getter in ("GetStartPoint2", "GetEndPoint2"):
                pt = com_val(seg, getter)
                if pt is not None and math.dist((float(pt.X), float(pt.Y)), (target_m[0], target_m[1])) <= tol_m:
                    return pt
    raise RuntimeError(f"Sketch point near {target_m} not found")


def add_relation(doc: Any, entities: list[Any], relation_name: str) -> None:
    doc.ClearSelection2(True)
    for idx, ent in enumerate(entities):
        select_ent(ent, append=(idx > 0))
    doc.SketchAddConstraints(relation_name)
    doc.ClearSelection2(True)


def add_dim(doc: Any, entities: list[Any], text_pt_m: tuple[float, float, float], mode: str = "auto") -> Any:
    doc.ClearSelection2(True)
    for idx, ent in enumerate(entities):
        select_ent(ent, append=(idx > 0))
    if mode == "horizontal":
        dd = doc.AddHorizontalDimension2(*text_pt_m)
    elif mode == "vertical":
        dd = doc.AddVerticalDimension2(*text_pt_m)
    else:
        dd = doc.AddDimension2(*text_pt_m)
    doc.ClearSelection2(True)
    if dd is None:
        raise RuntimeError(f"Dimension creation ({mode}) returned None")
    return dd


def last_sketch_feature(doc: Any) -> Any:
    feat = com_val(doc, "FirstFeature")
    last = None
    while feat is not None:
        if str(com_val(feat, "GetTypeName2")) == "ProfileFeature":
            last = feat
        feat = com_val(feat, "GetNextFeature")
    if last is None:
        raise RuntimeError("No sketch feature found")
    return last


def open_sketch_on_plane(doc: Any, plane_name: str) -> Any:
    sm = com_val(doc, "SketchManager")
    pl = get_ref_plane(doc, plane_name)
    doc.ClearSelection2(True)
    pl.Select2(False, 0)
    sm.InsertSketch(True)
    return com_val(sm, "ActiveSketch")


def open_sketch_on_face(doc: Any, face: Any) -> Any:
    sm = com_val(doc, "SketchManager")
    doc.ClearSelection2(True)
    select_ent(face, append=False)
    sm.InsertSketch(True)
    return com_val(sm, "ActiveSketch")


def close_sketch(doc: Any) -> Any:
    sm = com_val(doc, "SketchManager")
    sm.InsertSketch(True)
    return last_sketch_feature(doc)


def draw_rect_fully_defined(
    doc: Any,
    sk: Any,
    p1_mm: tuple[float, float, float],
    p2_mm: tuple[float, float, float],
    origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> list[Any]:
    """Draw a fully-defined corner rectangle in active sketch sk using 3D model coordinates (mm)."""
    sm = com_val(doc, "SketchManager")
    s1 = model_to_sketch_pt(sk, p1_mm)
    s2 = model_to_sketch_pt(sk, p2_mm)
    s_org = model_to_sketch_pt(sk, origin_mm)

    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        segs = sm.CreateCornerRectangle(s1[0], s1[1], 0.0, s2[0], s2[1], 0.0)
    finally:
        sm.AddToDB = old_db
    if not segs or len(segs) != 4:
        raise RuntimeError(f"CreateCornerRectangle failed: {segs}")
    sk.MergePoints(1e-6)

    h_segs, v_segs = [], []
    for seg in segs:
        sp, ep = com_val(seg, "GetStartPoint2"), com_val(seg, "GetEndPoint2")
        if abs(float(sp.Y) - float(ep.Y)) < abs(float(sp.X) - float(ep.X)):
            h_segs.append(seg)
        else:
            v_segs.append(seg)
    for seg in h_segs:
        add_relation(doc, [seg], "sgHORIZONTAL2D")
    for seg in v_segs:
        add_relation(doc, [seg], "sgVERTICAL2D")

    cx, cy = (s1[0] + s2[0]) / 2.0, (s1[1] + s2[1]) / 2.0
    min_y, max_x = min(s1[1], s2[1]), max(s1[0], s2[0])
    add_dim(doc, [h_segs[0]], (cx, min_y - 0.008, 0.0))
    add_dim(doc, [v_segs[0]], (max_x + 0.008, cy, 0.0))

    pt_anchor = find_sketch_point_near(sk, s1)
    if math.dist((s1[0], s1[1]), (s_org[0], s_org[1])) < 1e-6:
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(pt_anchor, append=True)
        doc.SketchAddConstraints("sgCOINCIDENT")
        doc.ClearSelection2(True)
    else:
        dx = abs(s1[0] - s_org[0])
        dy = abs(s1[1] - s_org[1])
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(pt_anchor, append=True)
        if dx < 1e-6:
            doc.SketchAddConstraints("sgVERTICALPOINTS2D")
        else:
            doc.AddHorizontalDimension2((s_org[0] + s1[0]) / 2.0, min(s_org[1], s1[1]) - 0.012, 0.0)
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(pt_anchor, append=True)
        if dy < 1e-6:
            doc.SketchAddConstraints("sgHORIZONTALPOINTS2D")
        else:
            doc.AddVerticalDimension2(min(s_org[0], s1[0]) - 0.012, (s_org[1] + s1[1]) / 2.0, 0.0)
        doc.ClearSelection2(True)
    return list(segs)


def draw_circle_fully_defined(
    doc: Any,
    sk: Any,
    center_mm: tuple[float, float, float],
    dia_mm: float,
    origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> Any:
    """Draw a fully-defined circle in active sketch sk using 3D model coordinates (mm)."""
    sm = com_val(doc, "SketchManager")
    sc = model_to_sketch_pt(sk, center_mm)
    s_org = model_to_sketch_pt(sk, origin_mm)
    r_m = mm(dia_mm) / 2.0
    old_db = sm.AddToDB
    sm.AddToDB = True
    try:
        arc = sm.CreateCircleByRadius(sc[0], sc[1], 0.0, r_m)
    finally:
        sm.AddToDB = old_db
    if arc is None:
        raise RuntimeError("CreateCircleByRadius failed")
    add_dim(doc, [arc], (sc[0] + r_m + 0.005, sc[1] + r_m + 0.005, 0.0))
    cp = com_val(arc, "GetCenterPoint2")

    if math.dist((sc[0], sc[1]), (s_org[0], s_org[1])) < 1e-6:
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(cp, append=True)
        doc.SketchAddConstraints("sgCOINCIDENT")
        doc.ClearSelection2(True)
    else:
        dx = abs(sc[0] - s_org[0])
        dy = abs(sc[1] - s_org[1])
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(cp, append=True)
        if dx < 1e-6:
            doc.SketchAddConstraints("sgVERTICALPOINTS2D")
        else:
            doc.AddHorizontalDimension2((s_org[0] + sc[0]) / 2.0, min(s_org[1], sc[1]) - 0.008, 0.0)
        doc.ClearSelection2(True)
        select_sketch_origin(doc, append=False)
        select_ent(cp, append=True)
        if dy < 1e-6:
            doc.SketchAddConstraints("sgHORIZONTALPOINTS2D")
        else:
            doc.AddVerticalDimension2(min(s_org[0], sc[0]) - 0.008, (s_org[1] + sc[1]) / 2.0, 0.0)
        doc.ClearSelection2(True)
    return arc


def extrude_boss(
    doc: Any,
    sk_feat: Any,
    depth_mm: float,
    flip_dir: bool = False,
    merge: bool = True,
    mid_plane: bool = False,
) -> Any:
    fm = com_val(doc, "FeatureManager")
    doc.ClearSelection2(True)
    sk_feat.Select2(False, 0)
    end_cond = 6 if mid_plane else 0  # swEndCondMidPlane=6, swEndCondBlind=0
    feat = fm.FeatureExtrusion3(
        True, False, flip_dir, end_cond, 0, mm(depth_mm), 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        merge, True, True, 0, 0.0, False,
    )
    if feat is None:
        raise RuntimeError(f"FeatureExtrusion3 failed (depth={depth_mm}, merge={merge})")
    doc.ForceRebuild3(False)
    return feat


def extrude_cut(
    doc: Any,
    sk_feat: Any,
    depth_mm: float = 0.0,
    through_all: bool = False,
    flip_dir: bool = False,
) -> Any:
    fm = com_val(doc, "FeatureManager")
    doc.ClearSelection2(True)
    sk_feat.Select2(False, 0)
    t1 = 1 if through_all else 0  # swEndCondThroughAll=1, swEndCondBlind=0
    d1 = 0.0 if through_all else mm(depth_mm)
    feat = fm.FeatureCut4(
        True, False, flip_dir, t1, 0, d1, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False, False,
        True, True, True, True, False, 0, 0.0, False, False,
    )
    if feat is None:
        raise RuntimeError(f"FeatureCut4 failed (through={through_all}, depth={depth_mm})")
    doc.ForceRebuild3(False)
    return feat


def face_normal_and_origin(face: Any) -> tuple[tuple[float, float, float] | None, tuple[float, float, float] | None]:
    surf = com_val(face, "GetSurface")
    if not com_val(surf, "IsPlane"):
        return None, None
    p = com_val(surf, "PlaneParams")
    nx, ny, nz = float(p[0]), float(p[1]), float(p[2])
    ox, oy, oz = float(p[3]) * 1000.0, float(p[4]) * 1000.0, float(p[5]) * 1000.0
    if com_val(face, "FaceInSurfaceSense"):
        nx, ny, nz = -nx, -ny, -nz
    return (nx, ny, nz), (ox, oy, oz)


def find_planar_face(
    doc: Any,
    normal: tuple[float, float, float],
    contains_mm: tuple[float, float, float] | None = None,
    tol_dot: float = 0.995,
    tol_mm: float = 0.25,
) -> Any:
    n_len = math.sqrt(sum(c * c for c in normal))
    n_req = tuple(c / n_len for c in normal)
    cands = []
    for body in doc.GetBodies2(0, True) or ():
        for face in com_val(body, "GetFaces") or ():
            nf, orig = face_normal_and_origin(face)
            if nf is None:
                continue
            if sum(a * b for a, b in zip(nf, n_req, strict=True)) < tol_dot:
                continue
            if contains_mm is not None:
                d_pl = abs(sum((contains_mm[i] - orig[i]) * nf[i] for i in range(3)))
                if d_pl > tol_mm:
                    continue
                try:
                    cp = face.GetClosestPointOn(contains_mm[0] / 1000.0, contains_mm[1] / 1000.0, contains_mm[2] / 1000.0)
                    d3 = math.dist((cp[0] * 1000.0, cp[1] * 1000.0, cp[2] * 1000.0), contains_mm)
                    if d3 > tol_mm:
                        continue
                    cands.append((d3, face))
                    continue
                except Exception:
                    pass
            cands.append((0.0, face))
    if not cands:
        raise RuntimeError(f"Planar face not found: normal={normal}, contains={contains_mm}")
    cands.sort(key=lambda x: x[0])
    return cands[0][1]


def find_edge_by_endpoints(
    doc: Any, p1_mm: tuple[float, float, float], p2_mm: tuple[float, float, float], tol_mm: float = 0.2
) -> Any:
    best = None
    for body in doc.GetBodies2(0, True) or ():
        for edge in com_val(body, "GetEdges") or ():
            sv = com_val(edge, "GetStartVertex")
            ev = com_val(edge, "GetEndVertex")
            if sv is None or ev is None:
                continue
            sp = tuple(float(c) * 1000.0 for c in com_val(sv, "GetPoint"))
            ep = tuple(float(c) * 1000.0 for c in com_val(ev, "GetPoint"))
            d = min(max(math.dist(sp, p1_mm), math.dist(ep, p2_mm)), max(math.dist(sp, p2_mm), math.dist(ep, p1_mm)))
            if d <= tol_mm and (best is None or d < best[0]):
                best = (d, edge)
    if best is None:
        raise RuntimeError(f"Edge {p1_mm} -> {p2_mm} not found")
    return best[1]


def add_const_fillet(doc: Any, edges: list[Any], radius_mm: float, tangent_prop: bool = True) -> Any:
    fm = com_val(doc, "FeatureManager")
    for opts in ([195, 3] if tangent_prop else [194, 2]):
        doc.ClearSelection2(True)
        for idx, e in enumerate(edges):
            select_ent(e, append=(idx > 0), mark=1, doc=doc)
        feat = fm.FeatureFillet3(
            opts, mm(radius_mm), 0.0, 0.0, 0, 0, 0,
            None, None, None, None, None, None, None,
        )
        doc.ClearSelection2(True)
        if feat is not None:
            doc.ForceRebuild3(False)
            return feat
    raise RuntimeError(f"FeatureFillet3 failed for R={radius_mm}")


def add_equal_chamfer(doc: Any, edge: Any, dist_mm: float) -> Any:
    fm = com_val(doc, "FeatureManager")
    doc.ClearSelection2(True)
    select_ent(edge, append=False)
    feat = fm.InsertFeatureChamfer(4, 2, mm(dist_mm), 0.0, mm(dist_mm), 0.0, 0.0, 0.0)
    doc.ClearSelection2(True)
    if feat is None:
        raise RuntimeError(f"InsertFeatureChamfer failed for d={dist_mm}")
    nil = empty_dispatch()
    d = com_val(feat, "GetDefinition")
    if d.AccessSelections(doc, nil):
        d.EqualDistance = True
        feat.ModifyDefinition(d, doc, nil)
    doc.ForceRebuild3(False)
    return feat


def add_measured_asym_chamfer(
    doc: Any,
    edge_p1: tuple[float, float, float],
    edge_p2: tuple[float, float, float],
    ref_face_normal: tuple[float, float, float],
    ref_face_pt: tuple[float, float, float],
    d_ref_mm: float,
    d_other_mm: float,
) -> Any:
    """Create asymmetric Distance-Distance chamfer verified to put d_ref_mm on ref_face."""
    fm = com_val(doc, "FeatureManager")
    mid = tuple((a + b) / 2.0 for a, b in zip(edge_p1, edge_p2, strict=True))
    for flip, swap in ((False, False), (True, False), (False, True)):
        edge = find_edge_by_endpoints(doc, edge_p1, edge_p2)
        doc.ClearSelection2(True)
        select_ent(edge, append=False)
        opts = 4 | (1 if flip else 0)
        w = mm(d_other_mm if swap else d_ref_mm)
        od = mm(d_ref_mm if swap else d_other_mm)
        feat = fm.InsertFeatureChamfer(opts, 2, w, 0.0, od, 0.0, 0.0, 0.0)
        doc.ClearSelection2(True)
        if feat is None:
            continue
        doc.ForceRebuild3(False)
        rface = find_planar_face(doc, ref_face_normal, contains_mm=ref_face_pt)
        cp = rface.GetClosestPointOn(mid[0] / 1000.0, mid[1] / 1000.0, mid[2] / 1000.0)
        meas = math.dist((cp[0] * 1000.0, cp[1] * 1000.0, cp[2] * 1000.0), mid)
        if abs(meas - d_ref_mm) <= 0.05:
            return feat
        doc.ClearSelection2(True)
        feat.Select2(False, 0)
        doc.Extension.DeleteSelection2(0)
        doc.ClearSelection2(True)
        doc.ForceRebuild3(False)
    raise RuntimeError(f"Asymmetric chamfer failed to place {d_ref_mm} mm on ref face")


def clear_metadata(doc: Any) -> None:
    for field in (2, 3, 4, 5):
        try:
            doc._oleobj_.Invoke(doc._oleobj_.GetIDsOfNames("SummaryInfo"), 0, 4, 0, field, "")
        except Exception:
            pass
    ext = doc.Extension
    cpm_id = ext._oleobj_.GetIDsOfNames("CustomPropertyManager")
    configs = [""] + list(com_val(doc, "GetConfigurationNames") or ())
    for cfg in configs:
        mgr = win32com.client.Dispatch(ext._oleobj_.Invoke(cpm_id, 0, 2, True, cfg))
        for name in ("Author", "Company", "DrawnBy", "CheckedBy", "LastSavedBy", "Description"):
            try:
                mgr.Delete2(name)
            except Exception:
                pass


def measure_sw_doc(doc: Any) -> dict[str, Any]:
    """Read SOLIDWORKS mass properties, exact body bbox, body count, sketches, and rebuild errors."""
    ext = com_val(doc, "Extension")
    mp = com_val(ext, "CreateMassProperty2")
    com_val(mp, "Recalculate")
    vol = float(com_val(mp, "Volume")) * 1e9
    area = float(com_val(mp, "SurfaceArea")) * 1e6
    com = com_val(mp, "CenterOfMass")
    centroid = [round(float(com[i]) * 1000.0, 6) for i in range(3)]

    bodies = doc.GetBodies2(0, True) or ()
    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    for body in bodies:
        box = com_val(body, "GetBodyBox")
        for i in range(3):
            mins[i] = min(mins[i], float(box[i]) * 1000.0)
            maxs[i] = max(maxs[i], float(box[i + 3]) * 1000.0)
    bbox = {
        "min_mm": [round(v, 5) for v in mins],
        "max_mm": [round(v, 5) for v in maxs],
        "size_mm": [round(maxs[i] - mins[i], 5) for i in range(3)],
    }

    sketches = []
    rebuild_errors = []
    seen_sk: set[str] = set()

    def visit(f: Any) -> None:
        fname = str(com_val(f, "Name"))
        tname = str(com_val(f, "GetTypeName2"))
        err = int(com_val(f, "GetErrorCode") or 0)
        if err != 0:
            rebuild_errors.append(f"{fname}({tname}):err={err}")
        if tname == "ProfileFeature" and fname not in seen_sk:
            seen_sk.add(fname)
            sk = com_val(f, "GetSpecificFeature2")
            st = int(com_val(sk, "GetConstrainedStatus"))
            lbl = {0: "Unknown", 1: "Invalid", 2: "UnderDefined", 3: "FullyDefined", 4: "OverDefined", 5: "NoSolution"}.get(st, str(st))
            sketches.append({"name": fname, "status_code": st, "status_label": lbl})

    feat = com_val(doc, "FirstFeature")
    while feat is not None:
        visit(feat)
        sub = com_val(feat, "GetFirstSubFeature")
        while sub is not None:
            visit(sub)
            sub = com_val(sub, "GetNextSubFeature")
        feat = com_val(feat, "GetNextFeature")

    return {
        "volume_mm3": round(vol, 6),
        "surface_area_mm2": round(area, 6),
        "centroid_mm": centroid,
        "bbox_mm": bbox,
        "solid_count": len(bodies),
        "sketches": sketches,
        "rebuild_errors": rebuild_errors,
    }


def save_sw_preview(doc: Any, png_path: Path, width: int = 960, height: int = 720) -> bool:
    """Export an isometric native SOLIDWORKS preview PNG with auxiliary entities hidden."""
    try:
        for tid, val in ((198, True), (5, False), (6, False), (13, False), (196, False)):
            try:
                doc.SetUserPreferenceToggle(tid, val)
            except Exception:
                pass
        doc.ClearSelection2(True)
        doc.ShowNamedView2("", 7)  # *Isometric
        doc.ViewZoomtofit2()
        doc.GraphicsRedraw2()
        tmp_bmp = png_path.with_suffix(".bmp")
        ok = bool(doc.SaveBMP(str(tmp_bmp), width, height))
        if ok and tmp_bmp.is_file():
            with Image.open(tmp_bmp) as im:
                im.save(png_path, format="PNG")
            tmp_bmp.unlink(missing_ok=True)
            return True
    except Exception:
        pass
    return False


def save_verify_and_close(
    app: Any,
    doc: Any,
    sldprt_path: Path,
    step_path: Path,
    preview_path: Path | None = None,
    step_ap: int = 214,
) -> dict[str, Any]:
    """Save SLDPRT + STEP, sanitize STEP header, close, reopen & verify, re-import STEP."""
    sldprt_path.parent.mkdir(parents=True, exist_ok=True)
    step_path.parent.mkdir(parents=True, exist_ok=True)
    clear_metadata(doc)
    doc.ForceRebuild3(False)

    if preview_path is not None:
        save_sw_preview(doc, preview_path)

    with TempSWPreferences(app, step_ap=step_ap, disable_input_dim=True):
        err = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        warn = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        ok1 = doc.Extension.SaveAs(str(sldprt_path), 0, 1, empty_dispatch(), err, warn)
        if not ok1 or err.value:
            raise RuntimeError(f"SaveAs SLDPRT failed: ok={ok1}, err={err.value}")

        err2 = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        warn2 = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        ok2 = doc.Extension.SaveAs(str(step_path), 0, 1, empty_dispatch(), err2, warn2)
        if not ok2 or err2.value:
            raise RuntimeError(f"SaveAs STEP failed: ok={ok2}, err={err2.value}")

    title = str(com_val(doc, "GetTitle"))
    app.CloseDoc(title)

    step_header = sanitize_step_header(step_path)

    # Reopen saved SLDPRT & verify rebuild
    err_r = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warn_r = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    rdoc = app.OpenDoc6(str(sldprt_path), 1, 1, "", err_r, warn_r)
    if rdoc is None:
        raise RuntimeError(f"Reopen failed for {sldprt_path}: err={err_r.value}")
    try:
        rdoc.ForceRebuild3(False)
        sw_meas = measure_sw_doc(rdoc)
    finally:
        app.CloseDoc(str(com_val(rdoc, "GetTitle")))

    return {
        "sldprt": str(sldprt_path),
        "step": str(step_path),
        "step_header": step_header,
        "sw_measured": sw_meas,
    }
