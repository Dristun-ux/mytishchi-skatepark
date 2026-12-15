"""Intermediate cross-sections of every transition (A-001): every 0.15 m along each chain.

For each cut the built mesh is sampled by vertical rays at 41 points from the top line to the toe and
compared with the full terrain model (face rules, as build_mesh evaluates them). Reports per chain:
  * max distance mesh - model normal to the surface (mesh discretisation error),
  * profile reversals: the mesh rising again towards the toe by more than 5 mm (a groove),
  * max change of slope between neighbouring cuts at the same depth (a twist or fold along the line).

    python map/tools/qa_strips.py   -> map/qa/strips.json
"""
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

MAP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MAP / "generator"))
import shapely  # noqa: E402
from terrain import Model, build_faces, make_face_rules  # noqa: E402

bpy.ops.wm.open_mainfile(filepath=str(MAP / "Mytishchi.blend"))
dg = bpy.context.evaluated_depsgraph_get()
trees = []
for ob in bpy.data.objects:
    if ob.type == "MESH" and ob.name.endswith("_Ground"):
        me = ob.evaluated_get(dg).to_mesh()
        co = [ob.matrix_world @ v.co for v in me.vertices]
        me.calc_loop_triangles()
        trees.append(BVHTree.FromPolygons(co, [t.vertices[:] for t in me.loop_triangles]))


def mesh_z(x, y):
    best = None
    for t in trees:
        hit = t.ray_cast(Vector((x, y, 20.0)), Vector((0, 0, -1)), 40.0)
        if hit[0] is not None and (best is None or hit[0].z > best):
            best = hit[0].z
    return np.nan if best is None else best


m = Model()
polys, _ = build_faces(m)
rules = make_face_rules(m, polys)


def model_z(P):
    """Height from the full terrain model (face rules), as build_mesh evaluates it."""
    z = np.full(len(P), np.nan)
    for k, pg in polys.items():
        inside = shapely.contains_xy(pg, P[:, 0], P[:, 1]) & np.isnan(z)
        if inside.any():
            z[inside] = rules[k].eval(P[inside])
    return z


report = {}
W = np.linspace(0.0, 1.0, 41)[1:-1]          # skip the top line and the toe themselves
for name in ("W", "E", "Lw", "Ebank", "kicker", "back", "C1", "Q4", "N4"):
    ch = m.__dict__[name]
    t = ch.Lt
    cuts = np.arange(0.075, t[-1] - 0.07, 0.15)       # end rays are cut walls: start inside
    dev, rev, slopes, worst, revs = [], 0, [], [], []
    rows = []
    for tc in cuts:
        i = min(np.searchsorted(t, tc, side="right") - 1, len(t) - 2)
        f = (tc - t[i]) / max(t[i + 1] - t[i], 1e-9)
        a = ch.LA[i] * (1 - f) + ch.LA[i + 1] * f
        b = ch.LB[i] * (1 - f) + ch.LB[i + 1] * f
        P = a[None, :] + (b - a)[None, :] * W[:, None]
        zmod = ch.eval(P)
        zfull = model_z(P)
        zm = np.array([mesh_z(x, y) for x, y in P])
        ok = np.isfinite(zfull) & np.isfinite(zm)
        D = float(np.linalg.norm(b - a))
        g = np.abs(np.gradient(np.where(np.isfinite(zfull), zfull, 0.0), W * D))
        if ok.sum() >= 3:
            dd = np.abs(zm[ok] - zfull[ok]) / np.sqrt(1 + g[ok] ** 2)     # distance normal to the surface
            dev.append(float(np.max(dd)))
            j = int(np.argmax(dd))
            if dd[j] > 0.03:
                worst.append((round(float(dd[j]), 3), *np.round(P[ok][j], 2)))
        own = ok & np.isfinite(zmod) & (np.abs(zfull - zmod) < 1e-6)   # this transition is the visible surface
        if own.sum() >= 3:
            dz = np.diff(zm[own])
            for j in np.nonzero(dz > 0.005)[0]:
                rev += 1
                revs.append((round(float(dz[j]), 3), *np.round(P[own][j + 1], 2)))
        rows.append(np.gradient(zmod, W * D) if np.all(np.isfinite(zmod)) else None)
    for r0, r1 in zip(rows[:-1], rows[1:]):
        if r0 is not None and r1 is not None:
            slopes.append(float(np.max(np.abs(np.degrees(np.arctan(r1)) - np.degrees(np.arctan(r0))))))
    report[name] = {
        "cuts": int(len(cuts)),
        "mesh_vs_model_max_m": round(max(dev), 4) if dev else None,
        "mesh_vs_model_p95_m": round(float(np.percentile(dev, 95)), 4) if dev else None,
        "profile_reversals": rev,
        "slope_change_between_cuts_max_deg": round(max(slopes), 2) if slopes else None,
        "slope_change_between_cuts_p95_deg": round(float(np.percentile(slopes, 95)), 2) if slopes else None,
        "worst_dev_over_3cm": sorted(worst, reverse=True)[:6],
        "reversals_at": sorted(revs, reverse=True)[:6],
    }
    print(name, report[name])
(MAP / "qa" / "strips.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
