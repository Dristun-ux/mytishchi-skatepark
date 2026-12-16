"""Mod icon (256 x 256 PNG) rendered from the scene itself: an aerial view of the park with the mural
regions shown as plain concrete (the murals are third-party art) and a caption.

    python map/tools/make_icon.py            -> map/icon.png
"""
import importlib.util
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "map" / "tools"))
spec = importlib.util.spec_from_file_location("camcal", ROOT / "map" / "tools" / "camcal.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
import render_views as rv  # noqa: E402


def main():
    out = ROOT / "map" / "icon.png"
    cc.open_scene()
    conc = bpy.data.materials.get("concrete")
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for slot in ob.material_slots:
                if slot.material and slot.material.name.startswith("graffiti_") and conc:
                    slot.material = conc
    sc = rv.setup(samples=32, res=(768, 768))
    cd = bpy.data.cameras.new("Icon")
    cd.lens = 32
    cd.sensor_width = 36
    cd.clip_end = 1000
    cam = bpy.data.objects.new("Icon", cd)
    sc.collection.objects.link(cam)
    target = Vector((22.0, 14.0, 0.5))
    cam.location = Vector((44.0, -10.0, 26.0))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    tmp = ROOT / "map" / "build" / "icon_render.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(tmp)
    bpy.ops.render.render(write_still=True)
    im = Image.open(tmp).convert("RGB").resize((256, 256), Image.LANCZOS)
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 206, 256, 256], fill=(15, 15, 18, 200))
    font = None
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(f).exists():
            font = ImageFont.truetype(f, 22)
            small = ImageFont.truetype(f, 13)
            break
    if font is None:
        font = small = ImageFont.load_default()
    d.text((128, 222), "МЫТИЩИ", font=font, fill=(255, 255, 255), anchor="mm")
    d.text((128, 244), "ЦПКиО skatepark", font=small, fill=(255, 190, 90), anchor="mm")
    im.save(out, optimize=True)
    print("icon", out, im.size)


if __name__ == "__main__":
    main()
