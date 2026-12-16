"""Close-up or rider-height render of the scene from a free camera (QA views, map/qa/rider).

    python map/tools/render_closeup.py <out.png> "lx,ly,lz" "tx,ty,tz" <lens_mm> [W H]

Camera at L looking at T (metres, plan axes, Z up), sensor 36 mm, Cycles 24 samples, neutral sun.
Invisible collision panels and the scale layer are hidden (camcal.open_scene).
Rider views of map/qa/rider: see map/qa/rider/README.md for the four camera lines.
"""
import importlib.util
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "map" / "tools"))
spec = importlib.util.spec_from_file_location("camcal", ROOT / "map" / "tools" / "camcal.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
import render_views as rv  # noqa: E402


def main(a):
    out = str(Path(a[0]).resolve())
    L = Vector([float(x) for x in a[1].split(",")])
    T = Vector([float(x) for x in a[2].split(",")])
    lens = float(a[3])
    W = int(a[4]) if len(a) > 4 else 900
    H = int(a[5]) if len(a) > 5 else 500
    cc.open_scene()
    sc = rv.setup(samples=24, res=(W, H))
    cd = bpy.data.cameras.new("Closeup")
    cd.lens = lens
    cd.sensor_width = 36
    cd.clip_start = 0.02
    cd.clip_end = 800
    ob = bpy.data.objects.new("Closeup", cd)
    sc.collection.objects.link(ob)
    ob.location = L
    ob.rotation_euler = (T - L).to_track_quat("-Z", "Y").to_euler()
    sc.camera = ob
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)
    print("render", out)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
