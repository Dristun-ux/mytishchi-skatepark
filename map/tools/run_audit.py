"""Run the QA-01 surface audit (tools/audit_surface.py) with the bpy module and keep a labelled copy.

    python map/tools/run_audit.py [scene.blend] [label]

Writes surface_audit.csv next to the scene (as the audit itself does), copies it to
map/qa/audit/surface_audit_<label>.csv and prints a summary by mesh and kind.
"""
import csv
import runpy
import shutil
import sys
from collections import Counter
from pathlib import Path

import bpy

MAP = Path(__file__).resolve().parents[1]
blend = Path(sys.argv[1]) if len(sys.argv) > 1 else MAP / "Mytishchi.blend"
label = sys.argv[2] if len(sys.argv) > 2 else "current"

bpy.ops.wm.open_mainfile(filepath=str(blend.resolve()))
runpy.run_path(str(MAP / "tools" / "audit_surface.py"), run_name="__main__")

src = blend.resolve().with_name("surface_audit.csv")
out_dir = MAP / "qa" / "audit"
out_dir.mkdir(parents=True, exist_ok=True)
dst = out_dir / f"surface_audit_{label}.csv"
shutil.copyfile(src, dst)
src.unlink()

rows = list(csv.DictReader(dst.open(encoding="utf-8-sig"), delimiter=";"))
c = Counter((r["mesh"], r["kind"]) for r in rows)
print(f"audit {blend.name} -> {dst.relative_to(MAP.parent)}: {len(rows)} rows")
for (mesh, kind), n in sorted(c.items()):
    print(f"  {mesh:22s} {kind:14s} {n}")
