"""10 cm UV grid check (QA-02): ground materials replaced by a grid drawn in UV space, lines every 10 cm and
bold every metre at the material's tile size, so jumps, stretch and seams show up directly.

    python map/tools/render_uvgrid.py [scene.blend] [label]   -> map/qa/audit/uvgrid_<label>.jpg
"""
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_views as rv  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "map" / "qa" / "audit"
TILE = {"concrete": 3.0, "concrete_street": 3.0, "concrete_dark": 2.0, "wall": 3.0, "wall_graffiti": 4.0}
VIEWS = {
    "pocket_A": ((5.5, 19.5, 3.0), (11.0, 15.0, 0.9), 24),
    "funbox_volcano": ((24.5, 18.5, 3.0), (17.0, 11.0, 1.0), 24),
    "lower_street": ((10.0, -14.5, 2.4), (24.0, -3.5, 0.8), 24),
    "q3_n4": ((19.9, 9.5, 2.2), (19.9, 4.4, 0.6), 26),
}


def grid_material(name, tile):
    m = bpy.data.materials.new("UVGRID_" + name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    uv = nt.nodes.new("ShaderNodeTexCoord")
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = (tile / 0.1, tile / 0.1, 1)
    nt.links.new(uv.outputs["UV"], mul.inputs[0])

    def lines(src, width):
        fr = nt.nodes.new("ShaderNodeVectorMath")
        fr.operation = "FRACTION"
        nt.links.new(src, fr.inputs[0])
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(fr.outputs[0], sep.inputs[0])
        out = []
        for k in ("X", "Y"):
            lt = nt.nodes.new("ShaderNodeMath")
            lt.operation = "LESS_THAN"
            lt.inputs[1].default_value = width
            nt.links.new(sep.outputs[k], lt.inputs[0])
            out.append(lt.outputs[0])
        mx = nt.nodes.new("ShaderNodeMath")
        mx.operation = "MAXIMUM"
        nt.links.new(out[0], mx.inputs[0])
        nt.links.new(out[1], mx.inputs[1])
        return mx.outputs[0]

    fine = lines(mul.outputs[0], 0.08)
    div = nt.nodes.new("ShaderNodeVectorMath")
    div.operation = "SCALE"
    div.inputs["Scale"].default_value = 0.1
    nt.links.new(mul.outputs[0], div.inputs[0])
    bold = lines(div.outputs[0], 0.025)
    mix1 = nt.nodes.new("ShaderNodeMix")
    mix1.data_type = "RGBA"
    mix1.inputs[6].default_value = (0.82, 0.82, 0.80, 1)
    mix1.inputs[7].default_value = (0.25, 0.25, 0.25, 1)
    nt.links.new(fine, mix1.inputs[0])
    mix2 = nt.nodes.new("ShaderNodeMix")
    mix2.data_type = "RGBA"
    nt.links.new(mix1.outputs[2], mix2.inputs[6])
    mix2.inputs[7].default_value = (0.75, 0.10, 0.05, 1)
    nt.links.new(bold, mix2.inputs[0])
    nt.links.new(mix2.outputs[2], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    return m


def main(blend, label):
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    for c in bpy.data.collections:
        if c.name.startswith(("95_Guides", "96_Scale")):
            c.hide_render = True
    for ob in bpy.data.objects:   # collision-only objects (map bounds) are not drawn in game
        if ob.type == "MESH" and ob.data.materials and all(
                (m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            ob.hide_render = True
    grids = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.endswith("_Ground"):
            continue
        for slot in ob.material_slots:
            if slot.material and slot.material.name in TILE:
                n = slot.material.name
                grids.setdefault(n, grid_material(n, TILE[n]))
                slot.link = "OBJECT"
                slot.material = grids[n]
    rv.setup(samples=16, res=(960, 640))
    sc = bpy.context.scene
    tmp = OUT / "_uvgrid_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    for n, (loc, tgt, lens) in VIEWS.items():
        rv.render(n, loc, tgt, lens, tmp)
    from PIL import Image
    ims = [Image.open(tmp / f"{n}.png").convert("RGB") for n in VIEWS]
    S = Image.new("RGB", (960 * 2, 640 * 2), "white")
    for i, im in enumerate(ims):
        S.paste(im, ((i % 2) * 960, (i // 2) * 640))
    S.save(OUT / f"uvgrid_{label}.jpg", quality=85)
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    print("written", OUT / f"uvgrid_{label}.jpg")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(Path(a[0]).resolve() if a else ROOT / "map" / "Mytishchi.blend", a[1] if len(a) > 1 else "current")
