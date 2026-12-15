"""Automatic checks of a saved scene, opened in a clean process.

python map/tools/qa_scene.py [map/Mytishchi.blend]   (bpy module)  -> map/qa/scene_report.json
Checks: NaN/inf vertices, degenerate triangles, ground faces facing down, open edges of the riding
surface (cracks) inside the park, duplicated coplanar collision, sk8 properties, spawn, texture paths,
counts (objects, triangles, materials, texture sizes).
"""
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def mesh_arrays(ob):
    me = ob.data
    me.calc_loop_triangles()
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    M = np.array(ob.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    tri = np.zeros(len(me.loop_triangles) * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    mi = np.zeros(len(me.loop_triangles), dtype=np.int64)
    me.loop_triangles.foreach_get("material_index", mi)
    return co, tri, mi


def mode_of(ob):
    d = ob.get("sk8_object")
    if d is not None and "collision_mode" in d:
        return ("triangle_mesh", "convex_parts", "hull", "none", "water")[int(d["collision_mode"])]
    return ob.get("sk8_collision_mode", "triangle_mesh")


def main(blend):
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    rep = {"file": str(Path(blend).relative_to(ROOT)), "blender": bpy.app.version_string, "errors": [], "warnings": []}
    objs = [o for o in bpy.context.scene.objects]
    meshes = [o for o in objs if o.type == "MESH" and not o.hide_render and not o.get("sk8_guide")]
    rep["objects_total"] = len(objs)
    rep["mesh_objects_exported"] = len(meshes)
    tris_total = 0
    coll_tris = 0
    per_obj = {}
    ground_pts = []
    ground_tris = []
    off = 0
    for ob in meshes:
        co, tri, mi = mesh_arrays(ob)
        n = len(tri)
        tris_total += n
        mode = mode_of(ob)
        if mode != "none":
            coll_tris += n
        if not np.all(np.isfinite(co)):
            rep["errors"].append(f"{ob.name}: non finite vertex coordinates")
        p = co[tri]
        cr = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        area = 0.5 * np.linalg.norm(cr, axis=1)
        deg = int(np.sum(area < 1e-9))
        if deg:
            rep["warnings"].append(f"{ob.name}: {deg} degenerate triangles (area < 1e-9 m2)")
        # corner normals facing through their own triangle (the Studio converter repairs and warns:
        # opposed_corner_normals_repaired) - twisted or non-planar polygons
        me = ob.data
        me.calc_loop_triangles()
        cn = np.zeros(len(me.loops) * 3)
        me.corner_normals.foreach_get("vector", cn)
        cn = cn.reshape(-1, 3)
        lt_loops = np.zeros(len(me.loop_triangles) * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("loops", lt_loops)
        lt_verts = np.zeros(len(me.loop_triangles) * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("vertices", lt_verts)
        lco = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", lco)
        lco = lco.reshape(-1, 3)[lt_verts.reshape(-1, 3)]
        tn = np.cross(lco[:, 1] - lco[:, 0], lco[:, 2] - lco[:, 0])
        tl = np.linalg.norm(tn, axis=1)
        okt = tl > 1e-14
        tn = tn / np.maximum(tl, 1e-14)[:, None]
        dots = np.einsum("tkj,tj->tk", cn[lt_loops.reshape(-1, 3)], tn)
        opposed = int(np.sum((dots < 0) & okt[:, None]))
        if opposed:
            rep["errors"].append(f"{ob.name}: {opposed} corner normals face through their own triangle")
        per_obj[ob.name] = {"triangles": n, "collision": mode,
                            "round_rail": bool((ob.get("sk8_object") or {}).get("round_rail", 0)),
                            "materials": [m.name for m in ob.data.materials if m]}
        if ob.name.endswith("_Ground"):
            nz = cr[:, 2] / np.maximum(2 * area, 1e-12)
            down = int(np.sum(nz < -0.2))
            if down:
                rep["errors"].append(f"{ob.name}: {down} ground faces face downwards")
            ground_pts.append(co)
            ground_tris.append(tri + off)
            off += len(co)
    rep["triangles_total"] = tris_total
    rep["collision_triangles"] = coll_tris
    rep["objects"] = per_obj
    # cracks: open edges of the whole ground (all *_Ground objects welded by position)
    if ground_pts:
        G = np.vstack(ground_pts)
        T = np.vstack(ground_tris)
        key = np.round(G, 5)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        T2 = inv.reshape(-1)[T]
        e = np.vstack([T2[:, [0, 1]], T2[:, [1, 2]], T2[:, [2, 0]]])
        e.sort(axis=1)
        ek, cnt = np.unique(e, axis=0, return_counts=True)
        open_e = ek[cnt == 1]
        over = ek[cnt > 2]
        mid = (uniq[open_e[:, 0]] + uniq[open_e[:, 1]]) / 2
        # the outer border of the ground (world box, or the outline of a cut fragment) is the only allowed
        # open boundary: group open edges into connected chains, the chain with the largest extent is the border
        parent = {}

        def find(a):
            while parent.setdefault(a, a) != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for a, b in open_e:
            ra, rb = find(int(a)), find(int(b))
            if ra != rb:
                parent[ra] = rb
        comp = np.array([find(int(a)) for a in open_e[:, 0]]) if len(open_e) else np.zeros(0, int)
        border = np.zeros(len(open_e), bool)
        if len(open_e):
            best, best_area = None, -1.0
            for r in np.unique(comp):
                pts = mid[comp == r][:, :2]
                area = float(np.prod(np.ptp(pts, axis=0)))
                if area > best_area:
                    best, best_area = r, area
            border = comp == best
        inner = open_e[~border]
        rep["ground_vertices_welded"] = int(len(uniq))
        rep["ground_open_edges_inside"] = int(len(inner))
        rep["ground_edges_shared_by_more_than_two"] = int(len(over))
        if len(inner):
            rep["errors"].append(f"ground has {len(inner)} open edges inside the world (cracks), first at "
                                 f"{np.round(uniq[inner[0, 0]], 3).tolist()}")
    # duplicated collision: identical triangles in two collision objects
    seen = {}
    dup = Counter()
    for ob in meshes:
        if mode_of(ob) == "none":
            continue
        co, tri, _ = mesh_arrays(ob)
        k = np.sort(np.round(co[tri], 4).reshape(-1, 3, 3).tolist(), axis=1) if len(tri) < 400000 else []
        for t in k:
            h = tuple(np.asarray(t).ravel())
            if h in seen and seen[h] != ob.name:
                dup[(seen[h], ob.name)] += 1
            else:
                seen[h] = ob.name
    if dup:
        rep["errors"].append(f"duplicated collision triangles: {dict(list(dup.items())[:10])}")
    # spawn and travel points
    sp = [o for o in objs if o.type == "EMPTY" and o.name.lower() == "spawn"]
    rep["spawn"] = [list(map(lambda v: round(v, 3), o.location)) for o in sp]
    if len(sp) != 1:
        rep["errors"].append(f"expected exactly one spawn, found {len(sp)}")
    rep["travel_points"] = [o.name for o in objs if o.type == "EMPTY" and o.name.startswith("TravelPoint")]
    # textures
    tex = {}
    for img in bpy.data.images:
        if img.source != "FILE":
            continue
        fp = img.filepath
        absf = bpy.path.abspath(fp)
        ok = os.path.isfile(absf)
        tex[img.name] = {"path": fp, "relative": fp.startswith("//"), "exists": ok,
                         "size": list(img.size), "bytes": os.path.getsize(absf) if ok else 0}
        if not fp.startswith("//"):
            rep["errors"].append(f"absolute texture path: {img.name}")
        if not ok:
            rep["errors"].append(f"missing texture file: {fp}")
    rep["textures"] = tex
    rep["texture_bytes"] = sum(t["bytes"] for t in tex.values())
    rep["materials"] = len([m for m in bpy.data.materials if m.users])
    rep["round_rails"] = sorted(n for n, o in per_obj.items() if o["round_rail"])
    out = ROOT / "map" / "qa" / (Path(blend).stem + "_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("mesh_objects_exported", "triangles_total", "collision_triangles",
                                          "materials", "texture_bytes", "spawn", "ground_open_edges_inside",
                                          "errors", "warnings") if k in rep}, indent=1, ensure_ascii=False))
    return rep


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x.endswith(".blend")]
    main(Path(a[0]).resolve() if a else ROOT / "map" / "Mytishchi.blend")
