"""Standalone offline interactive HTML report generator with embedded 3D B-Rep viewer."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from brep_witness_bench.ocp_analyzer import export_compact_mesh_json


def _img_to_data_uri(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def generate_html_report(
    run_data: dict[str, Any],
    output_html: Path | str,
    embed_3d_meshes: bool = True,
    max_mesh_tris: int = 2400,
) -> Path:
    """Build a single self-contained offline HTML report with real previews & interactive 3D viewer."""
    out_path = Path(output_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bench_root = Path(run_data["benchmarks_dir"])

    meshes: dict[str, Any] = {}
    std_rows: list[dict[str, Any]] = []
    for r in run_data.get("standard_results", []):
        p_img = bench_root / r["preview_relpath"] if r.get("preview_relpath") else None
        p_step = bench_root / r["step_relpath"]
        mesh_key = f"std:{r['part_id']}"
        if embed_3d_meshes and p_step.is_file():
            try:
                meshes[mesh_key] = export_compact_mesh_json(p_step, max_triangles=max_mesh_tris)
            except Exception:
                pass
        std_rows.append(
            {
                **r,
                "preview_uri": _img_to_data_uri(p_img),
                "mesh_key": mesh_key if mesh_key in meshes else None,
            }
        )

    adv_rows: list[dict[str, Any]] = []
    for r in run_data.get("adversarial_results", []):
        p_img = bench_root / r["preview_relpath"] if r.get("preview_relpath") else None
        p_ref_img = bench_root / r["ref_preview_relpath"] if r.get("ref_preview_relpath") else None
        p_cand = bench_root / r["candidate_step_relpath"]
        p_ref = bench_root / r["reference_step_relpath"]
        mesh_key = f"adv:{r['case_id']}"
        ref_mesh_key = f"ref:{r['reference_step_relpath']}"
        if embed_3d_meshes:
            if p_cand.is_file():
                try:
                    meshes[mesh_key] = export_compact_mesh_json(p_cand, max_triangles=max_mesh_tris)
                except Exception:
                    pass
            if ref_mesh_key not in meshes and p_ref.is_file():
                try:
                    meshes[ref_mesh_key] = export_compact_mesh_json(p_ref, max_triangles=max_mesh_tris)
                except Exception:
                    pass
        adv_rows.append(
            {
                **r,
                "preview_uri": _img_to_data_uri(p_img),
                "ref_preview_uri": _img_to_data_uri(p_ref_img),
                "mesh_key": mesh_key if mesh_key in meshes else None,
                "ref_mesh_key": ref_mesh_key if ref_mesh_key in meshes else None,
            }
        )

    std_sum = run_data.get("standard_summary", {})
    adv_sum = run_data.get("adversarial_summary", {})
    overall = adv_sum.get("overall", {})
    by_cat = adv_sum.get("by_category", {})
    env = run_data.get("environment", {})
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def fmt(val: Any, nd: int = 3) -> str:
        if val is None:
            return "—"
        if isinstance(val, float):
            return f"{val:.{nd}f}"
        return html.escape(str(val))

    def badge(text: str) -> str:
        cls = {
            "PASS": "b-pass",
            "TP": "b-pass",
            "TN": "b-pass",
            "FAIL": "b-fail",
            "FP": "b-fail",
            "FN": "b-fail",
            "WARN": "b-warn",
            "NOT_VERIFIED": "b-nv",
        }.get(text, "b-nv")
        return f'<span class="badge {cls}">{html.escape(text)}</span>'

    # Build category metrics table rows
    cat_trs = []
    for cat, m in by_cat.items():
        cat_trs.append(
            f"<tr><td><code>{html.escape(cat)}</code></td>"
            f"<td>{m['count']}</td><td>{m['tp']}</td><td>{m['fp']}</td><td>{m['tn']}</td><td>{m['fn']}</td>"
            f"<td>{fmt(m['precision'], 3)}</td><td>{fmt(m['recall'], 3)}</td><td>{fmt(m['f1_score'], 3)}</td>"
            f"<td>{m['not_verified']}</td><td>{fmt(m['avg_elapsed_ms'], 1)} ms</td></tr>"
        )

    # Build standard benchmark table rows
    std_trs = []
    for r in std_rows:
        gt = r.get("ground_truth_summary") or {}
        insp = r.get("inspection") or {}
        th_v = gt.get("analytical_volume_mm3")
        sw_v = gt.get("sw_volume_mm3")
        ocp_v = insp.get("volume_mm3")
        delta_v = (ocp_v - th_v) if (th_v is not None and ocp_v is not None) else None
        img_html = (
            f'<img src="{r["preview_uri"]}" class="thumb" alt="{html.escape(r["part_id"])}">'
            if r.get("preview_uri")
            else '<span class="muted">No PNG</span>'
        )
        btn_3d = (
            f'<button class="btn3d" onclick="openViewer(\'{html.escape(r["mesh_key"])}\', null, \'{html.escape(r["part_id"] + " — " + r["name"])}\')">3D View</button>'
            if r.get("mesh_key")
            else ""
        )
        fail_txt = ", ".join(r.get("failed_checks") or []) or "—"
        nv_txt = ", ".join(r.get("not_verified_checks") or []) or "—"
        std_trs.append(
            f"<tr>"
            f"<td>{img_html}<br>{btn_3d}</td>"
            f"<td><strong>{html.escape(r['part_id'])}</strong><br><span class='muted'>{html.escape(r['name'])}</span></td>"
            f"<td><span class='cat-pill'>{html.escape(r['category'])}</span></td>"
            f"<td>{badge(r['verdict'])}</td>"
            f"<td>{fmt(th_v, 2)}</td><td>{fmt(sw_v, 2)}</td><td>{fmt(ocp_v, 2)}</td><td>{fmt(delta_v, 4)}</td>"
            f"<td>{insp.get('solid_count', '—')} / {len(insp.get('holes', []))}H / {len(insp.get('fillet_arcs', []))}F</td>"
            f"<td>{fmt(r['elapsed_ms'], 1)} ms</td>"
            f"<td class='small'>{html.escape(r['test_purpose'])}"
            f"{('<br><span class=err-txt>Failed: ' + html.escape(fail_txt) + '</span>') if fail_txt != '—' else ''}"
            f"{('<br><span class=nv-txt>NOT_VERIFIED: ' + html.escape(nv_txt) + '</span>') if nv_txt != '—' else ''}</td>"
            f"</tr>"
        )

    # Build adversarial & discrimination comparison rows
    adv_trs = []
    for r in adv_rows:
        img_cand = (
            f'<img src="{r["preview_uri"]}" class="thumb" alt="{html.escape(r["case_id"])}">'
            if r.get("preview_uri")
            else '<span class="muted">No PNG</span>'
        )
        btn_cmp = (
            f'<button class="btn3d" onclick="openViewer(\'{html.escape(r["mesh_key"])}\', \'{html.escape(r["ref_mesh_key"] or "")}\', \'{html.escape(r["case_id"] + " vs Reference")}\')">3D Compare</button>'
            if r.get("mesh_key")
            else ""
        )
        exp_lbl = "ERROR (Pos)" if r["expected_is_error"] else "EQUIV (Neg)"
        reasons = "; ".join(r.get("reasons") or []) or "Exact geometric match within tolerances"
        if r.get("rigid_alignment_diagnostic"):
            rad = r["rigid_alignment_diagnostic"]
            reasons += f" [Rigid-aligned check: pass={rad['aligned_pass']}, rot={rad['rotation_deg']} deg]"
        adv_trs.append(
            f"<tr>"
            f"<td>{img_cand}<br>{btn_cmp}</td>"
            f"<td><strong>{html.escape(r['case_id'])}</strong><br><span class='muted'>{html.escape(r['name'])}</span></td>"
            f"<td><code>{html.escape(r['error_category'])}</code></td>"
            f"<td>{exp_lbl}</td>"
            f"<td>{badge(r['outcome'])}</td>"
            f"<td>{fmt(r['volume_diff_mm3'], 4)}</td>"
            f"<td>{fmt(r['symmetric_diff_volume_mm3'], 3)}</td>"
            f"<td>{fmt(r['boolean_iou'], 4)}</td>"
            f"<td>{fmt(r['hausdorff_distance_mm'], 3)}</td>"
            f"<td>{fmt(r['elapsed_ms'], 1)} ms</td>"
            f"<td class='small'>{html.escape(r['description'])}<br><span class='muted'>{html.escape(reasons)}</span></td>"
            f"</tr>"
        )

    env_items = "".join(
        f"<li><strong>{html.escape(str(k))}</strong>: <code>{html.escape(str(v))}</code></li>"
        for k, v in env.items()
    )

    meshes_json = json.dumps(meshes, separators=(",", ":"))
    pass_rate_pct = f"{(std_sum.get('pass_rate') or 0) * 100:.1f}%" if std_sum.get("total") else "N/A"
    f1_str = fmt(overall.get("f1_score"), 4)
    prec_str = fmt(overall.get("precision"), 4)
    rec_str = fmt(overall.get("recall"), 4)

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BRep Witness Benchmark — Verification Report</title>
<style>
  :root {{
    --bg: #f8fafc; --card: #ffffff; --ink: #0f172a; --muted: #475569;
    --border: #e2e8f0; --accent: #1d4ed8; --pass: #15803d; --pass-bg: #dcfce7;
    --fail: #b91c1c; --fail-bg: #fee2e2; --warn: #b45309; --warn-bg: #fef3c7;
    --nv: #475569; --nv-bg: #e2e8f0;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }}
  header {{ background: linear-gradient(135deg, #0f172a 0%, #1e3a5f 100%); color: #fff; padding: 28px 36px; }}
  header h1 {{ margin: 0 0 6px; font-size: 26px; letter-spacing: -0.02em; }}
  header p {{ margin: 0; color: #cbd5e1; font-size: 14px; }}
  main {{ max-width: 1440px; margin: 24px auto; padding: 0 24px 60px; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin-bottom: 24px; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px 20px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }}
  .kpi .label {{ font-size: 12px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }}
  .kpi .val {{ font-size: 28px; font-weight: 700; margin-top: 4px; color: var(--ink); }}
  .kpi .sub {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  section {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 20px 24px; margin-bottom: 24px; }}
  section h2 {{ margin: 0 0 14px; font-size: 18px; border-bottom: 1px solid var(--border); padding-bottom: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 600; color: #334155; position: sticky; top: 0; }}
  tr:hover td {{ background: #f8fafc; }}
  .badge {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
  .b-pass {{ background: var(--pass-bg); color: var(--pass); }}
  .b-fail {{ background: var(--fail-bg); color: var(--fail); }}
  .b-warn {{ background: var(--warn-bg); color: var(--warn); }}
  .b-nv {{ background: var(--nv-bg); color: var(--nv); }}
  .cat-pill {{ background: #eff6ff; color: #1d4ed8; padding: 2px 8px; border-radius: 6px; font-size: 11px; font-weight: 600; }}
  .thumb {{ width: 116px; height: 87px; object-fit: contain; border: 1px solid var(--border); border-radius: 6px; background: #fff; }}
  .btn3d {{ margin-top: 4px; padding: 4px 10px; border: 1px solid var(--accent); background: #eff6ff; color: var(--accent); border-radius: 6px; cursor: pointer; font-size: 11px; font-weight: 600; }}
  .btn3d:hover {{ background: var(--accent); color: #fff; }}
  .muted {{ color: var(--muted); font-size: 12px; }}
  .small {{ font-size: 12px; max-width: 340px; }}
  .err-txt {{ color: var(--fail); font-weight: 600; }}
  .nv-txt {{ color: var(--warn); font-weight: 600; }}
  .env-list {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 6px 20px; list-style: none; padding: 0; margin: 0; font-size: 13px; }}
  .modal-backdrop {{ display: none; position: fixed; inset: 0; background: rgba(15,23,42,.72); z-index: 1000; align-items: center; justify-content: center; }}
  .modal {{ background: #fff; border-radius: 12px; width: min(920px, 94vw); padding: 18px 20px; box-shadow: 0 20px 60px rgba(0,0,0,.35); }}
  .modal-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
  .modal-head h3 {{ margin: 0; font-size: 16px; }}
  .close-btn {{ border: none; background: #e2e8f0; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-weight: 600; }}
  .viewer-wrap {{ display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }}
  #canvas3d {{ width: 100%; height: 480px; background: #0f172a; border-radius: 8px; cursor: grab; display: block; }}
  #canvas3d:active {{ cursor: grabbing; }}
  .viewer-legend {{ font-size: 12px; color: var(--muted); margin-top: 8px; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; }}
</style>
</head>
<body>
<header>
  <h1>BRep Witness Benchmark — Independent Verification Report</h1>
  <p>Suite: <strong>{html.escape(run_data.get('suite', 'all'))}</strong> &nbsp;|&nbsp; Engine: Open CASCADE (OCP) Independent B-Rep Validator &nbsp;|&nbsp; Generated: {generated_at} &nbsp;|&nbsp; Total Runtime: {fmt(run_data.get('total_elapsed_ms'), 1)} ms</p>
</header>

<main>
  <div class="kpi-grid">
    <div class="kpi">
      <div class="label">Standard Benchmark Pass Rate</div>
      <div class="val">{pass_rate_pct}</div>
      <div class="sub">{std_sum.get('pass', 0)} PASS / {std_sum.get('fail', 0)} FAIL / {std_sum.get('not_verified', 0)} NOT_VERIFIED ({std_sum.get('total', 0)} parts)</div>
    </div>
    <div class="kpi">
      <div class="label">Adversarial Detection F1</div>
      <div class="val">{f1_str}</div>
      <div class="sub">Precision: {prec_str} &nbsp;|&nbsp; Recall: {rec_str}</div>
    </div>
    <div class="kpi">
      <div class="label">Confusion Matrix (Error = Positive)</div>
      <div class="val">TP:{overall.get('tp', 0)} / TN:{overall.get('tn', 0)}</div>
      <div class="sub">FP:{overall.get('fp', 0)} &nbsp;|&nbsp; FN:{overall.get('fn', 0)} &nbsp;|&nbsp; NV:{overall.get('not_verified', 0)}</div>
    </div>
    <div class="kpi">
      <div class="label">Mean Verification Latency</div>
      <div class="val">{fmt(std_sum.get('avg_elapsed_ms'), 1)} ms</div>
      <div class="sub">Compare avg: {fmt(overall.get('avg_elapsed_ms'), 1)} ms / pair</div>
    </div>
  </div>

  <section>
    <h2>1. Adversarial &amp; Geometry Discrimination Metrics by Error Category</h2>
    <p class="muted">Strict definition: Controlled Error Model = <strong>Positive</strong>; Geometrically Equivalent Model = <strong>Negative</strong>. Default coordinate mode = <strong>STRICT</strong> (zero automatic alignment).</p>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Error Category</th><th>N</th><th>TP</th><th>FP</th><th>TN</th><th>FN</th>
            <th>Precision</th><th>Recall</th><th>F1-Score</th><th>NOT_VERIFIED</th><th>Avg Time</th>
          </tr>
        </thead>
        <tbody>{''.join(cat_trs) or '<tr><td colspan="11" class="muted">No adversarial cases executed in this suite.</td></tr>'}</tbody>
      </table>
    </div>
  </section>

  <section>
    <h2>2. Controlled Error Models &amp; Equivalent Models (Strict STEP-to-STEP Comparison)</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Preview / 3D</th><th>Case</th><th>Category</th><th>Ground Truth</th><th>Outcome</th>
            <th>|&Delta;Vol| (mm&sup3;)</th><th>SymDiff (mm&sup3;)</th><th>Bool IoU</th><th>Hausdorff (mm)</th><th>Time</th><th>Details &amp; Diagnostic</th>
          </tr>
        </thead>
        <tbody>{''.join(adv_trs) or '<tr><td colspan="11" class="muted">No adversarial cases executed in this suite.</td></tr>'}</tbody>
      </table>
    </div>
  </section>

  <section>
    <h2>3. Standard Parametric Benchmark Suite (Theory vs SOLIDWORKS vs Independent OCP)</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Preview / 3D</th><th>Part</th><th>Category</th><th>Verdict</th>
            <th>Theory Vol (mm&sup3;)</th><th>SW Vol (mm&sup3;)</th><th>OCP Vol (mm&sup3;)</th><th>OCP&minus;Theory</th>
            <th>Solids / Holes / Fillets</th><th>Time</th><th>Test Purpose &amp; Status</th>
          </tr>
        </thead>
        <tbody>{''.join(std_trs) or '<tr><td colspan="11" class="muted">No standard benchmark parts executed in this suite.</td></tr>'}</tbody>
      </table>
    </div>
  </section>

  <section>
    <h2>4. Reproducible Environment, Provenance &amp; Licensing</h2>
    <ul class="env-list">{env_items}</ul>
    <p class="muted" style="margin-top:12px;">
      <strong>Project:</strong> BRep Witness Benchmark (<code>brep-witness-bench v{html.escape(str(env.get('bwb_version', '0.1.0')))}</code>) &nbsp;|&nbsp;
      <strong>Embedded HTML/JS Viewer Code License:</strong> Apache-2.0 &nbsp;|&nbsp;
      <strong>Embedded Benchmark Previews, Meshes &amp; Verification Data License:</strong> CC-BY-4.0 &nbsp;|&nbsp;
      <strong>Source:</strong> Neutral STEP B-Rep geometry evaluated offline via Open CASCADE (OCP).
    </p>
  </section>
</main>

<div class="modal-backdrop" id="modal3d" onclick="if(event.target===this) closeViewer()">
  <div class="modal">
    <div class="modal-head">
      <h3 id="modalTitle">Interactive 3D B-Rep Viewer</h3>
      <div>
        <button class="close-btn" onclick="resetCamera()">Reset View</button>
        <button class="close-btn" onclick="closeViewer()">Close</button>
      </div>
    </div>
    <canvas id="canvas3d" width="880" height="480"></canvas>
    <div class="viewer-legend">
      <span>Drag to rotate &nbsp;|&nbsp; Mouse wheel to zoom &nbsp;|&nbsp; Rendered strictly from embedded Open CASCADE STEP triangulation (100% offline)</span>
      <span id="legendOverlay"></span>
    </div>
  </div>
</div>

<script>
const MESHES = {meshes_json};
let activeMesh = null;
let overlayMesh = null;
let rotX = -0.55, rotY = 0.65, zoom = 1.0;
let dragging = false, lastX = 0, lastY = 0;

const canvas = document.getElementById('canvas3d');
const ctx = canvas.getContext('2d');

function openViewer(meshKey, refKey, title) {{
  activeMesh = MESHES[meshKey] || null;
  overlayMesh = (refKey && MESHES[refKey]) ? MESHES[refKey] : null;
  document.getElementById('modalTitle').textContent = title;
  document.getElementById('legendOverlay').innerHTML = overlayMesh
    ? '<span style="color:#60a5fa">&#9632; Candidate Model</span> &nbsp; <span style="color:#f87171">&#9633; Reference Overlay (Wireframe)</span>'
    : '<span style="color:#60a5fa">&#9632; Solid B-Rep Mesh</span>';
  resetCamera();
  document.getElementById('modal3d').style.display = 'flex';
}}

function closeViewer() {{
  document.getElementById('modal3d').style.display = 'none';
}}

function resetCamera() {{
  rotX = -0.55; rotY = 0.65; zoom = 1.0;
  drawScene();
}}

canvas.addEventListener('mousedown', e => {{ dragging = true; lastX = e.clientX; lastY = e.clientY; }});
window.addEventListener('mouseup', () => {{ dragging = false; }});
window.addEventListener('mousemove', e => {{
  if (!dragging) return;
  rotY += (e.clientX - lastX) * 0.01;
  rotX += (e.clientY - lastY) * 0.01;
  lastX = e.clientX; lastY = e.clientY;
  drawScene();
}});
canvas.addEventListener('wheel', e => {{
  e.preventDefault();
  zoom *= (e.deltaY > 0) ? 0.9 : 1.11;
  zoom = Math.max(0.25, Math.min(5.0, zoom));
  drawScene();
}}, {{ passive: false }});

function projectVerts(verts, center, scale) {{
  const cx = Math.cos(rotX), sx = Math.sin(rotX);
  const cy = Math.cos(rotY), sy = Math.sin(rotY);
  const W = canvas.width, H = canvas.height;
  return verts.map(v => {{
    let x = (v[0] - center[0]) * scale;
    let y = (v[1] - center[1]) * scale;
    let z = (v[2] - center[2]) * scale;
    // Rotate around Y then X
    let x1 = x * cy + z * sy;
    let z1 = -x * sy + z * cy;
    let y2 = y * cx - z1 * sx;
    let z2 = y * sx + z1 * cx;
    const persp = 4.2 / (4.2 - z2 * 0.35);
    return [W * 0.5 + x1 * persp * zoom * 165, H * 0.5 - y2 * persp * zoom * 165, z2, x1, y2, z2];
  }});
}}

function drawScene() {{
  ctx.fillStyle = '#0f172a';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (!activeMesh || !activeMesh.verts.length) return;

  const bmin = activeMesh.bbox_min.slice(), bmax = activeMesh.bbox_max.slice();
  if (overlayMesh) {{
    for (let i = 0; i < 3; i++) {{
      bmin[i] = Math.min(bmin[i], overlayMesh.bbox_min[i]);
      bmax[i] = Math.max(bmax[i], overlayMesh.bbox_max[i]);
    }}
  }}
  const center = [(bmin[0]+bmax[0])/2, (bmin[1]+bmax[1])/2, (bmin[2]+bmax[2])/2];
  const span = Math.max(bmax[0]-bmin[0], bmax[1]-bmin[1], bmax[2]-bmin[2], 1.0);
  const scale = 1.7 / span;

  const pv = projectVerts(activeMesh.verts, center, scale);
  const tris = activeMesh.tris.map(t => {{
    const a = pv[t[0]], b = pv[t[1]], c = pv[t[2]];
    const zAvg = (a[2] + b[2] + c[2]) / 3;
    const ux = b[3]-a[3], uy = b[4]-a[4], uz = b[5]-a[5];
    const vx = c[3]-a[3], vy = c[4]-a[4], vz = c[5]-a[5];
    let nx = uy*vz - uz*vy, ny = uz*vx - ux*vz, nz = ux*vy - uy*vx;
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    const light = Math.abs(nx*0.35 + ny*0.55 + nz*0.75);
    return {{ a, b, c, zAvg, light }};
  }});
  tris.sort((p, q) => p.zAvg - q.zAvg);

  for (const t of tris) {{
    const shade = 0.25 + 0.75 * t.light;
    const r = Math.round(72 * shade), g = Math.round(145 * shade), b = Math.round(235 * shade);
    ctx.beginPath();
    ctx.moveTo(t.a[0], t.a[1]);
    ctx.lineTo(t.b[0], t.b[1]);
    ctx.lineTo(t.c[0], t.c[1]);
    ctx.closePath();
    ctx.fillStyle = `rgb(${{r}},${{g}},${{b}})`;
    ctx.fill();
    ctx.strokeStyle = 'rgba(15,23,42,0.22)';
    ctx.lineWidth = 0.45;
    ctx.stroke();
  }}

  if (overlayMesh && overlayMesh.verts.length) {{
    const rv = projectVerts(overlayMesh.verts, center, scale);
    ctx.strokeStyle = 'rgba(248,113,113,0.45)';
    ctx.lineWidth = 0.7;
    ctx.beginPath();
    for (const t of overlayMesh.tris) {{
      const a = rv[t[0]], b = rv[t[1]], c = rv[t[2]];
      ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.lineTo(c[0], c[1]); ctx.lineTo(a[0], a[1]);
    }}
    ctx.stroke();
  }}
}}
</script>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return out_path
