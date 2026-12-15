"""Scale check (A-002): renders of the people (1.70 blue, 1.80 orange, 1.90 green) and the 0.80 m board
of the collection 96_Scale from eye height, next to the rail, bowl, bench and fence, hoop, lower rails, spawn.

    python map/tools/render_scale.py [spot ...]   -> map/qa/scale/<spot>.jpg and map/qa/scale/sheet.jpg

The figures are guides (sk8_guide, hide_render) and are never exported; they are switched on only here.
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_views as rv  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "map" / "qa" / "scale"
# camera (x, y, height above the ground under it), look-at (x, y, z), lens mm
VIEWS = {
    "R1": ((16.2, 18.6, 1.60), (16.4, 23.0, 0.95), 30),
    "Bowl_Q2": ((14.6, 17.2, 1.60), (10.6, 12.8, 1.10), 26),
    "Bench_D1_F1": ((5.4, 24.4, 1.60), (0.8, 24.6, 1.90), 30),
    "Hoop_H4": ((6.8, 3.2, 1.60), (7.0, 9.3, 2.10), 26),
    "R4_R5": ((23.0, -12.6, 1.60), (23.3, -6.0, 0.70), 30),
    "Spawn": ((6.8, 21.6, 1.60), (3.2, 20.8, 2.20), 28),
}


_TERRAIN = []


def ground_z(x, y):
    """Top of the riding ground (collections Z*) at x, y; figures, trees and furniture are ignored."""
    from mathutils.bvhtree import BVHTree
    if not _TERRAIN:
        dg = bpy.context.evaluated_depsgraph_get()
        for c in bpy.data.collections:
            if c.name.startswith("Z"):
                for ob in c.objects:
                    if ob.type == "MESH":
                        _TERRAIN.append((ob, BVHTree.FromObject(ob, dg)))
    best = None
    for ob, t in _TERRAIN:
        hit = t.ray_cast(ob.matrix_world.inverted() @ Vector((x, y, 30)), Vector((0, 0, -1)))
        if hit[0] is not None:
            z = (ob.matrix_world @ hit[0]).z
            best = z if best is None else max(best, z)
    return best if best is not None else 0.0


def main(names):
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "map" / "Mytishchi.blend"))
    for c in bpy.data.collections:
        if c.name.startswith("95_Guides"):
            c.hide_render = True
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.data.materials and all(
                (m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            ob.hide_render = True
    sc_coll = bpy.data.collections["96_Scale"]
    rv.setup(samples=32, res=(1200, 800))
    bpy.context.scene.render.image_settings.file_format = "JPEG"
    bpy.context.scene.render.image_settings.quality = 88
    OUT.mkdir(parents=True, exist_ok=True)
    for ob in sc_coll.objects:
        ob.hide_render = True
    sc_coll.hide_render = False
    measure()
    for n in names:
        (cx, cy, ch), tgt, lens = VIEWS[n]
        for ob in sc_coll.objects:
            ob.hide_render = not ob.name.startswith(f"SCALE_{n}_")
        z = ground_z(cx, cy)
        sc = bpy.context.scene
        cam_d = bpy.data.cameras.new("SC_" + n)
        cam_d.lens = lens
        cam = bpy.data.objects.new("SC_" + n, cam_d)
        sc.collection.objects.link(cam)
        cam.location = (cx, cy, z + ch)
        cam.rotation_euler = (Vector(tgt) - cam.location).to_track_quat("-Z", "Y").to_euler()
        sc.camera = cam
        sc.render.filepath = str(OUT / f"{n}.jpg")
        bpy.ops.render.render(write_still=True)
        print("rendered", n)
    sheet(names)


def measure():
    """Heights of the features next to the figures, from the scene (top of the object near a point minus the
    ground beside it). Written to map/qa/scale/scale.json."""
    import json
    import numpy as np

    def top_near(name, x, y, r=0.35):
        ob = bpy.data.objects[name]
        if ob.type == "CURVE":
            pts = [ob.matrix_world @ p.co.to_3d() for s_ in ob.data.splines for p in s_.points]
        else:
            pts = [ob.matrix_world @ v.co for v in ob.data.vertices]
        P = np.array([tuple(p) for p in pts])
        m = np.hypot(P[:, 0] - x, P[:, 1] - y) < r
        if m.any():
            return float(P[m, 2].max())
        from mathutils.bvhtree import BVHTree     # large faces with no vertex near the point
        t = BVHTree.FromObject(ob, bpy.context.evaluated_depsgraph_get())
        hit = t.ray_cast(ob.matrix_world.inverted() @ Vector((x, y, 30)), Vector((0, 0, -1)))
        if hit[0] is not None:
            return float((ob.matrix_world @ hit[0]).z)
        dist = np.hypot(P[:, 0] - x, P[:, 1] - y)          # nearest part of the object
        return float(P[dist < dist.min() + 0.05, 2].max())

    rows = [
        ("R1 верх трубы над землёй", "R1_Grind", (16.3, 23.4), (16.3, 22.6)),
        ("R4 верх трубы над землёй", "R4_Grind", (23.3, -4.9), (23.3, -5.6)),
        ("R5 верх трубы над землёй", "R5_Grind", (23.3, -7.5), (23.3, -6.8)),
        ("D1 сиденье лавки над декой", "D1_Bench_Wood", (0.6, 24.9), (1.4, 24.9)),
        ("F1 верх ограды у лавки D1 над декой", "F1_Fence_Render", (0.0, 24.9), (1.4, 24.9)),
        ("H4 кольцо над кортом", "H4_Ring", (6.9, 9.7), (6.9, 8.6)),
        ("H3 низ щита над кортом", None, None, (6.9, 8.6)),
        ("Q2 коупинг над дном чаши (ближайший к фигурам)", "Q2_Coping_Grind", (11.1, 13.7), (11.1, 13.7)),
        ("U26 сиденье скамейки над землёй", "U26_Bench_Seat", (18.0, 29.5), (18.0, 28.8)),
    ]
    out = {}
    for label, name, at, ground_at in rows:
        if name is None:
            ob = bpy.data.objects["H3_Backboard"]
            zb = min((ob.matrix_world @ v.co).z for v in ob.data.vertices)
            h = zb - ground_z(*ground_at)
        else:
            h = top_near(name, *at) - ground_z(*ground_at)
        out[label] = round(h, 3)
        print(f"{label}: {h:.2f} m")
    out["Доска: длина, база, высота деки"] = [0.80, 0.36, 0.098]
    json.dump(out, open(OUT / "scale.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def sheet(names):
    from PIL import Image, ImageDraw, ImageFont
    import matplotlib
    font = ImageFont.truetype(str(Path(matplotlib.__file__).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf"), 16)
    ims = [Image.open(OUT / f"{n}.jpg") for n in names]
    w, h = 600, 400
    cols = 3
    rows = math.ceil(len(ims) / cols)
    S = Image.new("RGB", (cols * w, rows * h + 40), "white")
    d = ImageDraw.Draw(S)
    d.text((10, 10), "Масштаб: синий 1,70 м, оранжевый 1,80 м, зелёный 1,90 м, доска 0,80 м. Камера на высоте глаз 1,60 м",
           fill="black", font=font)
    for i, (n, im) in enumerate(zip(names, ims)):
        x, y = (i % cols) * w, 40 + (i // cols) * h
        S.paste(im.resize((w, h)), (x, y))
        d.rectangle([x, y, x + 150, y + 22], fill="white")
        d.text((x + 6, y + 3), n, fill="black", font=font)
    S.save(OUT / "sheet.jpg", quality=88)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a in VIEWS] or list(VIEWS)
    main(args)
