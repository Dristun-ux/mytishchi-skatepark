"""Render check views of map/Mytishchi.blend with Cycles (CPU, headless).

python map/tools/render_views.py [view ...]   (bpy module)  -> map/qa/renders/<view>.png
Views: name -> (camera location, look-at point, focal length mm).
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
VIEWS = {
    "overview_nw": ((-8.0, 34.0, 18.0), (17.0, 10.0, 0.5), 24),
    "overview_se": ((44.0, -20.0, 16.0), (18.0, 6.0, 0.5), 24),
    "pocket_spine": ((6.0, 21.5, 3.2), (14.5, 13.5, 0.9), 22),
    "funbox_volcano": ((24.5, 18.5, 3.0), (17.0, 11.0, 1.0), 24),
    "lwall_eurogap": ((34.0, 4.0, 2.6), (31.5, 13.0, 1.0), 24),
    "lower_street": ((10.0, -14.5, 2.4), (24.0, -3.5, 0.8), 24),
    "court": ((-10.0, -1.0, 4.0), (4.0, 7.0, 0.3), 24),
    "north_strip": ((26.0, 25.5, 3.0), (14.0, 23.0, 0.8), 24),
    "top": ((13.0, 5.0, 80.0), (13.0, 5.01, 0.0), 30),
}


def setup(samples=24, res=(1280, 720)):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    try:
        sc.cycles.use_denoising = True
    except Exception:
        pass
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    world = bpy.data.worlds.new("QA_World") if not sc.world else sc.world
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.62, 0.72, 0.85, 1)
    bg.inputs["Strength"].default_value = 0.9
    sun_d = bpy.data.lights.new("QA_Sun", "SUN")
    sun_d.energy = 3.5
    sun_d.angle = math.radians(2)
    sun = bpy.data.objects.new("QA_Sun", sun_d)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
    sc.collection.objects.link(sun)
    sc.view_settings.view_transform = "AgX" if "AgX" in [v for v in ("AgX",)] else "Standard"
    return sc


def render(name, loc, target, lens, outdir):
    sc = bpy.context.scene
    cam_d = bpy.data.cameras.new("QA_Cam_" + name)
    cam_d.lens = lens
    cam_d.clip_end = 500
    cam = bpy.data.objects.new("QA_Cam_" + name, cam_d)
    sc.collection.objects.link(cam)
    cam.location = loc
    d = Vector(target) - Vector(loc)
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    sc.render.filepath = str(outdir / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def main(names, blend=ROOT / "map" / "Mytishchi.blend", outdir=ROOT / "map" / "qa" / "renders", samples=24):
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    for c in bpy.data.collections:
        if c.name.startswith("95_Guides"):
            c.hide_render = True
    for ob in bpy.data.objects:   # collision-only objects are not drawn in game
        if ob.type == "MESH" and ob.data.materials and all(
                (m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            ob.hide_render = True
    setup(samples)
    outdir.mkdir(parents=True, exist_ok=True)
    for n in names:
        loc, tgt, lens = VIEWS[n]
        render(n, loc, tgt, lens, outdir)


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if a in VIEWS] or list(VIEWS)
    main(names)
