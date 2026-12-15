"""Plot ground triangles in a window (plan view, colour = Z) with plan lines and audit hits.

    python map/tools/debug_mesh_window.py cx cy half out.png [audit.csv]
"""
import csv
import sys
from pathlib import Path

import bpy
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "generator"))
from plan import load_xy  # noqa: E402

cx, cy, hw = map(float, sys.argv[1:4])
out = sys.argv[4]
MAP = Path(__file__).resolve().parents[1]
bpy.ops.wm.open_mainfile(filepath=str(MAP / "Mytishchi.blend"))
fig, ax = plt.subplots(figsize=(10, 10))
for ob in bpy.data.objects:
    if ob.type != "MESH" or not ob.name.endswith("_Ground"):
        continue
    me = ob.data
    co = np.array([ob.matrix_world @ v.co for v in me.vertices])
    me.calc_loop_triangles()
    tri = np.array([t.vertices[:] for t in me.loop_triangles])
    c = co[tri].mean(axis=1)
    sel = (np.abs(c[:, 0] - cx) < hw) & (np.abs(c[:, 1] - cy) < hw)
    if not sel.any():
        continue
    t = tri[sel]
    tp = ax.tripcolor(co[:, 0], co[:, 1], t, co[:, 2], shading="gouraud", cmap="terrain", vmin=-0.2, vmax=1.8)
    ax.triplot(co[:, 0], co[:, 1], t, lw=0.2, color="k", alpha=0.5)
for k, d in load_xy().items():
    p = d["pts"]
    if d["closed"]:
        p = np.vstack([p, p[:1]])
    ax.plot(p[:, 0], p[:, 1], lw=1, color="m" if d["layer"] in ("COPING", "EDGE") else "b")
    m = (np.abs(p[:, 0] - cx) < hw) & (np.abs(p[:, 1] - cy) < hw)
    if m.any():
        q = p[m][0]
        ax.text(q[0], q[1], k, color="m", fontsize=8)
if len(sys.argv) > 5:
    for r in csv.DictReader(open(sys.argv[5], encoding="utf-8-sig"), delimiter=";"):
        x, y = float(r["x"]), float(r["y"])
        if abs(x - cx) < hw and abs(y - cy) < hw:
            ax.plot(x, y, "rx" if r["kind"] == "fold" else "c.", ms=8 if r["kind"] == "fold" else 3)
ax.set_xlim(cx - hw, cx + hw)
ax.set_ylim(cy - hw, cy + hw)
ax.set_aspect("equal")
fig.colorbar(tp, ax=ax, shrink=0.7)
fig.savefig(out, dpi=90, bbox_inches="tight")
