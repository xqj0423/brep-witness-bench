"""Parametric rebuild stability test for SOLIDWORKS native SLDPRT models.

Answers Benchmark Question #6: "Can the model rebuild cleanly after design parameters change?"
Opens benchmark SLDPRT files in memory (never mutating benchmark files on disk), modifies
driving sketch/feature dimensions via COM, runs ForceRebuild3, verifies 0 rebuild errors,
and checks the rebuilt volume against the analytical formula for the modified parameters.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pythoncom
from win32com.client import VARIANT

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from builders.solidworks import sw_core as sw


def _list_driving_dimensions(doc: Any) -> list[tuple[str, float, Any]]:
    dims: list[tuple[str, float, Any]] = []
    feat = sw.com_val(doc, "FirstFeature")
    while feat is not None:
        for obj in [feat]:
            dd = sw.com_val(obj, "GetFirstDisplayDimension")
            while dd is not None:
                dim = dd.GetDimension2(0) if hasattr(dd, "GetDimension2") else sw.com_val(dd, "GetDimension")
                if dim is not None:
                    name = str(sw.com_val(dim, "FullName"))
                    val = float(sw.com_val(dim, "SystemValue")) * 1000.0
                    dims.append((name, round(val, 4), dim))
                dd = obj.GetNextDisplayDimension(dd)
        sub = sw.com_val(feat, "GetFirstSubFeature")
        while sub is not None:
            dd = sw.com_val(sub, "GetFirstDisplayDimension")
            while dd is not None:
                dim = sw.com_val(dd, "GetDimension")
                if dim is not None:
                    name = str(sw.com_val(dim, "FullName"))
                    val = float(sw.com_val(dim, "SystemValue")) * 1000.0
                    dims.append((name, round(val, 4), dim))
                dd = sub.GetNextDisplayDimension(dd)
            sub = sw.com_val(sub, "GetNextSubFeature")
        feat = sw.com_val(feat, "GetNextFeature")
    return dims


def test_parametric_rebuild(
    app: Any,
    sldprt_path: Path,
    target_val_mm: float,
    new_val_mm: float,
    expected_new_vol_mm3: float,
    tol_mm3: float = 1.0,
) -> dict[str, Any]:
    """Open sldprt read-only in memory, change a matching driving dimension, rebuild, and verify."""
    err = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warn = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    # Open read-only + silent (options = 3) so original file on disk is never modified
    doc = app.OpenDoc6(str(sldprt_path), 1, 3, "", err, warn)
    if doc is None:
        return {"file": str(sldprt_path), "ok": False, "error": f"OpenDoc6 failed: {err.value}"}
    try:
        orig_meas = sw.measure_sw_doc(doc)
        dims = _list_driving_dimensions(doc)
        chosen = None
        for name, val, dim_obj in dims:
            if abs(val - target_val_mm) < 1e-3:
                chosen = (name, val, dim_obj)
                break
        if chosen is None:
            return {
                "file": str(sldprt_path),
                "ok": False,
                "error": f"No driving dimension found matching {target_val_mm} mm (available={[d[:2] for d in dims]})",
            }
        name, old_val, dim_obj = chosen
        dim_obj.SystemValue = sw.mm(new_val_mm)
        doc.ForceRebuild3(False)
        new_meas = sw.measure_sw_doc(doc)
        vol_err = abs(new_meas["volume_mm3"] - expected_new_vol_mm3)
        ok = (len(new_meas["rebuild_errors"]) == 0) and (vol_err <= tol_mm3)
        return {
            "file": str(sldprt_path),
            "ok": ok,
            "dimension_modified": name,
            "old_value_mm": old_val,
            "new_value_mm": new_val_mm,
            "original_volume_mm3": orig_meas["volume_mm3"],
            "rebuilt_volume_mm3": new_meas["volume_mm3"],
            "expected_volume_mm3": round(expected_new_vol_mm3, 4),
            "volume_error_mm3": round(vol_err, 5),
            "rebuild_errors": new_meas["rebuild_errors"],
        }
    finally:
        app.CloseDoc(str(sw.com_val(doc, "GetTitle")))


def main() -> int:
    app, _ = sw.connect_solidworks(start_if_needed=True)
    bdir = PROJECT_ROOT / "benchmarks"
    cases = [
        # Change A01_rect_block height 20 -> 30 mm => V = 80*50*30 = 120,000 mm^3
        (bdir / "primitives/A01_rect_block/A01_rect_block.sldprt", 20.0, 30.0, 80.0 * 50.0 * 30.0),
        # Change B01_single_through_hole diameter 16 -> 20 mm => V = 80*60*12 - pi*10^2*12
        (bdir / "holes/B01_single_through_hole/B01_single_through_hole.sldprt", 16.0, 20.0, 80.0 * 60.0 * 12.0 - 3.141592653589793 * 100.0 * 12.0),
        # Change C01_single_edge_fillet radius 8 -> 10 mm => V = 70*50*20 - 20*10^2*(1 - pi/4)
        (bdir / "fillets/C01_single_edge_fillet/C01_single_edge_fillet.sldprt", 8.0, 10.0, 70.0 * 50.0 * 20.0 - 20.0 * 100.0 * (1.0 - 3.141592653589793 / 4.0)),
    ]
    results = []
    for path, old_v, new_v, exp_vol in cases:
        if path.is_file():
            r = test_parametric_rebuild(app, path, old_v, new_v, exp_vol)
            results.append(r)
            print(json.dumps(r, ensure_ascii=False))
    out = PROJECT_ROOT / "reports/rebuild_stability.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"cases": results, "all_passed": all(r["ok"] for r in results)}, indent=2), encoding="utf-8")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
