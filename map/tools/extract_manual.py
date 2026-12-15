"""Turn an edited copy of the map into a small manual-edit file for map/manual/.

    python map/tools/extract_manual.py lesha/inbox/2026-12-20_bench.blend
    python map/tools/extract_manual.py lesha/inbox/2026-12-20_bench.blend --name 20_lesha_bench --ref map/Mytishchi.blend

The edited file is a copy of download/Mytishchi_Blender.blend (or map/Mytishchi.blend) changed in Blender.
Every object is compared with the reference scene by name: transform, mesh or curve points, materials,
modifiers and ReSkate settings (sk8_*). The result map/manual/<name>.blend keeps only
  * changed objects (same name: they replace the generated ones on the next build),
  * new objects (added to the collection 90_Manual),
  * an empty DELETE_<name> for every generated object missing from the edited copy.
Nothing else is changed. The list of findings is printed and written next to the result as <name>.txt.
Then rebuild: map/build.sh (or python map/generator/build_scene.py).
"""
import hashlib
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]


def signature(ob):
    h = hashlib.sha1()
    h.update(ob.type.encode())
    h.update((ob.parent.name if ob.parent else "").encode())
    h.update(repr([round(v, 4) for row in ob.matrix_world for v in row]).encode())
    h.update(repr([s.material.name if s.material else "" for s in ob.material_slots]).encode())
    h.update(repr([(m.type, m.name) for m in ob.modifiers]).encode())
    h.update(repr(sorted((k, repr(ob[k].to_dict() if hasattr(ob[k], "to_dict") else ob[k]))
                         for k in ob.keys() if not k.startswith("_"))).encode())
    h.update(repr(ob.hide_render).encode())
    d = ob.data
    if ob.type == "MESH":
        import numpy as np
        co = np.empty(len(d.vertices) * 3)
        d.vertices.foreach_get("co", co)
        h.update(np.round(co, 4).tobytes())
        idx = np.empty(sum(len(p.vertices) for p in d.polygons), dtype=np.int64)
        d.polygons.foreach_get("vertices", idx) if len(idx) else None
        h.update(idx.tobytes())
    elif ob.type == "CURVE":
        for sp in d.splines:
            pts = sp.bezier_points if sp.type == "BEZIER" else sp.points
            h.update(repr([tuple(round(c, 4) for c in p.co) for p in pts]).encode())
        h.update(repr((round(d.bevel_depth, 4), d.bevel_resolution)).encode())
    elif d is not None and hasattr(d, "energy"):
        h.update(repr((d.type, round(d.energy, 3), tuple(round(c, 3) for c in d.color))).encode())
    return h.hexdigest()


def scene_signatures(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    return {ob.name: signature(ob) for ob in bpy.data.objects}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 1
    edited = Path(argv[0]).resolve()
    ref = ROOT / "map" / "Mytishchi.blend"
    name = None
    if "--ref" in argv:
        ref = Path(argv[argv.index("--ref") + 1]).resolve()
    if "--name" in argv:
        name = argv[argv.index("--name") + 1]
    if name is None:
        name = "50_" + edited.stem
    out = ROOT / "map" / "manual" / f"{name}.blend"

    ref_sig = scene_signatures(ref)
    bpy.ops.wm.open_mainfile(filepath=str(edited))
    keep, report = set(), []
    for ob in bpy.data.objects:
        if ob.name not in ref_sig:
            keep.add(ob.name)
            report.append(f"new      {ob.name}")
        elif ref_sig[ob.name] != signature(ob):
            keep.add(ob.name)
            report.append(f"changed  {ob.name}")
    missing = sorted(set(ref_sig) - {ob.name for ob in bpy.data.objects})
    for ob in list(bpy.data.objects):
        if ob.name not in keep:
            bpy.data.objects.remove(ob, do_unlink=True)
    col = bpy.data.collections.get("90_Manual") or bpy.data.collections.new("90_Manual")
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    for n in missing:
        marker = bpy.data.objects.new("DELETE_" + n, None)
        col.objects.link(marker)
        report.append(f"deleted  {n}")
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    if not report:
        print("no differences from", ref)
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True, copy=True)
    text = f"source: {edited.name}\nreference: {ref.name}\n" + "\n".join(report) + "\n"
    out.with_suffix(".txt").write_text(text, encoding="utf-8")
    print(text)
    print("written", out)
    return 0


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    sys.exit(main(args))
