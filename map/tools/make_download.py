"""Self-contained copy of the scene for the download link on the main page.

    python map/tools/make_download.py

Opens map/Mytishchi.blend, packs all textures into the file and saves download/Mytishchi_Blender.blend
(opens in Blender with every texture, no other files needed), plus download/VERSION.txt.
The working scene map/Mytishchi.blend keeps its textures in map/textures for ReSkate Studio.
"""
import datetime
import subprocess
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
# Keep the latest numbered download when rebuilding the base generator.
import re
import runpy
numbered = {int(m[1]):p for p in (ROOT / 'map').glob('Mytishchi_QA*.blend')
            if (m := re.fullmatch(r'Mytishchi_QA([1-9][0-9]*)[.]blend', p.name))}
if numbered:
    bpy.ops.wm.open_mainfile(filepath=str(numbered[max(numbered)]), use_scripts=False)
    runpy.run_path(str(ROOT / 'map' / 'tools' / 'pack_qa.py'))
    raise SystemExit(0)
src = ROOT / "map" / "Mytishchi.blend"
dst_dir = ROOT / "download"
dst_dir.mkdir(exist_ok=True)
dst = dst_dir / "Mytishchi_Blender.blend"

bpy.ops.wm.open_mainfile(filepath=str(src))
bpy.ops.file.pack_all()
sc = bpy.context.scene
bpy.ops.wm.save_as_mainfile(filepath=str(dst), compress=True, copy=True)

tris = 0
for ob in bpy.data.objects:
    if ob.type == "MESH" and not ob.hide_render:
        tris += sum(len(p.vertices) - 2 for p in ob.data.polygons)
try:
    base = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%h %cs"], capture_output=True,
                          text=True, check=True).stdout.strip()
except Exception:
    base = "unknown"
manual = sc.get("mytishchi_manual_edits", "") or "нет"
text = f"""Mytishchi_Blender.blend — карта скейтпарка ЦПКиО Мытищи для Blender 5.3+

Собрано: {datetime.date.today().isoformat()} из map/Mytishchi.blend (последний коммит перед сборкой: {base})
Версия параметров: {sc.get('mytishchi_parameters_version', '?')}
Объектов: {len(bpy.data.objects)}, треугольников в видимых мешах: {tris}
Текстуры упакованы внутрь файла.
Ручные правки из map/manual: {manual}

Это файл для просмотра и правок в Blender. Мод для игры собирает ReSkate Studio из map/Mytishchi.blend
(см. map/README.md). Правки, которые нужно сохранить, кладите в map/manual или в lesha/ (см. lesha/README.md).
"""
(dst_dir / "VERSION.txt").write_text(text, encoding="utf-8")
print(f"download: {dst} {dst.stat().st_size / 1e6:.1f} MB")
