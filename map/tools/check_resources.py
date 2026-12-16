"""External-resource check of a scene before the Studio build (A-002).

Run with Blender's own Python, no add-on needed:
    blender --background --factory-startup --python map/tools/check_resources.py -- map/Mytishchi.blend [report.json]
or with the bpy module:
    python map/tools/check_resources.py map/Mytishchi.blend [report.json]

Fails (exit 1) when an image used by a material is missing, has an absolute path, lies outside the
repository's map/textures folder or is packed from elsewhere, or when the scene has a global unit scale
other than 1. Lists every image with its size so a build log shows what goes into the mod.
"""
import json
import sys
from pathlib import Path

import bpy


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    blend = Path(argv[0]).resolve()
    out = Path(argv[1]) if len(argv) > 1 else None
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    tex_dir = (blend.parent / "textures").resolve()
    rep = {"scene": blend.name, "images": [], "problems": []}
    sc = bpy.context.scene
    if abs(sc.unit_settings.scale_length - 1.0) > 1e-9:
        rep["problems"].append(f"unit scale_length = {sc.unit_settings.scale_length}, expected 1")
    used = set()
    for m in bpy.data.materials:
        if m.users and m.node_tree:
            for n in m.node_tree.nodes:
                if n.type == "TEX_IMAGE" and n.image:
                    used.add(n.image.name)
    for img in bpy.data.images:
        if img.name not in used:
            continue
        raw = img.filepath
        absp = Path(bpy.path.abspath(raw)).resolve() if raw else None
        item = {"image": img.name, "path": raw, "packed": bool(img.packed_file)}
        if not raw:
            rep["problems"].append(f"{img.name}: generated image without a file")
        elif not raw.startswith("//"):
            rep["problems"].append(f"{img.name}: absolute path {raw}")
        elif absp is None or not absp.exists():
            rep["problems"].append(f"{img.name}: file missing ({raw})")
        else:
            try:
                absp.relative_to(tex_dir)
            except ValueError:
                rep["problems"].append(f"{img.name}: outside map/textures ({raw})")
            item["bytes"] = absp.stat().st_size
            item["size"] = list(img.size)
        rep["images"].append(item)
    rep["ok"] = not rep["problems"]
    rep["images_used"] = len(rep["images"])
    rep["bytes_total"] = sum(i.get("bytes", 0) for i in rep["images"])
    txt = json.dumps(rep, ensure_ascii=False, indent=1)
    if out:
        out.write_text(txt, encoding="utf-8")
    print(f"check_resources: {blend.name}: {rep['images_used']} images, {rep['bytes_total']} bytes, "
          f"{len(rep['problems'])} problems")
    for p in rep["problems"]:
        print("  PROBLEM", p)
    sys.exit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
