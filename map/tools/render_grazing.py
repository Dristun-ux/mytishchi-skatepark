"""Matte grazing-light renders of the spots named in A-001 / QA-01, for two scenes side by side.

    python map/tools/render_grazing.py before.blend after.blend out.png

Spots: roll-in A (8.836, 21.697) and (7.724, 22.135); Q3 (19.891, 4.367); N4 (33.717, -8.300).
All materials are replaced by one matte grey, the sun is 10 degrees above the horizon and the
render shows the shading of the mesh itself (smooth shading off), so grooves and folds stand out.
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from PIL import Image, ImageDraw

SPOTS = [
    ("A roll-in", (10.6, 21.9, 1.25), (7.9, 21.9, 0.85), 70, (200, -35)),
    ("Q3 (19.89, 4.37)", (19.9, 7.6, 1.3), (19.9, 4.4, 0.65), 65, (170, -10)),
    ("N4 (33.72, -8.30)", (33.0, -5.6, 1.4), (33.9, -8.3, 0.25), 65, (120, -40)),
]


def render(blend, tag, outdir):
    bpy.ops.wm.open_mainfile(filepath=str(Path(blend).resolve()))
    sc = bpy.context.scene
    grey = bpy.data.materials.new("grazing_grey")
    grey.use_nodes = True
    bsdf = grey.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.6, 0.6, 0.6, 1)
    bsdf.inputs["Roughness"].default_value = 1.0
    bpy.context.view_layer.material_override = grey
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for p in ob.data.polygons:
                p.use_smooth = False
        if ob.type == "LIGHT" or ob.name.startswith(("ENV_Tree", "G4_Tree")):
            ob.hide_render = True
    sun = bpy.data.objects.new("graze_sun", bpy.data.lights.new("graze_sun", "SUN"))
    sun.data.energy = 4.0
    sc.collection.objects.link(sun)
    world = bpy.data.worlds.new("graze_world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
    sc.world = world
    cam = bpy.data.objects.new("graze_cam", bpy.data.cameras.new("graze_cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 24
    sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = 800, 520
    outs = []
    for k, (name, loc, look, fov, sun_dir) in enumerate(SPOTS):
        cam.location = loc
        cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.angle = math.radians(fov)
        az, el = math.radians(sun_dir[0]), math.radians(10)
        sun.rotation_euler = (Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el))) * -1
                              ).to_track_quat("-Z", "Y").to_euler()
        p = outdir / f"_graze_{tag}_{k}.png"
        sc.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        outs.append(p)
    return outs


before, after, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
out.parent.mkdir(parents=True, exist_ok=True)
b = render(before, "before", out.parent)
a = render(after, "after", out.parent)
W, H = 800, 520
sheet = Image.new("RGB", (2 * W, len(SPOTS) * (H + 24)), "white")
d = ImageDraw.Draw(sheet)
for k, (name, *_r) in enumerate(SPOTS):
    y = k * (H + 24)
    d.text((6, y + 5), f"{name}: before ({Path(before).name})", fill="black")
    d.text((W + 6, y + 5), f"{name}: after ({Path(after).name})", fill="black")
    sheet.paste(Image.open(b[k]), (0, y + 24))
    sheet.paste(Image.open(a[k]), (W, y + 24))
    b[k].unlink()
    a[k].unlink()
sheet.save(out, quality=88)
print("saved", out)
