"""Build the Blender scene of the Mytishchi skatepark for ReSkate (skate.) from the plan data.

Run with Blender 4.2+ (tested with Blender 5.3.1 / bpy 5.3.1):
    blender --background --factory-startup --python map/generator/build_scene.py -- [--out map/Mytishchi.blend]
or with the bpy module:  python map/generator/build_scene.py [--out ...]

The result is reproducible: same inputs (drawings/current/*.csv, map/parameters.json) give the same scene.
Manual additions belong in map/manual/*.blend (linked by name, never overwritten by this script).

Scene conventions read by the ReSkate Studio converter (studio_map_import.py 2.11+):
  * Empty named exactly "spawn": start position, facing its local +Y.
  * Empties "TravelPoint.*": extra travel points (bus_stop_name, bus_stop_shelter).
  * obj["sk8_object"] = {collision_mode, round_rail}; mat["sk8_material"] = {collision_material, invisible}.
  * Objects with sk8_guide = 1 or hide_render are not exported.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
import shapely  # noqa: E402
from shapely.geometry import LineString, Point, Polygon  # noqa: E402

import textures  # noqa: E402
import uvmap  # noqa: E402
from plan import Params, load_xy  # noqa: E402
from terrain import build_mesh, densify  # noqa: E402

# ------------------------------------------------------------------------------------------------
# collision surfaces (packed ids of the game's material table, see map/REFERENCES.md)
COLL = {"concrete": 96, "asphalt": 160, "metal": 352, "grass": 608, "metal_rail": 2976,
        "concrete_rough": 3168, "earth": 3488, "wood": 4000, "default": 32}
COLLISION_MODE_IDS = ("triangle_mesh", "convex_parts", "hull", "none", "water")

# material name -> (texture, metres per texture tile, roughness, metallic, collision surface, invisible)
MATS = {
    "concrete":        ("concrete.png", 3.0, 0.85, 0.0, "concrete", False),
    "concrete_street": ("concrete_street.png", 3.0, 0.9, 0.0, "concrete", False),
    "concrete_dark":   ("concrete_dark.png", 2.0, 0.9, 0.0, "concrete", False),
    "wall":            ("wall.png", 3.0, 0.9, 0.0, "concrete", False),
    "court":           ("court.png", None, 0.8, 0.0, "asphalt", False),
    "asphalt":         ("asphalt.png", 2.0, 0.9, 0.0, "asphalt", False),
    "path":            ("tiles.png", 2.0, 0.85, 0.0, "concrete_rough", False),
    "grass":           ("grass.png", 4.0, 1.0, 0.0, "grass", False),
    "soil":            ("soil.png", 2.0, 1.0, 0.0, "earth", False),
    "wood":            ("wood.png", 1.0, 0.7, 0.0, "wood", False),
    # copings: dark steel, polished bare on top by grinds (friend's photos 037, 058, 063, 072); rails: orange-red
    # paint worn to bare steel on top (photos 092, 114); the FK-Ramps opening photos had orange copings
    "coping_steel":    ("metal_coping.png", 1.0, 0.45, 0.9, "metal_rail", False),
    "rail_orange":     ("metal_rail.png", 1.0, 0.5, 0.4, "metal_rail", False),
    "steel_yellow":    ("metal_yellow.png", 1.0, 0.45, 0.5, "metal", False),
    "ledge_black":     ("paint_black.png", 1.0, 0.6, 0.0, "concrete", False),
    "metal_dark":      ("metal_dark.png", 1.0, 0.5, 0.7, "metal", False),
    "metal_galv":      ("metal_galv.png", 1.0, 0.4, 0.8, "metal", False),
    "bark":            ("bark.png", 1.0, 1.0, 0.0, "wood", False),
    "leaves":          ("leaves.png", 2.0, 1.0, 0.0, "default", False),
    "leaves_birch":    ("leaves_birch.png", 1.0, 0.8, 0.0, "default", False),
    "spruce_branch":   ("spruce_branch.png", 1.0, 0.85, 0.0, "default", False),
    "bark_birch":      ("bark_birch.png", 1.0, 0.8, 0.0, "wood", False),
    "board_blue":      ("board_blue.png", 1.0, 0.5, 0.0, "metal", False),
    "white":           ("white.png", 1.0, 0.5, 0.0, "metal", False),
    "invisible":       ("white.png", 1.0, 1.0, 0.0, "concrete", True),
}

TEX_DIR = ROOT / "map" / "textures"
FOLIAGE = {"leaves_birch", "spruce_branch"}        # alpha-tested cards, Studio foliage shader
NORMAL_STRENGTH = {"concrete": 0.6, "concrete_street": 0.8, "wall": 1.0, "asphalt": 1.0, "path": 1.0,
                   "wood": 1.0, "coping_steel": 0.5, "rail_orange": 0.5, "court": 0.5}


# ------------------------------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 1.0
    sc.render.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in [e.identifier for e in
                                                               bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else sc.render.engine
    return sc


_collections = {}


def coll(name, parent=None):
    if name in _collections:
        return _collections[name]
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    _collections[name] = c
    return c


_materials = {}


def material(name):
    if name in _materials:
        return _materials[name]
    tex, scale, rough, metal, surf, invisible = MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    img_path = TEX_DIR / tex
    img = bpy.data.images.get(tex) or bpy.data.images.load(str(img_path), check_existing=True)
    img.filepath = "//textures/" + tex          # relative to map/Mytishchi.blend
    node = nt.nodes.new("ShaderNodeTexImage")
    node.image = img
    node.location = (-400, 200)
    nt.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    # micro relief and roughness (textures.py writes <stem>_n.png, <stem>_r.png); same UV as the colour,
    # no mapping node, so the Studio converter takes them as they are
    stem = tex[:-4]
    for suffix, sock in (("_r", "Roughness"), ("_n", "Normal")):
        fp = TEX_DIR / f"{stem}{suffix}.png"
        if not fp.exists():
            continue
        im = bpy.data.images.get(fp.name) or bpy.data.images.load(str(fp), check_existing=True)
        im.filepath = "//textures/" + fp.name
        im.colorspace_settings.name = "Non-Color"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = im
        tn.location = (-400, -150 if suffix == "_r" else -450)
        if suffix == "_r":
            nt.links.new(tn.outputs["Color"], bsdf.inputs["Roughness"])
        else:
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.location = (-150, -450)
            nm.inputs["Strength"].default_value = NORMAL_STRENGTH.get(name, 1.0)
            nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    m["sk8_material"] = {"collision_material": COLL[surf], "invisible": 1 if invisible else 0}
    if name in FOLIAGE:
        nt.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])
        # domain 2 = foliage, alpha 2 = cutout (mask), as in the exporter's enums
        m["sk8_material"] = {"collision_material": COLL[surf], "invisible": 0, "domain": 2, "alpha": 2,
                             "alpha_cutoff": 0.5, "double_sided": 1, "cast_shadows": 1}
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "DITHERED"
        m.use_backface_culling = False
    m["mt_tile_m"] = scale if scale else 0.0
    if invisible:
        m.diffuse_color = (1, 0, 1, 0.2)
    _materials[name] = m
    return m


def set_sk8(obj, mode="triangle_mesh", round_rail=False, hide_pause=False):
    d = {"collision_mode": COLLISION_MODE_IDS.index(mode)}
    if round_rail:
        d["round_rail"] = 1
    if hide_pause:
        d["hide_from_pause_map"] = 1
    obj["sk8_object"] = d
    obj["sk8_collision_mode"] = mode
    if mode == "none":
        obj["sk8_no_collision"] = 1


def box_uv(co, normals, scale):
    """Per-loop UV by box projection (co: (L,3) loop positions, normals: (L,3))."""
    n = np.abs(normals)
    u = np.where(n[:, 2] >= np.maximum(n[:, 0], n[:, 1]), co[:, 0],
                 np.where(n[:, 0] >= n[:, 1], co[:, 1], co[:, 0]))
    v = np.where(n[:, 2] >= np.maximum(n[:, 0], n[:, 1]), co[:, 1], co[:, 2])
    return np.column_stack([u, v]) / scale


def make_mesh(name, verts, faces, mat_names, face_mat=None, collection=None, uv=None,
              mode="triangle_mesh", round_rail=False, smooth_angle=None, hide_pause=False, uv_scale=None):
    verts = np.asarray(verts, dtype=np.float64)
    faces = [tuple(int(i) for i in f) for f in faces]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts.tolist(), [], faces)
    for mn in mat_names:
        me.materials.append(material(mn))
    if face_mat is not None:
        me.polygons.foreach_set("material_index", np.asarray(face_mat, dtype=np.int32))
    me.validate(clean_customdata=False)
    me.update()
    # UVs
    uvl = me.uv_layers.new(name="UVMap")
    nl = len(me.loops)
    if uv is not None and len(uv) == nl:
        uvs = np.asarray(uv, dtype=np.float64)
    else:
        vidx = np.zeros(nl, dtype=np.int64)
        me.loops.foreach_get("vertex_index", vidx)
        co = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)[vidx]
        pn = np.zeros(len(me.polygons) * 3)
        me.polygons.foreach_get("normal", pn)
        pn = pn.reshape(-1, 3)
        lt = np.zeros(len(me.polygons), dtype=np.int64)
        me.polygons.foreach_get("loop_total", lt)
        pm = np.zeros(len(me.polygons), dtype=np.int64)
        me.polygons.foreach_get("material_index", pm)
        ln = np.repeat(pn, lt, axis=0)
        lm = np.repeat(pm, lt)
        scales = np.array([MATS[mn][1] or 1.0 for mn in mat_names])
        uvs = box_uv(co, ln, scales[lm][:, None])
    uvl.data.foreach_set("uv", uvs.ravel())
    if smooth_angle is not None:
        me.shade_smooth()
        if hasattr(me, "set_sharp_from_angle"):
            me.set_sharp_from_angle(angle=math.radians(smooth_angle))
    ob = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(ob)
    set_sk8(ob, mode, round_rail, hide_pause)
    return ob


def empty(name, loc, rot_z=0.0, collection=None, size=0.5):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "SINGLE_ARROW"
    ob.empty_display_size = size
    ob.location = loc
    ob.rotation_euler = (0, 0, rot_z)
    (collection or bpy.context.scene.collection).objects.link(ob)
    return ob


# ------------------------------------------------------------------------------------------------
# primitive generators (numpy) ------------------------------------------------------------------
def tube(path, radius, sides=16, cap=True, return_uv=False, tile=1.0):
    """Tube along a 3D polyline (parallel transport frames). Returns verts, faces (and with return_uv the
    per-loop UVs: u = length along the path / tile, v = angle / 2 pi; v = 0.25 is the top of a level tube)."""
    P = np.asarray(path, float)
    keep = np.concatenate([[True], np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-6])
    P = P[keep]
    n = len(P)
    T = np.zeros_like(P)
    T[1:-1] = P[2:] - P[:-2]
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    ref = np.array([0, 0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0, 0])
    N = np.cross(ref, T[0])
    N /= np.linalg.norm(N)
    frames = []
    for i in range(n):
        if i > 0:
            N = N - np.dot(N, T[i]) * T[i]
            N /= np.linalg.norm(N)
        B = np.cross(T[i], N)
        frames.append((N, B))
    verts = []
    for i in range(n):
        Nn, B = frames[i]
        for k in range(sides):
            a = 2 * math.pi * k / sides
            verts.append(P[i] + radius * (math.cos(a) * Nn + math.sin(a) * B))
    faces = []
    for i in range(n - 1):
        for k in range(sides):
            a = i * sides + k
            b = i * sides + (k + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    if cap:
        c0 = len(verts)
        verts.append(P[0])
        c1 = len(verts)
        verts.append(P[-1])
        for k in range(sides):
            faces.append((c0, (k + 1) % sides, k))
            faces.append((c1, (n - 1) * sides + k, (n - 1) * sides + (k + 1) % sides))
    if not return_uv:
        return np.array(verts), faces
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]) / tile
    uv = []
    for i in range(n - 1):
        for k in range(sides):
            v0, v1 = k / sides, (k + 1) / sides
            uv += [(s[i], v0), (s[i], v1), (s[i + 1], v1), (s[i + 1], v0)]
    if cap:
        for k in range(2 * sides):
            uv += [(0.0, 0.75), (0.0, 0.75), (0.0, 0.75)]     # end caps: the side (unworn) colour
    return np.array(verts), faces, np.array(uv)


def prism(poly_xy, z0, z1):
    """Closed vertical prism over a convex/concave polygon (z0, z1 may be arrays per vertex)."""
    import triangle as tr
    P = np.asarray(poly_xy, float)
    if np.allclose(P[0], P[-1]):
        P = P[:-1]
    n = len(P)
    z0 = np.broadcast_to(np.asarray(z0, float), (n,))
    z1 = np.broadcast_to(np.asarray(z1, float), (n,))
    seg = np.column_stack([np.arange(n), (np.arange(n) + 1) % n])
    T = tr.triangulate({"vertices": P, "segments": seg}, "pQ")
    tv = T["vertices"]
    if len(tv) != n:
        raise ValueError("prism: polygon needed Steiner points")
    tris = T["triangles"]
    verts = np.vstack([np.column_stack([P, z0]), np.column_stack([P, z1])])
    faces = []
    area = 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
    for t in tris:
        a, b, c = t
        ccw = (P[b, 0] - P[a, 0]) * (P[c, 1] - P[a, 1]) - (P[b, 1] - P[a, 1]) * (P[c, 0] - P[a, 0]) > 0
        top = (a + n, b + n, c + n) if ccw else (a + n, c + n, b + n)
        bot = (a, c, b) if ccw else (a, b, c)
        faces += [top, bot]
    for i in range(n):
        j = (i + 1) % n
        if area > 0:
            faces.append((i, j, j + n, i + n))
        else:
            faces.append((j, i, i + n, j + n))
    return verts, faces


def merge(parts):
    V, F, M = [], [], []
    off = 0
    for vs, fs, m in parts:
        V.append(np.asarray(vs, float))
        F += [tuple(int(i) + off for i in f) for f in fs]
        M += [m] * len(fs)
        off += len(vs)
    return np.vstack(V), F, M


def box(cx, cy, cz, sx, sy, sz, rot=0.0):
    c, s = math.cos(rot), math.sin(rot)
    pts = []
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = dx * sx / 2, dy * sy / 2
        pts.append((cx + c * x - s * y, cy + s * x + c * y))
    return prism(pts, cz, cz + sz)


def angle_profile(path3, side, leg=0.05, th=0.006):
    """Steel angle (L profile) along a top edge. side: unit 2D vector pointing out of the ledge."""
    P = np.asarray(path3, float)
    side = np.asarray(side, float)
    o = np.array([side[0], side[1], 0.0])
    shape = [(0.0, 0.002), (-leg, 0.002), (-leg, 0.002 - th), (-th, 0.002 - th), (-th, -leg), (0.0, -leg)]
    # local coords: first = inward (towards the ledge, -o), second = up
    verts = []
    for p in P:
        for a, b in shape:          # a: along the outward normal (negative = over the ledge), b: up
            verts.append(p + o * (a + 0.003) + np.array([0, 0, b]))
    k = len(shape)
    faces = []
    for i in range(len(P) - 1):
        for j in range(k):
            a = i * k + j
            b = i * k + (j + 1) % k
            faces.append((a, b, b + k, a + k))
    faces.append(tuple(range(k - 1, -1, -1)))
    faces.append(tuple((len(P) - 1) * k + j for j in range(k)))
    return np.array(verts), faces


# ------------------------------------------------------------------------------------------------
class Ground:
    def __init__(self, res):
        self.res = res
        self.polys = {k: v.buffer(1e-4) for k, v in res["polys"].items()}
        for v in self.polys.values():
            shapely.prepare(v)
        self.rules = res["rules"]

    def z(self, P, prefer=None):
        P = np.atleast_2d(np.asarray(P, float))
        out = np.full(len(P), np.nan)
        order = ([prefer] if prefer else []) + [k for k in self.polys if k != prefer]
        for k in order:
            pg = self.polys[k]
            m = np.isnan(out) & shapely.contains_xy(pg, P[:, 0], P[:, 1])
            if np.any(m):
                out[m] = self.rules[k].eval(P[m])
        return out


# ------------------------------------------------------------------------------------------------
def build_terrain(res, P):
    """Split the ground triangulation into objects by face label (zone)."""
    names = {"U_floor": "U_Bowl_Ground", "W_deck": "W_Deck_Ground", "L_deck": "L_Deck_Ground",
             "NE_floor": "NE_Deck_Ground", "E_niche": "E4_Niche_Ground", "C1_plat": "C1_Platform_Ground",
             "P2_bank": "P2_Bank_Ground", "L_low": "H_Street_Ground", "OUT": "Out_Ground"}
    zone_coll = {"U_floor": "Z1_Upper", "W_deck": "Z1_Upper", "L_deck": "Z2_NorthEast", "NE_floor": "Z2_NorthEast",
                 "E_niche": "Z2_NorthEast", "C1_plat": "Z2_NorthEast", "P2_bank": "Z2_NorthEast",
                 "L_low": "Z3_Lower", "OUT": "Z9_Surroundings"}
    xyz, tris, label, mat, is_wall = res["xyz"], res["tris"], res["label"], res["material"], res["is_wall"]
    # retaining wall F1 towards the court: graffiti (photos 073, 084, 089)
    C = xyz[tris].mean(axis=1)
    f1 = LineString([(0, 26.5), (0, 20.4), (20.4, 0)])
    d_f1 = shapely.distance(shapely.points(C[:, :2]), f1)
    mat = mat.copy()
    mat[is_wall & (d_f1 < 0.6) & (label == "W_deck")] = "graffiti_F1"
    # black painted vertical faces (frame 020, cards 27-28): back face of the L2 wall along L3 and its end,
    # lip and cheeks of the eurogap niche E4
    l3 = LineString([(30.9, 14.9), (30.9, 9.1), (30.4, 9.1)])
    d_l3 = shapely.distance(shapely.points(C[:, :2]), l3)
    mat[is_wall & (d_l3 < 0.05)] = "ledge_black"
    niche = (C[:, 0] > 33.0) & (C[:, 0] < 34.8) & (C[:, 1] > 10.65) & (C[:, 1] < 11.75)
    mat[is_wall & niche] = "ledge_black"
    # spine (frames 037, 063): black end face S3 at Y 19.45, graffiti on the east transition (S2 side)
    mat[is_wall & (np.abs(C[:, 1] - 19.45) < 0.05) & (C[:, 0] > 14.0) & (C[:, 0] < 17.6)] = "ledge_black"
    zfl = res["model"].levels["zb"]
    east = (label == "U_floor") & ~is_wall & (C[:, 0] > 16.16) & (C[:, 0] < 18.2) & (C[:, 1] > 14.2) & \
        (C[:, 1] < 19.45) & (C[:, 2] > zfl + 0.03)
    mat[east] = "graffiti_S2"
    # L1 radius (frame 036, later than the FK-Ramps/drone photos): graffiti from the west straight to mid-arc
    l1 = LineString(load_xy()["L1"]["pts"])
    s0, s1 = P["decor.L1_graffiti_s"]
    pts = shapely.points(C[:, :2])
    s_l1 = shapely.line_locate_point(l1, pts)
    near = shapely.distance(pts, l1) < 2.7
    l1_side = (C[:, 1] < 20.8) & (C[:, 0] > 24.75) & (C[:, 0] < 30.4)   # bowl side of the radius, not N2
    # the whole bowl side of the radius is one decal region; the mural itself comes from the photos
    # (map/tools/bake_graffiti.py), unseen parts stay plain concrete
    graf_l1 = (label == "U_floor") & ~is_wall & near & l1_side & (C[:, 2] > zfl + 0.03)
    mat[graf_l1] = "graffiti_L1"
    # Q3 murals (frames 058 = v1_134 and 032 = v1_006, drone, looking south): one on each side of the nose of
    # the coping; in 058 the west mural runs down the west flank of the nose, so both regions take their flank
    # (the bake leaves unpainted parts as photographed concrete); the flat top 22.68..24.90 is plain concrete
    q3 = LineString(load_xy()["Q3"]["pts"])
    s_q3 = shapely.line_locate_point(q3, pts)
    near_q3 = (shapely.distance(pts, q3) < 3.2) & (label == "U_floor") & ~is_wall & (C[:, 2] > zfl + 0.03)
    sW = q3.project(Point(22.68, 4.45))
    sE = q3.project(Point(24.90, 4.45))
    mat[near_q3 & (s_q3 < sW) & (mat == "concrete")] = "graffiti_Q3W"
    mat[near_q3 & (s_q3 > sE) & (mat == "concrete")] = "graffiti_Q3E"
    court = res["model"].court
    A = np.array(court.exterior.coords[0])
    Dd = np.array(court.exterior.coords[3])
    Bb = np.array(court.exterior.coords[1])
    eu = (Dd - A) / np.linalg.norm(Dd - A)
    ev = (Bb - A) / np.linalg.norm(Bb - A)
    LU, LV = np.linalg.norm(Dd - A), np.linalg.norm(Bb - A)
    objs = []
    for lab, oname in names.items():
        sel = np.nonzero(label == lab)[0]
        if len(sel) == 0:
            continue
        T = tris[sel]
        used, inv = np.unique(T.ravel(), return_inverse=True)
        V = xyz[used]
        F = inv.reshape(-1, 3)
        mats = sorted(set(mat[sel]))
        fm = [mats.index(x) for x in mat[sel]]
        # per loop UVs: court in the court frame; everything else continuous and metric (uvmap.py),
        # seams only on creases above 30 degrees and on material borders
        co = V[F].reshape(-1, 3)
        lm = np.repeat(np.array([mat[s] for s in sel]), 3)
        sc = np.array([MATS[x][1] or 1.0 for x in lm])
        fm_arr = np.asarray(fm)
        skip = {mats.index("court")} if "court" in mats else set()
        fam = np.array([mats.index(GRAFFITI_BASE[x][0]) if x in GRAFFITI_BASE and GRAFFITI_BASE[x][0] in mats
                        else mats.index(x) for x in mat[sel]])
        cuv, rep = uvmap.continuous_uv(V, F, fm_arr, crease_deg=30.0, iters=10, skip=skip, family=fam)
        uv = cuv.reshape(-1, 2) / sc[:, None]
        regions = {}
        for gname in [x for x in mats if x in GRAFFITI_BASE]:
            gf = np.nonzero(np.asarray(mat[sel]) == gname)[0]
            q = cuv[gf].reshape(-1, 2)
            o = q.min(axis=0) - 0.05
            size = q.max(axis=0) + 0.05 - o
            corner = np.repeat(np.asarray(mat[sel]) == gname, 3)
            uv[corner] = (cuv[gf].reshape(-1, 2) - o) / size
            regions[gname] = {"origin": [round(float(v), 4) for v in o], "size": [round(float(v), 4) for v in size]}
            graffiti_texture(gname, o, size)
        res.setdefault("uv_report", {})[oname] = rep
        print(f"  uv {oname}: {rep['islands']} islands, stretch p95 {rep['stretch_p95']:.3f}, flipped {rep['flipped']}")
        isc = lm == "court"
        if np.any(isc):
            rel = co[isc, :2] - A
            uv[isc, 0] = rel @ eu / LU
            uv[isc, 1] = rel @ ev / LV
        c = coll(zone_coll[lab])
        ob = make_mesh(oname, V, F, mats, fm, c, uv=uv, mode="triangle_mesh")
        if lab == "W_deck":
            from bridge_fair import smooth_bridge
            smooth_bridge(ob.data)
        if regions:
            import json as _json
            ob["mt_graffiti_regions"] = _json.dumps(regions)
        objs.append(ob)
    return objs


# photo decals: material -> (base material for unseen parts, texel size m). Region UVs are the continuous metric
# map of the surface, normalised to the region's box, so map/tools/bake_graffiti.py can project the photos.
GRAFFITI_BASE = {"graffiti_F1": ("wall", 0.015), "graffiti_S2": ("concrete", 0.015),
                 "graffiti_L1": ("concrete", 0.015), "graffiti_Q3W": ("concrete", 0.015),
                 "graffiti_Q3E": ("concrete", 0.015)}
for _g in GRAFFITI_BASE:
    MATS[_g] = (_g + ".png", None, 0.85, 0.0, "concrete", False)


def graffiti_texture(gname, origin, size):
    """Make sure map/textures/<gname>.png exists. A baked texture (map/tools/bake_graffiti.py) is kept when its
    sidecar .json matches the region; otherwise the base material is tiled over the region as a placeholder."""
    import json as _json
    from PIL import Image as _Image
    png = TEX_DIR / f"{gname}.png"
    meta = TEX_DIR / f"{gname}.json"
    if png.exists() and meta.exists():
        m = _json.loads(meta.read_text(encoding="utf-8"))
        d = max(abs(a - b) for a, b in zip(list(m["origin"]) + list(m["size"]), list(origin) + list(size)))
        if d > 0.05:
            print(f"  WARNING {gname}: region moved by {d:.2f} m since the bake, run map/tools/bake_graffiti.py")
        return
    base, texel = GRAFFITI_BASE[gname]
    tex, tile = MATS[base][0], MATS[base][1]
    src = np.asarray(_Image.open(TEX_DIR / tex).convert("RGB"), np.float32)
    W = int(min(4096, max(64, round(size[0] / texel))))
    H = int(min(4096, max(64, round(size[1] / texel))))
    u = origin[0] + (np.arange(W) + 0.5) / W * size[0]
    v = origin[1] + (1 - (np.arange(H) + 0.5) / H) * size[1]          # image row 0 = top = v 1
    N = src.shape[0]
    iu = (np.mod(u / tile, 1.0) * src.shape[1]).astype(int) % src.shape[1]
    iv = ((1 - np.mod(v / tile, 1.0)) * N).astype(int) % N
    out = src[iv[:, None], iu[None, :]]
    _Image.fromarray(out.astype(np.uint8)).save(png, optimize=True)
    print(f"  {gname}: placeholder {W}x{H} from {tex} (not baked yet)")


def build_copings(m, P, c):
    dia = P["coping.diameter"]
    emb = P["coping.embed"]
    L = m.xy
    items = [("Q1_Coping", L("Q1"), m.W), ("Q2_Coping", L("Q2"), m.W), ("Q3_Coping", L("Q3"), m.E),
             ("L_Coping", np.vstack([L("L1"), L("L2")[1:]]), m.Lw), ("Q4_Coping", L("Q4"), m.Q4)]
    sp = P["spine.pipe_diameter"]
    out = []
    for name, pts, ch in items:
        path = densify(pts, 0.10)
        _, zt = ch.nearest_ztop(path)
        p3 = np.column_stack([path, zt + dia * (0.5 - emb)])
        v, f, uv = tube(p3, dia / 2, 16, return_uv=True)
        out.append(make_mesh(name + "_Grind", v, f, ["coping_steel"], collection=c, round_rail=True,
                             smooth_angle=50, uv=uv))
    # spine: two separate pipes, centres 0.10 apart (gap 0.05 + half diameters)
    for name, pts, ch in (("S1_Coping", L("S1"), m.W), ("S2_Coping", L("S2"), m.E)):
        path = densify(pts, 0.08)
        _, zt = ch.nearest_ztop(path)
        p3 = np.column_stack([path, zt + sp * (0.5 - emb)])
        v, f, uv = tube(p3, sp / 2, 16, return_uv=True)
        out.append(make_mesh(name + "_Grind", v, f, ["coping_steel"], collection=c, round_rail=True,
                             smooth_angle=50, uv=uv))
    return out


def rail(name, axis_pts, ground, P, spec, c, kink_end=None, brace=False):
    """Rail: 1-2 pipes over posts. axis_pts: plan polyline; top follows ground + height."""
    h = spec["height"]
    d = spec["diameter"]
    path = densify(np.asarray(axis_pts, float), 0.05)
    zg = ground.z(path)
    zt = zg + h - d / 2
    if kink_end is not None:
        kl = P["rails.R3"].get("kink_len", 0.45) if name.startswith("R3") else 0.45
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
        Ltot = s[-1]
        if kink_end == "end":
            t = np.clip((s - (Ltot - kl)) / kl, 0, 1)
        else:
            t = np.clip((kl - s) / kl, 0, 1)
        zt = zt - t * (h - d / 2 + 0.02)
    top = np.column_stack([path, zt])
    parts = []
    v, f, uv = tube(top, d / 2, 16, return_uv=True)
    pipes = [(v, f, uv)]
    if spec.get("pipes", 1) == 2:
        low = spec.get("lower_pipe_height", 0.22)
        zl = zg + low - d / 2
        pl = np.column_stack([path, zl])
        if kink_end is None:
            v2, f2, uv2 = tube(pl, d / 2, 16, return_uv=True)
            pipes.append((v2, f2, uv2))
    objs = []
    for i, (v, f, uv) in enumerate(pipes):
        nm = f"{name}_Grind" if i == 0 else f"{name}_Lower_Grind"
        objs.append(make_mesh(nm, v, f, ["rail_orange"], collection=c, round_rail=True, smooth_angle=50,
                              uv=uv))
    # posts
    npost = spec.get("posts", 3)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    Ltot = s[-1]
    kl = P["rails.R3"].get("kink_len", 0.45) if name.startswith("R3") else 0.45
    lim = Ltot - (kl if kink_end == "end" else 0.0)
    st = (kl if kink_end == "start" else 0.0)
    pos = np.linspace(st + 0.15, lim - 0.15, npost)
    for k, sp_ in enumerate(pos):
        x = np.interp(sp_, s, path[:, 0])
        y = np.interp(sp_, s, path[:, 1])
        z0 = float(np.interp(sp_, s, zg)) - 0.05
        z1 = float(np.interp(sp_, s, zt))
        pv, pf = tube([(x, y, z0), (x, y, z1)], 0.022, 8)
        parts.append((pv, pf, 0))
    if brace:
        x0, y0 = path[-1]
        x1, y1 = path[-1] + (path[-2] - path[-1]) / np.linalg.norm(path[-2] - path[-1]) * 0.35
        zz0 = float(zg[-1]) - 0.02
        zz1 = float(zt[-1]) - 0.02
        pv, pf = tube([(x1, y1, zz0), (x0, y0, zz1 - 0.02)], 0.016, 8)
        parts.append((pv, pf, 0))
    V, F, M = merge(parts)
    objs.append(make_mesh(f"{name}_Posts", V, F, ["rail_orange"], M, c, mode="convex_parts", smooth_angle=50))
    return objs


def ledge(name, rect, h, ground, c, chamfer=0.0, edges=(), top_follow=True, mat_side="ledge_black",
          mat_top="concrete", h_fn=None, mat_edge="steel_yellow"):
    """Concrete ledge with black sides; edges = list of side names ('S','N','E','W') with steel angle.

    rect = (x0, y0, x1, y1). Top follows ground + h (for ledges on a bank).
    """
    x0, y0, x1, y1 = rect
    long_x = (x1 - x0) >= (y1 - y0)
    n = max(2, int(math.ceil(max(x1 - x0, y1 - y0) / 0.25)) + 1)
    if long_x:
        xs = np.linspace(x0, x1, n)
        a = np.column_stack([xs, np.full(n, y0)])
        b = np.column_stack([xs, np.full(n, y1)])
    else:
        ys = np.linspace(y0, y1, n)
        a = np.column_stack([np.full(n, x1), ys])
        b = np.column_stack([np.full(n, x0), ys])
    za = ground.z(a)
    zb = ground.z(b)
    zbase = np.minimum(za, zb) - 0.05
    ztop = np.maximum(za, zb) + h if top_follow else np.full(n, float(np.max(np.maximum(za, zb)) + h))
    if h_fn is not None:
        ztop = np.maximum(za, zb) + h_fn(np.linspace(0, 1, n))
    s = np.linspace(0, 1, n) * max(x1 - x0, y1 - y0)
    if chamfer > 0:
        Ltot = s[-1]
        drop = np.clip(np.minimum(s, Ltot - s) / chamfer, 0, 1)
        ztop = np.maximum(za, zb) + (ztop - np.maximum(za, zb)) * drop
        ztop = np.maximum(ztop, np.maximum(za, zb) + 0.02)
    # vertices: bottom a, bottom b, top a, top b along the length
    V = np.vstack([np.column_stack([a, zbase]), np.column_stack([b, zbase]),
                   np.column_stack([a, ztop]), np.column_stack([b, ztop])])
    F, M = [], []
    BA, BB, TA, TB = 0, n, 2 * n, 3 * n
    for i in range(n - 1):
        F.append((TA + i, TA + i + 1, TB + i + 1, TB + i)); M.append(1)       # top
        F.append((BA + i, BA + i + 1, TA + i + 1, TA + i)); M.append(0)       # side a
        F.append((BB + i + 1, BB + i, TB + i, TB + i + 1)); M.append(0)       # side b
        F.append((BA + i + 1, BA + i, BB + i, BB + i + 1)); M.append(0)       # bottom
    F.append((BA, TA, TB, BB)); M.append(0)
    F.append((BA + n - 1, BB + n - 1, TB + n - 1, TA + n - 1)); M.append(0)
    # fix winding so that normals point outwards
    ob = make_mesh(f"{name}_Ledge", V, F, [mat_side, mat_top], M, c, mode="triangle_mesh")
    fix_normals(ob)
    # steel angles along chosen top edges
    out = [ob]
    parts = []
    tops = {"a": np.column_stack([a, ztop]), "b": np.column_stack([b, ztop])}
    nrm_a = np.array([0, -1.0]) if long_x else np.array([1.0, 0])
    axis = (a[-1] - a[0]) / np.linalg.norm(a[-1] - a[0])
    for e in edges:
        if e in ("s", "e"):        # across the start / end of the ledge
            i = 0 if e == "s" else n - 1
            pth = np.array([[a[i][0], a[i][1], ztop[i]], [b[i][0], b[i][1], ztop[i]]])
            nr = -axis if e == "s" else axis
        else:
            key = "a" if e == "a" else "b"
            pth = tops[key]
            nr = nrm_a if key == "a" else -nrm_a
        v, f = angle_profile(pth, nr)
        parts.append((v, f, 0))
    if parts:
        V2, F2, M2 = merge(parts)
        out.append(make_mesh(f"{name}_Edge_Steel", V2, F2, [mat_edge], M2, c, mode="none"))
    return out


def fix_normals(ob):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()


def fence(name, pts, ground, P, c, probe_side=None, height=None):
    """Vertical bar fence over a polyline; render-only bars + invisible collision panels."""
    h = height or P["fence.height"]
    step = P["fence.post_step"]
    bar = P["fence.bar_step"]
    clr = P["fence.clearance"]
    path = densify(np.asarray(pts, float), step)
    # ground under the fence (probe slightly to the deck side)
    zg = []
    for i, p in enumerate(path):
        cand = [p]
        if probe_side is not None:
            cand = [p + np.asarray(probe_side) * 0.06]
        zg.append(float(np.nanmax(ground.z(np.array(cand)))))
    zg = np.array(zg)
    parts = []
    coll_parts = []
    for i in range(len(path)):
        x, y = path[i]
        v, f = box(x, y, zg[i] - 0.05, 0.06, 0.06, h + 0.05)
        parts.append((v, f, 0))
        # post details (frames 061, 072): bolted base flange, cap, panel brackets at both rails
        j = min(i, len(path) - 2)
        dd = path[j + 1] - path[j]
        prot = math.atan2(dd[1], dd[0]) if np.linalg.norm(dd) > 1e-6 else 0.0
        v, f = box(x, y, zg[i], 0.16, 0.16, 0.012, prot)
        parts.append((v, f, 0))
        for ox in (-0.055, 0.055):
            for oy in (-0.055, 0.055):
                q = np.array([x, y]) + np.array([[math.cos(prot), -math.sin(prot)], [math.sin(prot), math.cos(prot)]]) @ (ox, oy)
                v, f = box(q[0], q[1], zg[i] + 0.012, 0.018, 0.018, 0.012, prot)
                parts.append((v, f, 0))
        v, f = box(x, y, zg[i] + h, 0.075, 0.075, 0.012, prot)
        parts.append((v, f, 0))
        for zrel in (clr + 0.0, h - 0.05):
            v, f = box(x, y, zg[i] + zrel, 0.10, 0.075, 0.06, prot)
            parts.append((v, f, 0))
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        L = float(np.linalg.norm(b - a))
        if L < 0.05:
            continue
        d = (b - a) / L
        rot = math.atan2(d[1], d[0])
        za, zb = zg[i], zg[i + 1]
        for zrel in (clr + 0.02, h - 0.03):
            mid = (a + b) / 2
            v, f = box(mid[0], mid[1], (za + zb) / 2 + zrel - 0.02, L, 0.04, 0.04, rot)
            # tilt rails with the ground
            v[:, 2] += np.where(((v[:, :2] - mid) @ d) > 0, (zb - za) / 2, -(zb - za) / 2)
            parts.append((v, f, 0))
        nb = int(L / bar)
        for k in range(1, nb):
            t = k / nb
            q = a + (b - a) * t
            z0 = za + (zb - za) * t + clr + 0.02
            v, f = box(q[0], q[1], z0, 0.018, 0.018, h - clr - 0.05, rot)
            parts.append((v, f, 0))
        # collision panel
        mid = (a + b) / 2
        v, f = box(mid[0], mid[1], min(za, zb) - 0.1, L, 0.05, h + 0.25 + abs(zb - za), rot)
        coll_parts.append((v, f, 0))
    V, F, M = merge(parts)
    ob = make_mesh(f"{name}_Fence_Render", V, F, ["metal_dark"], M, c, mode="none")
    V2, F2, M2 = merge(coll_parts)
    ob2 = make_mesh(f"{name}_Fence_Collision", V2, F2, ["invisible"], M2, c, mode="convex_parts")
    return [ob, ob2]


# ------------------------------------------------------------------------------------------------
def principal_axis(poly):
    P = np.asarray(poly, float)
    c = P.mean(axis=0)
    w, v = np.linalg.eigh(np.cov((P - c).T))
    u = v[:, np.argmax(w)]
    return c, u, np.array([-u[1], u[0]])


K_SHEETS = {"K1": 11, "K2": 12, "K3": 13, "K4": 14}


def k_frame(D, sheet):
    """Local (u, v) frame of a court figure: sheets 11-14 give the centre and the turn of view 0;
    world = centre + R(angle) @ ((u, v) - centre of the local bounding box)."""
    import re
    keys = sorted(k for k in D if k[0] == sheet and k[1] == 0)
    m = re.search(r"\(([-\d.]+),\s*([-\d.]+)\)\s*/\s*([+\-−]?\d+)", D[keys[0]]["name"])
    c = np.array([float(m.group(1)), float(m.group(2))])
    ang = math.radians(float(m.group(3).replace("−", "-")))
    plan_uv = D[keys[0]]["pts"]
    bc = (plan_uv.min(axis=0) + plan_uv.max(axis=0)) / 2
    R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
    return plan_uv, (lambda uv: (np.asarray(uv, float) - bc) @ R.T + c), ang


def loop_branches(loop):
    """Closed side-view loop (u, z) -> top(u) and underside(u) as sorted arrays."""
    L = np.asarray(loop, float)
    if np.allclose(L[0], L[-1]):
        L = L[:-1]
    i0 = int(np.argmin(L[:, 0] + 1e-3 * L[:, 1]))
    L = np.roll(L, -i0, axis=0)
    i1 = int(np.argmax(L[:, 0] + 1e-3 * L[:, 1]))
    A = L[:i1 + 1]
    B = np.vstack([L[i1:], L[:1]])
    top, bot = (A, B) if A[:, 1].mean() >= B[:, 1].mean() else (B, A)

    def fn(ch):
        o = np.argsort(ch[:, 0], kind="stable")
        u, z = ch[o, 0], ch[o, 1]
        return u, z
    return fn(top), fn(bot)


def angle_edging(ring, ring_bot, top_pts, w=0.04, h=0.04, t=0.004):
    """Closed steel angle (L 40x40x4) along the top outline of a slab (frames 026, 096).

    ring: closed outline (n, 3) without the repeated first point; ring_bot: slab bottom z under each
    ring point; top_pts: (m, 3) points of the top surface for the height of the inner leg.
    Mitred corners, one leg on the top surface, one on the vertical side; the side leg is shortened
    where the slab is thinner than h. Returns a closed manifold (verts, quads).
    """
    from scipy.interpolate import LinearNDInterpolator
    keep = np.linalg.norm(ring - np.roll(ring, -1, axis=0), axis=1) > 1e-4
    ring, ring_bot = ring[keep], ring_bot[keep]
    n = len(ring)
    xy = ring[:, :2]
    area = 0.5 * np.sum(xy[:, 0] * np.roll(xy[:, 1], -1) - np.roll(xy[:, 0], -1) * xy[:, 1])
    d = np.roll(xy, -1, axis=0) - xy
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    nout = np.column_stack([d[:, 1], -d[:, 0]]) * (1.0 if area > 0 else -1.0)   # outward of each segment
    n_prev = np.roll(nout, 1, axis=0)
    na = n_prev + nout
    na /= np.maximum(np.linalg.norm(na, axis=1, keepdims=True), 1e-9)
    miter = 1.0 / np.clip(np.einsum("ij,ij->i", na, nout), 0.35, 1.0)
    poly = Polygon(xy).buffer(0)
    inner = poly.buffer(-0.002)
    ztop = LinearNDInterpolator(top_pts[:, :2], top_pts[:, 2])
    up = np.array([0.0, 0.0, 1.0])
    # inner edge of the top leg: mitred inward offset, shortened on thin parts
    Qs = np.zeros((n, 2))
    for k in range(n):
        o2 = na[k] * miter[k]
        wk = w
        while wk > 0.006 and not inner.contains(Point(*(xy[k] - o2 * wk))):
            wk *= 0.7
        Qs[k] = xy[k] - o2 * wk
    # where the offset of a short edge turns over (shorter than the leg), merge its ends
    for _ in range(n):
        dq = np.roll(Qs, -1, axis=0) - Qs
        bad = np.nonzero(np.einsum("ij,ij->i", dq, d) <= 1e-6)[0]
        if len(bad) == 0:
            break
        for k in bad:
            k1 = (k + 1) % n
            mid = (Qs[k] + Qs[k1]) / 2
            Qs[k] = Qs[k1] = mid
    prof = []
    for k in range(n):
        R = ring[k]
        o = np.array([na[k, 0], na[k, 1], 0.0]) * miter[k]
        Qxy = Qs[k]
        zq = ztop(Qxy[0], Qxy[1])
        zq = float(zq) if np.isfinite(zq) else R[2]
        Q = np.array([Qxy[0], Qxy[1], zq])
        hk = float(np.clip(R[2] - ring_bot[k] - 0.002, 0.004, h))
        e = 0.0015                              # clearance over the concrete (no z-fighting)
        prof.append([Q + up * e, Q + up * (e + t), R + o * (e + t) + up * (e + t),
                     R + o * (e + t) - up * hk, R + o * e - up * hk, R + o * e + up * e])
    verts = np.array(prof).reshape(-1, 3)
    m = 6
    faces = []
    for k in range(n):
        k1 = (k + 1) % n
        for j in range(m):
            j1 = (j + 1) % m
            faces.append((k * m + j, k1 * m + j, k1 * m + j1, k * m + j1))
    return verts, faces


def court_figure(name, poly, kind, P, ground, c):
    """K1-K4 from the separate views of Details.csv (sheets 11-14): plan outline, side profile (view 1) or
    cross profile (K2, view 2), supports from the DETAIL rectangles. Heights are scaled to parameters.json."""
    from shapely.geometry import LineString as LS
    from plan import load_details
    D = load_details()
    sheet = K_SHEETS[kind]
    spec = P[f"court_figures.{name}"]
    h = spec["h"]
    plan_uv, to_world, ang = k_frame(D, sheet)
    pg = Polygon(plan_uv).buffer(0)
    umin, vmin_all, umax, vmax_all = pg.bounds
    Lu = umax - umin
    views = {k: v for k, v in D.items() if k[0] == sheet}
    # the profile is the widest piece of a view, the rest are support details
    side = sorted([v["pts"] for k, v in views.items() if k[1] == 1], key=lambda a: -np.ptp(a[:, 0]))
    cross = sorted([v["pts"] for k, v in views.items() if k[1] == 2], key=lambda a: -np.ptp(a[:, 0]))
    sup = []          # (u0, u1, v0, v1, z_top) in local metres of the plan
    if kind in ("K1", "K4"):
        prof = side[0]
        if kind == "K1":                       # rectangle slab 0.23-0.32 in view 1
            top = (np.array([prof[:, 0].min(), prof[:, 0].max()]), np.full(2, prof[:, 1].max()))
            bot = (top[0], np.full(2, prof[:, 1].min()))
        else:
            top, bot = loop_branches(prof)
        su = Lu / np.ptp(prof[:, 0])          # side view length -> plan length
        zs = h / top[1].max()
        topf = lambda u, v: np.interp(u, umin + top[0] * su, top[1] * zs)
        botf = lambda u, v: np.interp(u, umin + bot[0] * su, bot[1] * zs)
        cr = cross[-1] if len(cross) > 1 else None
        for pts in side[1:]:
            if np.ptp(pts[:, 1]) > 0.06:      # posts (feet are 0.04 high)
                vw = np.ptp(cr[:, 0]) if cr is not None and np.ptp(cr[:, 0]) < 0.2 else 0.08
                sup.append((umin + pts[:, 0].min() * su, umin + pts[:, 0].max() * su, None, vw))
        breaks = list(umin + top[0] * su) + list(umin + bot[0] * su)
        vb = None
    elif kind == "K3":
        top, bot = loop_branches(side[0])
        su = Lu / np.ptp(side[0][:, 0])
        zs = h / top[1].max()
        topf = lambda u, v: np.interp(u, umin + top[0] * su, top[1] * zs)
        botf = lambda u, v: np.interp(u, umin + bot[0] * su, bot[1] * zs)
        breaks = list(umin + top[0] * su) + list(umin + bot[0] * su)
        vb = None
    else:                                       # K2: cross profile across v (wallride on the low side)
        cp = cross[0]
        top, bot = loop_branches(cp)
        zs = h / top[1].max()
        topf = lambda u, v: np.interp(v, top[0], top[1] * zs)
        botf = lambda u, v: np.interp(v, bot[0], bot[1] * zs)
        breaks = []
        vb = sorted(set(np.round(list(top[0]) + list(bot[0]) + [0.23, 0.35, 0.7, 0.95], 4)))
        for pts in cross[1:]:
            sup.append((umin + 0.20 * Lu - 0.08, umin + 0.20 * Lu + 0.08, (pts[:, 0].min(), pts[:, 0].max()), None))
            sup.append((umin + 0.80 * Lu - 0.08, umin + 0.80 * Lu + 0.08, (pts[:, 0].min(), pts[:, 0].max()), None))
    if spec.get("flip", False):              # parameters.json: reverse the profile along u
        tf0, bf0 = topf, botf
        topf = lambda u, v: tf0(umin + umax - u, v)
        botf = lambda u, v: bf0(umin + umax - u, v)
        breaks = [umin + umax - x for x in breaks]
        sup = [(umin + umax - u1, umin + umax - u0, vr, vw) for u0, u1, vr, vw in sup]
    eps = 2e-3
    us = list(np.linspace(umin + eps, umax - eps, max(8, int(math.ceil(Lu / 0.04)))))
    us += [u for u in list(plan_uv[:, 0]) + breaks if umin + eps < u < umax - eps]
    us = np.array(sorted(us))
    us = us[np.concatenate([[True], np.diff(us) > 2e-3])]

    def vrange(u):
        g = pg.intersection(LS([(u, vmin_all - 1), (u, vmax_all + 1)]))
        b = g.bounds
        return b[1], b[3]
    rows = []
    for u in us:
        v0, v1 = vrange(u)
        if vb is None:
            vv = np.array([v0, (v0 + v1) / 2, v1])
        else:
            vv = np.clip(np.array([v0] + [x for x in vb] + [v1]), v0, v1)
        rows.append([(u, v) for v in vv])
    rows = np.array(rows)                      # (nu, nv, 2)
    nu, nv = rows.shape[:2]
    flat = rows.reshape(-1, 2)
    W = to_world(flat)
    zg = ground.z(W)
    zt = zg + np.array([topf(u, v) for u, v in flat])
    zb = zg + np.array([botf(u, v) for u, v in flat])
    zt = np.maximum(zt, zb + 0.008)
    zb = np.maximum(zb, zg - 0.02)
    zb = np.where(zb - zg < 0.005, zg - 0.02, zb)   # sit slightly into the ground where it touches
    V = np.vstack([np.column_stack([W, zt]), np.column_stack([W, zb])])
    N = nu * nv
    idx = lambda i, j: i * nv + j
    F, FM = [], []                             # materials: 0 dark painted top, 1 yellow steel edge, 2 concrete
    for i in range(nu - 1):
        for j in range(nv - 1):
            q = (idx(i, j), idx(i + 1, j), idx(i + 1, j + 1), idx(i, j + 1))
            F += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
            F += [(q[0] + N, q[2] + N, q[1] + N), (q[0] + N, q[3] + N, q[2] + N)]
            FM += [0, 0, 2, 2]
    for i in range(nu - 1):                    # long sides
        for j in (0, nv - 1):
            a0, a1 = idx(i, j), idx(i + 1, j)
            F += [(a0, a0 + N, a1 + N), (a0, a1 + N, a1)]
            FM += [1, 1]
    for i in (0, nu - 1):                      # end caps
        for j in range(nv - 1):
            a0, a1 = idx(i, j), idx(i, j + 1)
            F += [(a0, a0 + N, a1 + N), (a0, a1 + N, a1)]
            FM += [1, 1]
    # drop degenerate triangles from clipped v samples, then weld
    Fk, Mk = [], []
    for f, mi in zip(F, FM):
        A, B, C = V[f[0]], V[f[1]], V[f[2]]
        if np.linalg.norm(np.cross(B - A, C - A)) > 1e-8:
            Fk.append(f)
            Mk.append(mi)
    # frames 026, 096: dark painted top, sides covered by the yellow steel edging
    ob = make_mesh(f"{name}_Slab", V, Fk, ["concrete_dark", "steel_yellow", "concrete"], Mk, collection=c,
                   mode="triangle_mesh")
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    out = [ob]
    # supports under the slab (convex parts), leaving the gap under the overhang open
    parts = []
    for u0, u1, vr, vw in sup:
        um = (u0 + u1) / 2
        v0, v1 = vrange(um)
        if vr is None:
            vm = (v0 + v1) / 2
            vr = (vm - vw / 2, vm + vw / 2)
        q = np.array([[u0, vr[0]], [u1, vr[0]], [u1, vr[1]], [u0, vr[1]]])
        Wq = to_world(q)
        zq = float(np.min(ground.z(Wq)))
        zt_s = float(min(botf(u, v) for u, v in q)) + zq
        if zt_s - zq > 0.03:
            parts.append(prism(Wq, zq - 0.03, zt_s + 0.005) + (0,))
    if parts:
        V2, F2, M2 = merge(parts)
        out.append(make_mesh(f"{name}_Supports", V2, F2, ["concrete"], M2, c, mode="convex_parts"))
    # yellow steel edging around the top outline
    ring_ij = [(i, 0) for i in range(nu)] + [(nu - 1, j) for j in range(1, nv)] + \
              [(i, nv - 1) for i in range(nu - 2, -1, -1)] + [(0, j) for j in range(nv - 2, 0, -1)]
    ring = np.array([[V[idx(i, j), 0], V[idx(i, j), 1], V[idx(i, j), 2]] for i, j in ring_ij])
    ring_bot = np.array([V[idx(i, j) + N, 2] for i, j in ring_ij])
    tv, tf = angle_edging(ring, ring_bot, np.column_stack([V[:N, :2], V[:N, 2]]))
    eo = make_mesh(f"{name}_Edge_Steel", tv, tf, ["steel_yellow"], collection=c, mode="none")
    bm = bmesh.new()
    bm.from_mesh(eo.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)       # merged ends of turned-over leg segments
    bmesh.ops.dissolve_degenerate(bm, dist=1e-7, edges=bm.edges)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(eo.data)
    bm.free()
    out.append(eo)
    ob["k_frame_deg"] = round(math.degrees(ang), 1)
    return out


def planter(P, ground, c):
    L = load_xy()
    g1 = L["G1"]["pts"]
    g3 = L["G3"]["pts"]
    h = P["ledges.G"]["h"]
    rim = P["ledges.G"]["rim"]
    drop = P["ledges.G"]["soil_drop"]
    z0 = float(np.nanmin(ground.z(g3)))
    parts = []
    # sloped sides: loft G3 (ground) -> G1 (top)
    a = densify(g3, 0.25)
    b = np.array([LineString(g1).interpolate(t, normalized=True).coords[0]
                  for t in np.linspace(0, 1, len(a))])
    za = ground.z(a)
    V = np.vstack([np.column_stack([a, za]), np.column_stack([b, np.full(len(b), z0 + h)])])
    n = len(a)
    F = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
    parts.append((V, F, 0))
    # front vertical face along G2 (Y -8.40) with triangular cheeks
    fy = -8.40
    xs = [g3[0][0], g1[0][0], g1[-1][0], g3[-1][0]]
    zz = [float(ground.z(np.array([[xs[0], fy]]))[0]), z0 + h, z0 + h, float(ground.z(np.array([[xs[3], fy]]))[0])]
    V = np.array([[xs[0], fy, zz[0] - 0.05], [xs[3], fy, zz[3] - 0.05], [xs[2], fy, zz[2]], [xs[1], fy, zz[1]]])
    parts.append((V, [(0, 1, 2, 3)], 0))
    # top rim and soil
    import triangle as tr
    top = Polygon(g1)
    inner = top.buffer(-rim, join_style=2)
    ring_o = np.array(top.exterior.coords)[:-1]
    ring_i = np.array(inner.exterior.coords)[:-1]
    no, ni = len(ring_o), len(ring_i)
    vv = np.vstack([ring_o, ring_i])
    seg = [(i, (i + 1) % no) for i in range(no)] + [(no + i, no + (i + 1) % ni) for i in range(ni)]
    T = tr.triangulate({"vertices": vv, "segments": np.array(seg), "holes": np.array([inner.representative_point().coords[0]])}, "pQ")
    V = np.column_stack([T["vertices"], np.full(len(T["vertices"]), z0 + h)])
    parts.append((V, [tuple(t) for t in T["triangles"]], 0))
    T2 = tr.triangulate({"vertices": ring_i, "segments": np.array([(i, (i + 1) % ni) for i in range(ni)])}, "pQ")
    V = np.column_stack([T2["vertices"], np.full(len(T2["vertices"]), z0 + h - drop)])
    parts.append((V, [tuple(t) for t in T2["triangles"]], 1))
    # inner step between rim and soil
    V = np.vstack([np.column_stack([ring_i, np.full(ni, z0 + h)]), np.column_stack([ring_i, np.full(ni, z0 + h - drop)])])
    F = [(i, (i + 1) % ni, ni + (i + 1) % ni, ni + i) for i in range(ni)]
    parts.append((V, F, 0))
    V, F, M = merge(parts)
    ob = make_mesh("G1_Planter", V, F, ["concrete", "soil"], M, c, mode="triangle_mesh")
    fix_normals(ob)
    out = [ob]
    # steel angle on the straight front edge only (G2)
    fr = densify(np.array([g1[0], g1[-1]]), 0.25)
    pth = np.column_stack([fr, np.full(len(fr), z0 + h)])
    v, f = angle_profile(pth, (0, -1))
    out.append(make_mesh("G2_Edge_Steel", v, f, ["steel_yellow"], collection=c, mode="none"))
    g4 = L["G4"]["pts"].mean(axis=0)
    out += place_tree("G4_Tree", "B", g4, z0 + h - drop, 6.5, 0.4, c, collide=True)
    return out


_tree_meshes = {}


def place_tree(name, species, xy, z, H, rot, c, collide=True, variant=None):
    """Birch ("B") or spruce ("S") of height H at xy (ground z): an object pair (trunk, crown) sharing the
    mesh of one of the species variants (trees.py), turned by rot and scaled to H."""
    import trees
    base_h = {"B": 14.0, "S": 6.0}[species]
    nvar = {"B": 3, "S": 2}[species]
    k = (variant if variant is not None else int(abs(xy[0] * 7.3 + xy[1] * 3.1)) % nvar)
    key = (species, k)
    s = H / base_h
    objs = []
    if key not in _tree_meshes:
        tb, cb = (trees.birch if species == "B" else trees.spruce)(base_h, 500 + 17 * k + (0 if species == "B" else 7))
        bark = "bark_birch" if species == "B" else "bark"
        leaf = "leaves_birch" if species == "B" else "spruce_branch"
        t_ob = make_mesh(f"{name}_Trunk", tb.V, tb.F, [bark], tb.M, c, uv=np.array(tb.UV),
                         mode="hull" if collide else "none", smooth_angle=60)
        c_ob = make_mesh(f"{name}_Crown", cb.V, cb.F, [bark, leaf], cb.M, c, uv=np.array(cb.UV), mode="none")
        _tree_meshes[key] = (t_ob.data, c_ob.data)
        objs = [t_ob, c_ob]
    else:
        tm, cm = _tree_meshes[key]
        for nm, me, mode in ((f"{name}_Trunk", tm, "hull" if collide else "none"), (f"{name}_Crown", cm, "none")):
            ob = bpy.data.objects.new(nm, me)
            c.objects.link(ob)
            set_sk8(ob, mode)
            objs.append(ob)
    for ob in objs:
        ob.location = (float(xy[0]), float(xy[1]), float(z))
        ob.rotation_euler = (0.0, 0.0, float(rot))
        ob.scale = (s, s, s)
        ob["mt_tree"] = species
    return objs


def tree(name, xy, z, c, height=7.0, crown=2.5, seed=0, collide=True):
    rng = np.random.default_rng(seed)
    tv, tf = tube([(xy[0], xy[1], z - 0.2), (xy[0], xy[1], z + height * 0.55)], 0.16, 8)
    out = [make_mesh(f"{name}_Trunk", tv, tf, ["bark"], collection=c, mode="hull" if collide else "none")]
    # crown: three overlapping low-poly blobs
    parts = []
    for k in range(3):
        cxy = np.array(xy) + rng.normal(0, crown * 0.18, 2)
        cz = z + height * (0.62 + 0.12 * k)
        r = crown * (0.75 - 0.12 * k)
        v, f = ico(r, (cxy[0], cxy[1], cz), rng)
        parts.append((v, f, 0))
    V, F, M = merge(parts)
    out.append(make_mesh(f"{name}_Crown", V, F, ["leaves"], M, c, mode="none", hide_pause=False))
    return out


def ico(r, c, rng):
    t = (1 + 5 ** 0.5) / 2
    v = np.array([(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
                  (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)], float)
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    v = v * r * (1 + rng.uniform(-0.12, 0.12, (len(v), 1)))
    v[:, 2] *= 0.8
    return v + np.array(c), f


# ------------------------------------------------------------------------------------------------
def build(out_path: Path):
    P = Params()
    sc = reset_scene()
    print("terrain ...")
    res = build_mesh(verbose=True)
    m = res["model"]
    ground = Ground(res)
    L = m.xy
    # textures (hoop position in court coordinates)
    court = m.court
    A = np.array(court.exterior.coords[0])
    D = np.array(court.exterior.coords[3])
    B = np.array(court.exterior.coords[1])
    hoop = L("H4").mean(axis=0)
    hu = float((hoop - A) @ (D - A) / np.linalg.norm(D - A))
    hv = float((hoop - A) @ (B - A) / np.linalg.norm(B - A))
    textures.build_all(TEX_DIR, (hu, hv))
    c_ter = coll("10_Terrain")
    for z in ("Z1_Upper", "Z2_NorthEast", "Z3_Lower", "Z9_Surroundings"):
        coll(z, c_ter)
    build_terrain(res, P)
    print("copings ...")
    build_copings(m, P, coll("20_Copings"))
    print("rails ...")
    c_r = coll("30_Rails")
    rails = P.raw("rails")
    rail("R1", L("R1"), ground, P, rails["R1"], c_r)
    rail("R2", L("R2"), ground, P, rails["R2"], c_r)
    rail("R3", L("R3"), ground, P, rails["R3"], c_r, kink_end=P.data.get("rails_extra", {}).get("R3_kink_end", "end"))
    rail("R4", L("R4"), ground, P, rails["R4"], c_r, brace=True)
    rail("R5", L("R5"), ground, P, rails["R5"], c_r)
    print("ledges ...")
    c_l = coll("40_Ledges")
    lg = P.raw("ledges")
    b = lambda k: tuple(np.r_[L(k).min(axis=0), L(k).max(axis=0)])
    # M1, M2: bare grey concrete with plain steel angles in the recent frames 037 (v1_026) and v1_092;
    # the painted dark ledges with the FK-RAMPS lettering are others (v1_092, v1_184)
    ledge("M1", b("M1"), lg["M1"]["h"], ground, c_l, chamfer=lg["M1"]["chamfer"], edges=("a",), top_follow=False,
          mat_side="concrete", mat_edge="coping_steel")
    ledge("M2", b("M2"), lg["M2"]["h"], ground, c_l, edges=("a", "b"), top_follow=False,
          mat_side="concrete", mat_edge="coping_steel")
    m34 = (b("M3")[0], b("M3")[1], b("M4")[2], b("M4")[3])
    ledge("M3M4", m34, lg["M3M4"]["h"], ground, c_l, edges=("a",), top_follow=True)
    ledge("M5", b("M5"), lg["M5"]["h"], ground, c_l, edges=("a", "b"), top_follow=False)
    e12 = (b("E1")[0], b("E1")[1], b("E2")[2], b("E2")[3])
    hE, hE_low = lg["E1E2"]["h"], lg["E1E2"].get("h_low_end", lg["E1E2"]["h"])
    tE = (11.25 - e12[1]) / (e12[3] - e12[1])          # break of E1/E2 at Y 11.25 (card 29)
    ledge("E1E2", e12, hE, ground, c_l, edges=("a", "b", "s", "e"), top_follow=True,
          h_fn=lambda t: np.where(t >= tE, hE, hE_low + (hE - hE_low) * t / tE))
    ledge("M6", b("M6"), lg["M6"]["h"], ground, c_l, edges=("a", "b"), top_follow=False)
    ledge("M7", b("M7"), lg["M7"]["h"], ground, c_l, edges=("a", "b"), top_follow=False)
    # parapet walls on the east and north edge of the NE deck
    wh = P["ledges.W_wall_h"]
    for wname in ("W1", "W2", "W3"):
        pts = L(wname)
        d = pts[1] - pts[0]
        d /= np.linalg.norm(d)
        nrm = np.array([-d[1], d[0]])
        poly = np.array([pts[0] + nrm * 0.1, pts[1] + nrm * 0.1, pts[1] - nrm * 0.1, pts[0] - nrm * 0.1])
        zg = ground.z(np.vstack([pts - nrm * 0.25]))
        v, f = prism(poly, float(np.min(zg)) - 0.3, float(np.max(zg)) + wh)
        ob = make_mesh(f"{wname}_Wall", v, f, ["concrete"], collection=c_l)
        fix_normals(ob)
    # L3: steel angle along the top east edge of the L wall
    l3 = densify(np.array([(30.9, 14.9), (30.9, 9.1)]), 0.2)
    zl3 = m.l2_top(l3[:, 1])
    v, f = angle_profile(np.column_stack([l3, zl3]), (1, 0))
    make_mesh("L3_Edge_Steel", v, f, ["steel_yellow"], collection=c_l, mode="none")
    planter(P, ground, c_l)
    c_k = coll("45_Court_Figures")
    for k in ("K1", "K2", "K3", "K4"):
        court_figure(k, L(k), k, P, ground, c_k)
    print("court, fences, furniture ...")
    c_h = coll("50_Court")
    basket(L, ground, c_h)
    canopy(L("H5"), ground, c_h)
    c_f = coll("60_Fences")
    fence("F1", L("F1"), ground, P, c_f)
    fence("F2", L("F2"), ground, P, c_f)
    fence("F3", L("F3"), ground, P, c_f)
    c_u = coll("70_Furniture")
    furniture(L, ground, c_u)
    bench_d1(L("D1"), ground, c_u)
    c_e = coll("80_Environment")
    environment(m, ground, c_e)
    bounds(m, c_e)
    print("spawn ...")
    c_s = coll("00_Spawn")
    sp = P.raw("spawn")
    x, y = sp["main"]["pos"]
    z = float(ground.z(np.array([[x, y]]))[0])
    empty("spawn", (x, y, z + 0.02), math.radians(sp["main"]["yaw_deg"] - 90), c_s, 1.0)
    for i, t in enumerate(sp["travel"]):
        x, y = t["pos"]
        z = float(ground.z(np.array([[x, y]]))[0])
        e = empty(f"TravelPoint.{i + 1:03d}", (x, y, z + 0.02), math.radians(t["yaw_deg"] - 90), c_s, 0.8)
        e["bus_stop_name"] = t.get("name_en", t["name"])
        e["bus_stop_shelter"] = False
    guides(m, coll("95_Guides"))
    scale_layer(ground, coll("96_Scale"))
    cameras(P, coll("99_Cameras"))
    apply_manual_edits(coll("90_Manual"))
    sc["mytishchi_generator"] = "map/generator/build_scene.py"
    sc["mytishchi_parameters_version"] = int(P.data.get("version", 1))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.file.make_paths_relative()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_path), compress=True, relative_remap=True)
    print("saved", out_path)
    return res


def basket(L, ground, c):
    h2 = L("H2")
    h3 = L("H3")
    h4 = L("H4")
    post = h2[0]
    zg = float(ground.z(post[None])[0])
    parts = []
    v, f = tube([(post[0], post[1], zg - 0.1), (post[0], post[1], zg + 3.35)], 0.07, 12)
    parts.append((v, f, 0))
    v, f = tube([(post[0], post[1], zg + 3.25), (h2[1][0], h2[1][1], zg + 3.25)], 0.05, 10)
    parts.append((v, f, 0))
    # diagonal brace under the arm and a base flange (frame 084)
    arm_end = np.array([h2[1][0], h2[1][1]])
    q = post + (arm_end - post) * 0.6
    v, f = tube([(post[0], post[1], zg + 2.45), (q[0], q[1], zg + 3.22)], 0.035, 8)
    parts.append((v, f, 0))
    v, f = box(post[0], post[1], zg, 0.40, 0.40, 0.015)
    parts.append((v, f, 0))
    V, F, M = merge(parts)
    make_mesh("H2_Basket_Post", V, F, ["metal_dark"], M, c, mode="hull")
    mid = h3.mean(axis=0)
    d = h3[1] - h3[0]
    bw = float(np.linalg.norm(d))
    rot = math.atan2(d[1], d[0])
    v, f = box(mid[0], mid[1], zg + 2.9, bw, 0.03, 1.05, rot)
    make_mesh("H3_Backboard", v, f, ["white"], collection=c, mode="none")
    ring = h4.mean(axis=0)
    r = float(np.mean(np.linalg.norm(h4 - ring, axis=1)))
    r = max(r, 0.2)
    # board markings: border and shooter square on the court side, painted black (FIBA proportions)
    ux = d / bw
    nrm = np.array([-ux[1], ux[0]])
    if np.dot(ring - mid, nrm) < 0:
        nrm = -nrm
    face = mid + nrm * 0.017
    lines = []
    def seg(cu, cz, su, sz):
        p_ = face + ux * cu
        return box(p_[0], p_[1], zg + 2.9 + cz, su, 0.004, sz, rot)
    lw = 0.05
    for (cu, cz, su, sz) in ((0, 1.05 - lw / 2, bw, lw), (0, lw / 2, bw, lw), (-bw / 2 + lw / 2, 0.525, lw, 1.05),
                             (bw / 2 - lw / 2, 0.525, lw, 1.05),
                             (0, 0.15 + 0.45 - lw / 2, 0.59, lw), (0, 0.15 + lw / 2, 0.59, lw),
                             (-0.295 + lw / 2, 0.375, lw, 0.45), (0.295 - lw / 2, 0.375, lw, 0.45)):
        lines.append((*seg(cu, cz, su, sz), 0))
    V, F, M = merge(lines)
    make_mesh("H3_Backboard_Marks", V, F, ["metal_dark"], M, c, mode="none")
    pts = [(ring[0] + r * math.cos(a), ring[1] + r * math.sin(a), zg + 3.05) for a in np.linspace(0, 2 * math.pi, 25)]
    v, f = tube(pts, 0.01, 6, cap=False)
    ring_parts = [(v, f, 0)]
    # ring bracket to the board
    near = ring - nrm * r
    v, f = box((near[0] + face[0]) / 2 - nrm[0] * 0.0, (near[1] + face[1]) / 2, zg + 2.99,
               max(0.05, float(np.linalg.norm(near - face))) + 0.02, 0.16, 0.06, math.atan2(nrm[1], nrm[0]))
    ring_parts.append((v, f, 0))
    # net: tapered rope cylinder of 12 strands
    for a in np.linspace(0, 2 * math.pi, 13)[:-1]:
        strand = [(ring[0] + r * math.cos(a), ring[1] + r * math.sin(a), zg + 3.05),
                  (ring[0] + 0.6 * r * math.cos(a + 0.3), ring[1] + 0.6 * r * math.sin(a + 0.3), zg + 2.65)]
        v, f = tube(strand, 0.004, 4, cap=False)
        ring_parts.append((v, f, 1))
    V, F, M = merge(ring_parts)
    make_mesh("H4_Ring", V, F, ["rail_orange", "white"], M, c, mode="none")


def canopy(rect, ground, c):
    x0, y0 = rect.min(axis=0)
    x1, y1 = rect.max(axis=0)
    zg = float(np.nanmin(ground.z(rect)))
    parts = []
    for x, y in ((x0 + 0.1, y0 + 0.1), (x1 - 0.1, y0 + 0.1), (x1 - 0.1, y1 - 0.1), (x0 + 0.1, y1 - 0.1)):
        v, f = box(x, y, zg - 0.05, 0.1, 0.1, 2.55)
        parts.append((v, f, 0))
    V, F, M = merge(parts)
    make_mesh("H5_Canopy_Posts", V, F, ["metal_dark"], M, c, mode="convex_parts")
    v, f = box((x0 + x1) / 2, (y0 + y1) / 2, zg + 2.5, x1 - x0 + 0.4, y1 - y0 + 0.4, 0.08)
    make_mesh("H5_Canopy_Roof", v, f, ["metal_galv"], collection=c, mode="hull")


def bench_d1(rect, ground, c):
    x0, y0 = rect.min(axis=0)
    x1, y1 = rect.max(axis=0)
    zg = float(np.nanmax(ground.z(rect + np.array([0.0, 0.0]))))
    v, f = box((x0 + x1) / 2, (y0 + y1) / 2, zg - 0.05, x1 - x0, y1 - y0 - 0.1, 0.40)
    make_mesh("D1_Bench_Base", v, f, ["concrete"], collection=c)
    parts = []
    n = 5
    w = (x1 - x0) / n
    for k in range(n):
        v, f = box(x0 + w * (k + 0.5), (y0 + y1) / 2, zg + 0.35, w - 0.02, y1 - y0 - 0.05, 0.06)
        parts.append((v, f, 0))
    V, F, M = merge(parts)
    make_mesh("D1_Bench_Wood", V, F, ["wood"], M, c, mode="none")


def furniture(L, ground, c):
    allL = load_xy()
    for k, v in allL.items():
        if not k.startswith("U"):
            continue
        pts = v["pts"]
        cen = pts.mean(axis=0)
        zg = float(np.nanmin(ground.z(pts)))
        ext = pts.max(axis=0) - pts.min(axis=0)
        num = int(k[1:])
        if 19 <= num <= 25:                       # lamp posts
            parts = []
            tv, tf = tube([(cen[0], cen[1], zg - 0.1), (cen[0], cen[1], zg + 5.0)], 0.06, 10)
            parts.append((tv, tf, 0))
            bv, bf = box(cen[0], cen[1], zg + 4.9, 0.5, 0.25, 0.12)
            parts.append((bv, bf, 0))
            V, F, M = merge(parts)
            make_mesh(f"{k}_Lamp", V, F, ["metal_dark"], M, c, mode="hull")
        elif num in (34, 35, 36, 37):             # bins
            tv, tf = tube([(cen[0], cen[1], zg), (cen[0], cen[1], zg + 0.8)], 0.22, 12)
            make_mesh(f"{k}_Bin", tv, tf, ["metal_dark"], collection=c, mode="hull")
        elif num in (38, 40):                     # bike racks
            long_x = ext[0] > ext[1]
            parts = []
            for t in np.linspace(-0.8, 0.8, 5):
                q = cen + (np.array([t, 0]) if long_x else np.array([0, t]))
                d = np.array([0, 0.25]) if long_x else np.array([0.25, 0])
                arc = [(q[0] - d[0] + 2 * d[0] * s, q[1] - d[1] + 2 * d[1] * s,
                        zg + 0.75 * math.sin(math.pi * s)) for s in np.linspace(0, 1, 9)]
                tv, tf = tube(arc, 0.02, 6)
                parts.append((tv, tf, 0))
            V, F, M = merge(parts)
            make_mesh(f"{k}_BikeRack", V, F, ["metal_galv"], M, c, mode="convex_parts")
        elif num in (42, 43):                     # information stands
            long_x = ext[0] > ext[1]
            rot = 0.0 if long_x else math.pi / 2
            parts = []
            for t in (-0.9, 0.9):
                q = cen + (np.array([t, 0]) if long_x else np.array([0, t]))
                bv, bf = box(q[0], q[1], zg, 0.08, 0.08, 1.9)
                parts.append((bv, bf, 0))
            V, F, M = merge(parts)
            make_mesh(f"{k}_Stand_Posts", V, F, ["metal_dark"], M, c, mode="convex_parts")
            bv, bf = box(cen[0], cen[1], zg + 0.8, 2.0, 0.05, 1.1, rot)
            make_mesh(f"{k}_Stand_Board", bv, bf, ["board_blue"], collection=c, mode="hull")
        else:                                     # benches U26-U33, U39
            long_x = ext[0] > ext[1]
            rot = 0.0 if long_x else math.pi / 2
            planks = []                            # three planks with 15 mm gaps, one hull for collision
            for t in (-0.15, 0.0, 0.15):
                q = cen + (np.array([0, t]) if long_x else np.array([t, 0]))
                bv, bf = box(q[0], q[1], zg + 0.38, 2.0, 0.135, 0.05, rot)
                planks.append((bv, bf, 0))
            V, F, M = merge(planks)
            make_mesh(f"{k}_Bench_Seat", V, F, ["wood"], M, c, mode="hull")
            parts = []
            for t in (-0.8, 0.8):
                q = cen + (np.array([t, 0]) if long_x else np.array([0, t]))
                lv, lf = box(q[0], q[1], zg - 0.05, 0.08 if long_x else 0.4, 0.4 if long_x else 0.08, 0.43)
                parts.append((lv, lf, 0))
            V, F, M = merge(parts)
            make_mesh(f"{k}_Bench_Legs", V, F, ["metal_dark"], M, c, mode="convex_parts")


def environment(m, ground, c):
    """Trees round the park at the crowns of the drone ortho photo (trees.py: birches and spruces, frame 000);
    outside the photo (north of Y 34.6 and south of Y -23.7) a few deterministic ones, marked assumed."""
    import trees
    from terrain import path_polygon
    path = path_polygon(m)
    keep_out = m.P0.buffer(0.3).union(path.buffer(0.6))
    rng = np.random.default_rng(2024)
    items = [(x, y, r, sp, "drone") for x, y, r, sp in trees.crowns()]
    x0, y0, x1, y1 = m.world.bounds
    tries = 0
    extra = []
    while len(extra) < 10 and tries < 3000:
        tries += 1
        x, y = rng.uniform(x0 + 3, x1 - 3), rng.uniform(y0 + 3, y1 - 3)
        if -23.7 < y < 34.6:
            continue
        extra.append((x, y, float(rng.uniform(2.0, 3.5)), "B" if rng.random() < 0.7 else "S", "assumed"))
    items += extra
    n = 0
    for i, (x, y, r, sp, src) in enumerate(items):
        if keep_out.contains(Point(x, y)) or not (x0 + 1 < x < x1 - 1 and y0 + 1 < y < y1 - 1):
            continue
        z = float(ground.z(np.array([[x, y]]))[0])
        if not np.isfinite(z):
            continue
        H = float(np.clip(4.2 * r, 7.0, 18.0)) if sp == "B" else float(np.clip(3.2 * r + 0.6, 3.0, 12.0))
        rot = float((i * 2.399) % (2 * math.pi))
        for ob in place_tree(f"ENV_Tree_{i:02d}", sp, (x, y), z, H, rot, c, collide=True):
            ob["mt_source"] = src
        n += 1
    # far belt outside the playable bounds: render-only grass ring and a tree line for the horizon seen in
    # frames 061-073 (birches, conifers to the east in the drone photo); assumed placement, no collision
    R = 90.0
    ring_o = [(x0 - R, y0 - R), (x1 + R, y0 - R), (x1 + R, y1 + R), (x0 - R, y1 + R)]
    ring_i = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    V = [(x, y, -0.01) for x, y in ring_o + ring_i]
    F = [(k, (k + 1) % 4, 4 + (k + 1) % 4, 4 + k) for k in range(4)]
    make_mesh("ENV_Far_Grass", np.array(V, float), F, ["grass"], collection=c, mode="none")
    far = 0
    for k in range(600):
        if far >= 130:
            break
        side = k % 4
        t = rng.uniform(0, 1)
        dpt = rng.uniform(2.0, 40.0)
        x, y = [(x0 + t * (x1 - x0), y0 - dpt), (x1 + dpt, y0 + t * (y1 - y0)),
                (x0 + t * (x1 - x0), y1 + dpt), (x0 - dpt, y0 + t * (y1 - y0))][side]
        sp = "S" if (side == 1 and rng.random() < 0.6) or rng.random() < 0.2 else "B"
        H = float(rng.uniform(10, 19)) if sp == "B" else float(rng.uniform(8, 14))
        for ob in place_tree(f"ENV_FarTree_{far:02d}", sp, (x, y), -0.01, H, float(rng.uniform(0, 6.28)), c,
                             collide=False):
            ob["mt_source"] = "assumed_far"
        far += 1
    print(f"  trees: {n} placed ({len(extra)} assumed outside the drone photo), far belt {far}")


def bounds(m, c):
    x0, y0, x1, y1 = m.world.bounds
    parts = []
    t = 0.5
    for (cx, cy, sx, sy) in (((x0 + x1) / 2, y0 + 1.0, x1 - x0, t), ((x0 + x1) / 2, y1 - 1.0, x1 - x0, t),
                              (x0 + 1.0, (y0 + y1) / 2, t, y1 - y0), (x1 - 1.0, (y0 + y1) / 2, t, y1 - y0)):
        v, f = box(cx, cy, -2.0, sx, sy, 10.0)
        parts.append((v, f, 0))
    V, F, M = merge(parts)
    make_mesh("Bounds_Collision", V, F, ["invisible"], M, c, mode="convex_parts", hide_pause=True)


def guides(m, c):
    """Plan lines as curve guides (not exported, sk8_guide)."""
    for k, v in m.L.items():
        pts = v["pts"]
        cu = bpy.data.curves.new(f"GUIDE_{k}", "CURVE")
        cu.dimensions = "3D"
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for i, (x, y) in enumerate(pts):
            sp.points[i].co = (x, y, 0.0, 1.0)
        sp.use_cyclic_u = bool(v["closed"])
        ob = bpy.data.objects.new(f"GUIDE_{k}", cu)
        ob["sk8_guide"] = 1
        ob.hide_render = True
        c.objects.link(ob)
    c.hide_render = True


def cameras(P, c):
    """Cameras for the photo comparisons (map/qa/compare); not exported (hide_render on the objects)."""
    pass


# ------------------------------------------------------------------------------------------------
# scale check layer (A-002): people of known height and a board of known length, never exported
SCALE_SPOTS = [
    # name, figure positions (x, y), facing (degrees, 0 = +X), board (x, y, yaw) or None
    ("R1", [(15.5, 22.7), (16.2, 22.7), (16.9, 22.7)], 90, (17.7, 22.6, 0)),
    ("Bowl_Q2", [(10.4, 13.9), (11.1, 13.7), (11.8, 13.5)], 233, (12.4, 14.4, 40)),
    ("Bench_D1_F1", [(1.5, 23.7), (1.5, 24.5), (1.5, 25.3)], 180, (1.6, 26.2, 90)),
    ("Hoop_H4", [(6.2, 8.5), (6.9, 8.3), (7.6, 8.5)], 90, (5.6, 8.9, 20)),
    ("R4_R5", [(22.6, -6.2), (23.3, -6.2), (24.0, -6.2)], 90, (24.8, -6.3, 0)),
    ("Spawn", [(3.2, 21.1)], 0, "spawn"),
]
SCALE_HEIGHTS = (1.70, 1.80, 1.90)
SCALE_COLORS = {1.70: (0.20, 0.35, 0.75, 1), 1.80: (0.85, 0.40, 0.10, 1), 1.90: (0.15, 0.55, 0.25, 1),
                "board": (0.10, 0.10, 0.10, 1)}


def _tube(bm, pts, radii, seg=12, depth_scale=1.0, cap=True):
    """Tapered tube through 3D points with elliptic rings (radius r across, r*depth_scale front-back)."""
    import bmesh  # noqa: F401
    from mathutils import Vector
    pts = [Vector(p) for p in pts]
    rings = []
    for i, (p, r) in enumerate(zip(pts, radii)):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        side = Vector((1, 0, 0)) if abs(t.x) < 0.9 else Vector((0, 1, 0))
        a = (side - t * side.dot(t)).normalized()
        b = t.cross(a)
        rings.append([bm.verts.new(p + a * (r * math.cos(2 * math.pi * k / seg))
                                   + b * (r * depth_scale * math.sin(2 * math.pi * k / seg))) for k in range(seg)])
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(seg):
            bm.faces.new((r0[k], r0[(k + 1) % seg], r1[(k + 1) % seg], r1[k]))
    if cap:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])


def _ellipsoid(bm, c, r, seg=12, rings=8):
    from mathutils import Vector
    top = bm.verts.new(Vector((c[0], c[1], c[2] + r[2])))
    bot = bm.verts.new(Vector((c[0], c[1], c[2] - r[2])))
    rows = []
    for i in range(1, rings):
        th = math.pi * i / rings
        rows.append([bm.verts.new(Vector((c[0] + r[0] * math.sin(th) * math.cos(2 * math.pi * k / seg),
                                          c[1] + r[1] * math.sin(th) * math.sin(2 * math.pi * k / seg),
                                          c[2] + r[2] * math.cos(th)))) for k in range(seg)])
    for k in range(seg):
        bm.faces.new((top, rows[0][k], rows[0][(k + 1) % seg]))
        bm.faces.new((bot, rows[-1][(k + 1) % seg], rows[-1][k]))
    for r0, r1 in zip(rows, rows[1:]):
        for k in range(seg):
            bm.faces.new((r0[k], r1[k], r1[(k + 1) % seg], r0[(k + 1) % seg]))


def person_mesh(H):
    """Standing person of height H (m), facing +X, feet on z = 0. Segment ratios after Drillis & Contini."""
    import bmesh
    bm = bmesh.new()
    _ellipsoid(bm, (0.004 * H, 0, 0.936 * H), (0.054 * H, 0.043 * H, 0.064 * H))            # head
    _tube(bm, [(0, 0, 0.862 * H), (0, 0, 0.885 * H)], [0.030 * H] * 2)                         # neck
    lv = [0.520, 0.560, 0.620, 0.700, 0.770, 0.818, 0.862]
    hw = [0.096, 0.092, 0.080, 0.088, 0.104, 0.112, 0.034]
    hd = [0.058, 0.056, 0.050, 0.060, 0.062, 0.052, 0.030]
    _tube(bm, [(0, 0, z * H) for z in lv], [w * H for w in hw], seg=16, depth_scale=1.0)
    bm.verts.ensure_lookup_table()
    # flatten the torso front-back: scale x of the last 16*len(lv) verts by depth/width per ring
    vs = bm.verts[-16 * len(lv):]
    for i, (w, d) in enumerate(zip(hw, hd)):
        for v in vs[i * 16:(i + 1) * 16]:
            v.co.x *= d / w
    for side in (-1, 1):
        y = side * 0.048 * H
        _tube(bm, [(0, y, 0.530 * H), (0.005 * H, y, 0.285 * H), (0, y * 0.95, 0.045 * H)],
              [0.050 * H, 0.031 * H, 0.020 * H])                                                  # leg
        _ellipsoid(bm, (0.045 * H, y * 0.95, 0.022 * H), (0.078 * H, 0.030 * H, 0.024 * H), seg=10, rings=5)
        ys = side * 0.112 * H
        _tube(bm, [(0, ys, 0.812 * H), (-0.004 * H, ys * 1.08, 0.630 * H), (0.012 * H, ys * 1.10, 0.485 * H)],
              [0.030 * H, 0.023 * H, 0.017 * H])                                                  # arm
        _ellipsoid(bm, (0.014 * H, ys * 1.11, 0.435 * H), (0.018 * H, 0.010 * H, 0.052 * H), seg=8, rings=5)
    me = bpy.data.meshes.new(f"SCALE_Person_{H:.2f}")
    bm.to_mesh(me)
    bm.free()
    for poly in me.polygons:
        poly.use_smooth = True
    return me


def board_mesh():
    """Skateboard: deck 0.80 x 0.205 m with kicktails, two trucks, four 53 mm wheels; along +X, wheels on z = 0."""
    import bmesh
    from mathutils import Vector
    bm = bmesh.new()
    L, W, T, tail, kick = 0.80, 0.205, 0.012, 0.15, 0.055
    zd = 0.053 + 0.045                       # wheel diameter + truck height: deck bottom
    xs = np.linspace(-L / 2, L / 2, 33)
    z = np.where(np.abs(xs) > L / 2 - tail, kick * (np.clip(np.abs(xs) - (L / 2 - tail), 0, None) / tail) ** 1.4, 0.0)
    halfw = np.where(np.abs(xs) > L / 2 - 0.10, W / 2 * np.sqrt(np.clip(1 - ((np.abs(xs) - (L / 2 - 0.10)) / 0.10) ** 2, 0.05, 1)), W / 2)
    rows = []
    for x, zz, hw_ in zip(xs, z, halfw):
        rows.append([bm.verts.new(Vector((x, yy, zd + zz + dz))) for yy, dz in
                     ((-hw_, 0), (hw_, 0), (hw_, T), (-hw_, T))])
    for r0, r1 in zip(rows, rows[1:]):
        for k in range(4):
            bm.faces.new((r0[k], r0[(k + 1) % 4], r1[(k + 1) % 4], r1[k]))
    bm.faces.new(list(reversed(rows[0])))
    bm.faces.new(rows[-1])
    for xt in (-0.18, 0.18):                 # wheelbase 0.36 m
        _tube(bm, [(xt, -0.08, 0.0265), (xt, 0.08, 0.0265)], [0.008, 0.008], seg=8)       # axle
        _tube(bm, [(xt, 0, 0.0265), (xt, 0, zd)], [0.022, 0.018], seg=8)                   # hanger and base
        for yw in (-0.095, 0.095):
            _tube(bm, [(xt, yw - 0.016, 0.0265), (xt, yw + 0.016, 0.0265)], [0.0265, 0.0265], seg=16)
    me = bpy.data.meshes.new("SCALE_Board_0.80")
    bm.to_mesh(me)
    bm.free()
    return me


def scale_layer(ground, c):
    """People of 1.70 / 1.80 / 1.90 m and a 0.80 m board next to the rail, bowl, bench and fence, hoop,
    lower rails and the spawn. Guides only: sk8_guide and hide_render, so ReSkate Studio skips them."""
    c.hide_render = True
    mats = {}
    for key, col in SCALE_COLORS.items():
        m = bpy.data.materials.new(f"SCALE_{key}")
        m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = col
        m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.6
        m.diffuse_color = col
        mats[key] = m
    meshes = {}
    for H in SCALE_HEIGHTS:
        meshes[H] = person_mesh(H)
        meshes[H].materials.append(mats[H])
    board = board_mesh()
    board.materials.append(mats["board"])
    spawn = bpy.data.objects.get("spawn")

    def put(name, me, x, y, yaw_deg):
        ob = bpy.data.objects.new(name, me)
        ob.location = (x, y, float(ground.z(np.array([[x, y]]))[0]))
        ob.rotation_euler = (0, 0, math.radians(yaw_deg))
        ob["sk8_guide"] = 1
        ob.hide_render = True
        c.objects.link(ob)
        return ob

    for spot, figs, yaw, brd in SCALE_SPOTS:
        hs = SCALE_HEIGHTS if len(figs) == 3 else (1.80,)
        for (x, y), H in zip(figs, hs):
            put(f"SCALE_{spot}_Person_{H:.2f}", meshes[H], x, y, yaw)
        if brd == "spawn" and spawn is not None:
            b = put(f"SCALE_{spot}_Board", board, spawn.location.x, spawn.location.y,
                    math.degrees(spawn.rotation_euler.z) + 90)
        elif brd:
            put(f"SCALE_{spot}_Board", board, *brd)


def apply_manual_edits(c_manual):
    """Hand-made edits kept apart from the generator (map/manual/*.blend, see map/manual/README.md).

    Every object of a manual file is appended after the generated scene, in file name order:
      * same name as a generated object -> the generated object is replaced (keeps its collection),
      * name starting with DELETE_<name>  -> the generated object <name> is removed (marker not kept),
      * any other name                     -> added to the collection 90_Manual.
    Materials, textures and ReSkate settings come with the appended objects.
    """
    folder = ROOT / "map" / "manual"
    files = sorted(folder.glob("*.blend")) if folder.is_dir() else []
    log = []
    for f in files:
        with bpy.data.libraries.load(str(f), link=False) as (src, dst):
            names = list(src.objects)
            dst.objects = list(names)
        for name, ob in zip(names, dst.objects):
            if ob is None:
                continue
            if name.startswith("DELETE_"):
                target = bpy.data.objects.get(name[len("DELETE_"):])
                if target is not None:
                    bpy.data.objects.remove(target, do_unlink=True)
                    log.append(f"{f.name}: removed {name[len('DELETE_'):]}")
                bpy.data.objects.remove(ob, do_unlink=True)
                continue
            old = bpy.data.objects.get(name)
            if old is not None and old is not ob:
                cols = list(old.users_collection)
                bpy.data.objects.remove(old, do_unlink=True)
                ob.name = name
                for col in cols:
                    col.objects.link(ob)
                log.append(f"{f.name}: replaced {name}")
            else:
                c_manual.objects.link(ob)
                log.append(f"{f.name}: added {ob.name}")
    # appended materials that share a generated material's name ("concrete.001") use the generated one,
    # so the scene keeps one material per surface; new materials keep their own, packed images are written out
    import re
    for ob in bpy.data.objects:
        for slot in ob.material_slots:
            m = slot.material
            if m is None:
                continue
            base = re.sub(r"\.\d{3}$", "", m.name)
            if base != m.name and base in bpy.data.materials:
                slot.material = bpy.data.materials[base]
    for m in list(bpy.data.materials):
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
    tex_dir = ROOT / "map" / "textures" / "manual"
    for img in bpy.data.images:
        if img.packed_file is None:
            continue
        ext = ".jpg" if img.file_format == "JPEG" else ".png"
        tex_dir.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", img.name)
        if not name.lower().endswith(ext):
            name += ext
        (tex_dir / name).write_bytes(img.packed_file.data)
        img.unpack(method="REMOVE")
        img.filepath = "//textures/manual/" + name
        log.append(f"texture written: textures/manual/{name}")
    bpy.context.scene["mytishchi_manual_edits"] = "\n".join(log)
    for line in log:
        print("manual edit:", line)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    out = ROOT / "map" / "Mytishchi.blend"
    if "--out" in argv:
        out = Path(argv[argv.index("--out") + 1]).resolve()
    build(out)
