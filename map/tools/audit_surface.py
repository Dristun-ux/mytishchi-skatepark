# Surface audit from Issue #1, comment QA-01 (Codex), kept verbatim below this header.
# Run in Blender:  blender -b --factory-startup --disable-autoexec map/Mytishchi.blend --python map/tools/audit_surface.py
# or with the bpy module:  python map/tools/run_audit.py [scene.blend] [label]
# Writes surface_audit.csv next to the scene; columns: mesh;kind;material;edge;x;y;z;degrees;uv_error;length_m
import bpy, bmesh, csv, math
from pathlib import Path
from collections import Counter
dest = Path(bpy.data.filepath).with_name("surface_audit.csv")
counts = Counter()
with dest.open("w", encoding="utf-8-sig", newline="") as stream:
    w = csv.writer(stream, delimiter=";")
    w.writerow(["mesh","kind","material","edge","x","y","z","degrees","uv_error","length_m"])
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.endswith(("_Ground","_Edge_Steel")):
            continue
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bm.transform(ob.matrix_world)
        bm.normal_update()
        uv = bm.loops.layers.uv.active
        for e in bm.edges:
            mid = (e.verts[0].co + e.verts[1].co) * .5
            m = ""
            angle = err = 0.
            def record(kind):
                counts[ob.name,kind,m] += 1
                w.writerow([ob.name,kind,m,e.index,*[round(x,5) for x in mid],round(angle,2),round(err,5),round(e.calc_length(),5)])
            if len(e.link_faces) != 2:
                if ob.name.endswith("_Edge_Steel"): record("open_or_fork")
                continue
            a,b = e.link_faces
            angle = math.degrees(e.calc_face_angle())
            if not e.is_contiguous: record("winding")
            if a.material_index != b.material_index: continue
            m = ob.material_slots[a.material_index].name
            if m not in ("concrete","concrete_street","wall_graffiti"): continue
            if min(a.normal.z,b.normal.z) > .3 and angle > 60: record("fold")
            if not uv: continue
            def coords(f,v):
                return next(l[uv].uv for l in f.loops if l.vert == v)
            d = [coords(a,v)-coords(b,v) for v in e.verts]
            err = max(abs(v[i]-round(d[0][i])) for v in d for i in range(2))
            if err > .005 and angle < 15: record("uv_smooth")
        bm.free()
for k,n in counts.items(): print(k,n)

