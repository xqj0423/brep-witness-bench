"""Deterministic headless 3D B-Rep preview renderer (pure OCP + NumPy + Matplotlib/PIL).

Produces crisp, shaded isometric CAD preview PNGs strictly from real STEP geometry
(never synthetic/AI images), working identically on Windows and Linux without SOLIDWORKS.
"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from brep_witness_bench.ocp_analyzer import compute_exact_bbox_mm, load_step_shape, tessellate_shape


def render_step_preview_png(
    step_path: Path | str,
    output_png: Path | str,
    title: str | None = None,
    size_px: tuple[int, int] = (960, 720),
    elev: float = 28.0,
    azim: float = -52.0,
    face_rgb: tuple[float, float, float] = (0.36, 0.56, 0.78),
) -> Path:
    """Render an isometric shaded preview image directly from a STEP B-Rep model."""
    p_step = Path(step_path)
    p_out = Path(output_png)
    p_out.parent.mkdir(parents=True, exist_ok=True)

    shape = load_step_shape(p_step)
    bbox = compute_exact_bbox_mm(shape)
    diag = math.sqrt(sum(s * s for s in bbox.size_mm))
    defl = max(0.05, diag * 0.004)
    verts, tris = tessellate_shape(shape, linear_deflection=defl, angular_deflection=0.45)

    dpi = 120
    fig = plt.figure(figsize=(size_px[0] / dpi, size_px[1] / dpi), dpi=dpi)
    fig.patch.set_facecolor("#f8fafc")
    ax = fig.add_subplot(111, projection="3d")
    ax.set_facecolor("#f8fafc")

    if len(tris) > 0:
        # Compute simple directional diffuse lighting per triangle
        v0 = verts[tris[:, 0]]
        v1 = verts[tris[:, 1]]
        v2 = verts[tris[:, 2]]
        normals = np.cross(v1 - v0, v2 - v0)
        norms = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.divide(normals, np.maximum(norms, 1e-12))

        light1 = np.array([0.45, -0.55, 0.70])
        light1 /= np.linalg.norm(light1)
        light2 = np.array([-0.60, 0.45, 0.35])
        light2 /= np.linalg.norm(light2)

        diff = np.abs(normals @ light1) * 0.65 + np.abs(normals @ light2) * 0.25 + 0.22
        diff = np.clip(diff, 0.18, 1.0)
        base = np.array(face_rgb)
        colors = np.clip(diff[:, None] * base[None, :], 0.0, 1.0)
        rgba = np.concatenate([colors, np.ones((len(colors), 1))], axis=1)

        poly = Poly3DCollection(verts[tris], facecolors=rgba, edgecolor=(0.15, 0.22, 0.32, 0.12), linewidths=0.25)
        ax.add_collection3d(poly)

    bmin = np.array(bbox.min_mm)
    bmax = np.array(bbox.max_mm)
    center = 0.5 * (bmin + bmax)
    half = max(float(np.max(bmax - bmin)) * 0.58, 1.0)
    ax.set_xlim(center[0] - half, center[0] + half)
    ax.set_ylim(center[1] - half, center[1] + half)
    ax.set_zlim(center[2] - half, center[2] + half)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_xlabel("X (mm)", fontsize=8, labelpad=4)
    ax.set_ylabel("Y (mm)", fontsize=8, labelpad=4)
    ax.set_zlabel("Z (mm)", fontsize=8, labelpad=4)
    ax.tick_params(labelsize=7)
    ax.grid(True, alpha=0.25)
    if title:
        ax.set_title(title, fontsize=10, fontweight="bold", color="#0f172a", pad=8)

    plt.tight_layout()
    fig.savefig(p_out, dpi=dpi, facecolor=fig.get_facecolor())
    plt.close(fig)
    return p_out
