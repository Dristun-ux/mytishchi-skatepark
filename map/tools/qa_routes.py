"""Geometric ride checks of the built scene (not a game test).

For each route (plan polyline) the riding surface is sampled every 5 cm by ray casts on the collision
meshes: vertical steps, slope, and objects inside the riding lane (0.05-1.6 m above the surface) are
reported. For rails and ledges the working height above the ground is measured along the axis.

python map/tools/qa_routes.py [map/Mytishchi.blend]  -> map/qa/routes.json, map/qa/routes.png
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]

# name: (polyline, intended steps [(x, y, tolerance m)], note[, expected lane objects [(x, y, tolerance m, what)]])
ROUTES = {
    "A_rollin_pocket_spine": ([(3.2, 20.4), (6.0, 19.7), (9.5, 19.7), (12.0, 17.7), (19.0, 17.7)], [],
                              "разгонка A с деки, карман, переезд через спайн по сечению E"),
    "funbox_B_table_Q2": ([(18.0, 9.5), (15.43, 12.07), (14.54, 12.96), (11.9, 15.6)], [(14.54, 12.96, 0.5)],
                          "фанбокс: пологая сторона B, стол, крутая сторона Q2 (труба, сход в карман)"),
    "volcano_over": ([(20.0, 12.35), (27.1, 12.35)], [], "вулкан по сечению V"),
    "volcano_around": ([(23.55 + 3.1 * math.cos(a), 12.35 + 3.1 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 73)],
                       [], "объезд вулкана по кругу r 3.1 м"),
    "L_wall_top_drop": ([(30.65, 15.5), (30.65, 8.6)], [(30.65, 9.1, 0.1)], "верх Г-стенки: понижение и дроп в конце"),
    "L_radius": ([(27.0, 22.5), (27.0, 17.0), (29.2, 12.0)], [], "поперёк радиуса L1 с площадки на дно"),
    "eurogap_centre": ([(33.9, 14.2), (33.9, 8.4)], [(33.9, 11.7, 0.1)], "центральный вылет еврогэпа (сечение C)"),
    "eurogap_left": ([(32.0, 14.2), (32.0, 8.4)], [], "левый объезд гэпа"),
    "eurogap_right": ([(35.8, 14.2), (35.8, 8.4)], [], "правый объезд гэпа"),
    "N_bank_up": ([(21.0, 24.5), (27.5, 24.5)], [], "бэнк N1-N2 на площадку L1"),
    "ridge_Q3_Q4": ([(27.0, 4.8), (27.0, -3.4)], [(27.0, -0.55, 0.3)], "Q3, гребень у F1, Q4 (сечение D)",
                    [(27.0, 2.6, 0.3, "труба коупинга Q3 над радиусом"), (27.0, 0.0, 0.3, "ограда F1 на гребне: проезд закрыт")]),
    "lower_bank_N3": ([(31.0, -6.0), (36.3, -6.0)], [], "нижний бэнк N3 на восточный выступ"),
    "N4_wallride": ([(36.2, -12.0), (36.2, -7.0)], [(36.2, -8.31, 0.06)],
                    "волрайд N4: верх почти вертикальный (крутая боковина, разметка 155)"),
    "street_R4_R5": ([(19.0, -6.2), (28.0, -6.2)], [], "полоса между R4 и R5"),
    "court_K": ([(-8.0, 3.0), (-2.0, 9.0), (6.0, 4.0)], [], "корт между фигурами K"),
    "north_strip": ([(9.8, 24.3), (21.5, 24.3)], [], "северная полоса: M2 и R1 рядом"),
}
RAILS = {"R1_Grind": (0.42, "R1"), "R2_Grind": (0.45, "R2"), "R3_Grind": (0.38, "R3"), "R4_Grind": (0.35, "R4"),
         "R5_Grind": (0.28, "R5")}
LEDGES = {"M1_Ledge": 0.50, "M2_Ledge": 0.30, "M3M4_Ledge": 0.45, "M5_Ledge": 0.45, "E1E2_Ledge": 0.45,
          "M6_Ledge": 0.45, "M7_Ledge": 0.30}
# court figures: maximum height of the top above the ground (profiles of sheets 11-14)
KMAX = {"K1_Slab": 0.32, "K2_Slab": 0.37, "K3_Slab": 0.35, "K4_Slab": 0.56}


def bvh_of(objs):
    verts, polys = [], []
    for ob in objs:
        me = ob.data
        M = ob.matrix_world
        off = len(verts)
        verts += [M @ v.co for v in me.vertices]
        polys += [[off + i for i in p.vertices] for p in me.polygons]
    return BVHTree.FromPolygons(verts, polys, all_triangles=False) if polys else None


def mode_of(ob):
    d = ob.get("sk8_object")
    if d is not None and "collision_mode" in d:
        return ("triangle_mesh", "convex_parts", "hull", "none", "water")[int(d["collision_mode"])]
    return ob.get("sk8_collision_mode", "triangle_mesh")


def densify(pts, step):
    out = [np.array(pts[0], float)]
    for a, b in zip(pts[:-1], pts[1:]):
        a, b = np.array(a, float), np.array(b, float)
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        for i in range(1, n + 1):
            out.append(a + (b - a) * i / n)
    return np.array(out)


def main(blend):
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    coll = [o for o in meshes if mode_of(o) != "none"]
    ground = [o for o in coll if o.name.endswith("_Ground")]
    others = [o for o in coll if not o.name.endswith("_Ground") and not o.name.startswith("Bounds")]
    tree_all = bvh_of(coll)
    tree_g = bvh_of(ground)
    tree_o = bvh_of(others)
    down = Vector((0, 0, -1))
    up = Vector((0, 0, 1))
    res = {"routes": {}, "rails": {}, "ledges": {}}
    profiles = {}
    for name, spec in ROUTES.items():
        pl, steps, note = spec[:3]
        expected = spec[3] if len(spec) > 3 else []
        P = densify(pl, 0.05)
        def zg(x, y):
            hit = tree_g.ray_cast(Vector((x, y, 20.0)), down)
            return hit[0].z if hit[0] is not None else float("nan")
        z = np.array([zg(x, y) for x, y in P])
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        dz = np.abs(np.diff(z))
        big = np.nonzero(dz > 0.03)[0]
        unexpected = []
        for i in big:
            # refine to 1 mm: a real vertical step keeps a jump > 15 mm over 1 mm (steeper than 86 deg)
            fine = np.linspace(0, 1, 51)
            q = P[i][None, :] + (P[i + 1] - P[i])[None, :] * fine[:, None]
            zf = np.array([zg(x, y) for x, y in q])
            jump = float(np.nanmax(np.abs(np.diff(zf)))) if len(zf) > 1 else 0.0
            if jump <= 0.015:
                continue
            q = (P[i] + P[i + 1]) / 2
            if not any(math.hypot(q[0] - a, q[1] - b) <= tol for a, b, tol in steps):
                unexpected.append({"xy": [round(float(q[0]), 2), round(float(q[1]), 2)], "dz": round(float(dz[i]), 3)})
        # lane obstacles: something of another object between 0.05 and 1.6 m above the surface
        blocked, known = [], []
        for (x, y), zz in zip(P[::4], z[::4]):
            if tree_o is None or not np.isfinite(zz):
                continue
            hit = tree_o.ray_cast(Vector((x, y, zz + 0.05)), up, 1.55)
            if hit[0] is not None:
                item = [round(float(x), 2), round(float(y), 2), round(float(hit[0].z - zz), 2)]
                if any(math.hypot(x - a, y - b) <= tol for a, b, tol, _ in expected):
                    known.append(item)
                else:
                    blocked.append(item)
        slope = np.degrees(np.arctan2(dz, np.diff(s)))
        res["routes"][name] = {"note": note, "length_m": round(float(s[-1]), 2), "z_min": round(float(np.nanmin(z)), 3),
                               "z_max": round(float(np.nanmax(z)), 3), "max_step_m": round(float(np.nanmax(dz)), 3),
                               "unexpected_steps": unexpected[:10], "lane_obstacles": blocked[:10],
                               "max_slope_deg_5cm": round(float(np.nanmax(slope)), 1),
                               "vertical_steps_allowed": [list(t) for t in steps],
                               "expected_lane_objects": [{"xy": [a, b], "what": w} for a, b, _, w in expected],
                               "expected_lane_hits": known[:10],
                               "ok": not unexpected and not blocked and bool(np.all(np.isfinite(z)))}
        profiles[name] = (s, z)
    for oname, (h, code) in RAILS.items():
        ob = bpy.data.objects.get(oname)
        if ob is None:
            res["rails"][oname] = {"error": "missing"}
            continue
        me = ob.data
        V = np.array([ob.matrix_world @ v.co for v in me.vertices])
        top, gz = [], []
        xs = np.linspace(V[:, 0].min(), V[:, 0].max(), 20) if np.ptp(V[:, 0]) > np.ptp(V[:, 1]) else None
        ys = np.linspace(V[:, 1].min(), V[:, 1].max(), 20)
        cx, cy = V[:, 0].mean(), V[:, 1].mean()
        pts = [(x, cy) for x in xs[1:-1]] if xs is not None else [(cx, y) for y in ys[1:-1]]
        tr = bvh_of([ob])
        for x, y in pts:
            ht = tr.ray_cast(Vector((x, y, 20)), down)
            hg = tree_g.ray_cast(Vector((x, y, 20)), down)
            if ht[0] is not None and hg[0] is not None:
                top.append(ht[0].z)
                gz.append(hg[0].z)
        rel = np.array(top) - np.array(gz)
        res["rails"][oname] = {"design_height": h, "measured_min": round(float(rel.min()), 3),
                               "measured_max": round(float(rel.max()), 3)}
    for oname, h in LEDGES.items():
        ob = bpy.data.objects.get(oname)
        if ob is None:
            res["ledges"][oname] = {"error": "missing"}
            continue
        V = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
        c = V[:, :2].mean(axis=0)
        tr = bvh_of([ob])
        ht = tr.ray_cast(Vector((c[0], c[1], 20)), down)
        hg = tree_g.ray_cast(Vector((c[0], c[1], 20)), down)
        res["ledges"][oname] = {"design_height": h, "measured_at_centre": round(float(ht[0].z - hg[0].z), 3)
                                if ht[0] is not None and hg[0] is not None else None}
    res["court_figures"] = {}
    for oname, h in KMAX.items():
        ob = bpy.data.objects.get(oname)
        if ob is None:
            res["court_figures"][oname] = {"error": "missing"}
            continue
        V = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
        hz = []
        for x, y, z in V[V[:, 2] > np.percentile(V[:, 2], 50)]:
            hg = tree_g.ray_cast(Vector((x, y, 20)), down)
            if hg[0] is not None:
                hz.append(z - hg[0].z)
        res["court_figures"][oname] = {"design_max_height": h, "measured_max": round(float(max(hz)), 3)}
    out = ROOT / "map" / "qa" / "routes.json"
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        n = len(profiles)
        fig, axs = plt.subplots((n + 1) // 2, 2, figsize=(14, 2.3 * ((n + 1) // 2)))
        for ax, (name, (s, z)) in zip(axs.ravel(), profiles.items()):
            ax.plot(s, z, "k-", lw=1)
            r = res["routes"][name]
            ax.set_title(f"{name}: {'OK' if r['ok'] else 'ПРОВЕРИТЬ'}", fontsize=9)
            ax.set_aspect("equal")
            ax.grid(True, lw=0.3)
        fig.tight_layout()
        fig.savefig(ROOT / "map" / "qa" / "routes.png", dpi=60)
    except ImportError:
        pass
    for name, r in res["routes"].items():
        print(f"{'OK ' if r['ok'] else 'CHK'} {name}: max step {r['max_step_m']} m, unexpected {len(r['unexpected_steps'])}, "
              f"lane obstacles {len(r['lane_obstacles'])} {r['lane_obstacles'][:2]}")
    for k, v in res["rails"].items():
        print("rail", k, v)
    for k, v in res["ledges"].items():
        print("ledge", k, v)
    for k, v in res["court_figures"].items():
        print("court figure", k, v)
    return res


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x.endswith(".blend")]
    main(Path(a[0]).resolve() if a else ROOT / "map" / "Mytishchi.blend")
