"""Portable preview of the map: map/preview/Mytishchi_preview.glb.

Only for looking at the park in any glTF viewer (Windows 3D Viewer, Blender, three.js
editor ...). It is NOT a ReSkate map or mod: the mod is built by ReSkate Studio from
Mytishchi.blend (see map/README.md). Collision proxies, invisible panels, guides,
spawn and travel points are left out; textures are embedded as JPEG.
The exporter prints "Draco/MeshOptimizer is not available" with the bpy wheel: harmless,
no mesh compression is used.

    python map/tools/export_preview.py [scene.blend] [out.glb]
"""
import sys
from pathlib import Path

import bpy

MAP = Path(__file__).resolve().parents[1]
blend = Path(sys.argv[1]) if len(sys.argv) > 1 else MAP / "Mytishchi.blend"
out = Path(sys.argv[2]) if len(sys.argv) > 2 else MAP / "preview" / "Mytishchi_preview.glb"
out.parent.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=str(blend))


def invisible(ob):
    return any(s.material is not None and s.material.get("sk8_material", {}).get("invisible", 0)
               for s in ob.material_slots)


keep = []
for ob in bpy.data.objects:
    ok = (ob.type == "MESH" and not ob.hide_render and not ob.name.startswith("GUIDE_")
          and not ob.name.endswith("_Collision") and not invisible(ob))
    ob.hide_set(False)
    ob.select_set(ok)
    if ok:
        keep.append(ob)

bpy.ops.export_scene.gltf(
    filepath=str(out),
    export_format="GLB",
    use_selection=True,
    export_apply=True,
    export_yup=True,
    export_cameras=False,
    export_lights=False,
    export_extras=False,
    export_image_format="JPEG",
    export_jpeg_quality=85,
)
tris = sum(sum(len(p.vertices) - 2 for p in ob.data.polygons) for ob in keep)
print(f"preview: {out} objects={len(keep)} tris={tris} size={out.stat().st_size / 1e6:.2f} MB")
