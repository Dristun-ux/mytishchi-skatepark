#!/usr/bin/env bash
# One command from a clean clone: environment, scene, checks, previews.
#   map/build.sh            -> map/Mytishchi.blend, map/MytishchiMini.blend, map/qa/*, map/preview/*.glb,
#                              download/Mytishchi_Blender.blend (manual edits from map/manual/*.blend included)
#   map/build.sh --renders  -> also Cycles check renders in map/qa/renders and the mod icon map/icon.png
# Needs Python 3.13 (bpy 5.3.1 wheel). The Studio export and the mod are built on Windows:
#   map\build_windows.cmd -Studio "<ReSkate Studio>" -Game "<skate. folder>" [-Mini] [-Install]
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3.13}
VENV=map/build/venv
LOG=map/build/build.log
mkdir -p map/build
exec > >(tee "$LOG") 2>&1
echo "== $(date -Is) Mytishchi map build"
command -v "$PY" >/dev/null || { echo "ERROR: $PY not found (Python 3.13 is needed for bpy 5.3.1)"; exit 1; }
if [ ! -x "$VENV/bin/python" ]; then "$PY" -m venv "$VENV"; fi
"$VENV/bin/python" -m pip install -q -r map/requirements.txt
"$VENV/bin/python" -c "import bpy, sys; print('bpy', bpy.app.version_string, 'python', sys.version.split()[0])"
echo "== scene"
"$VENV/bin/python" map/generator/build_scene.py
"$VENV/bin/python" map/generator/build_mini.py
echo "== checks (clean process)"
"$VENV/bin/python" map/tools/qa_scene.py map/Mytishchi.blend
"$VENV/bin/python" map/tools/qa_scene.py map/MytishchiMini.blend
"$VENV/bin/python" map/tools/qa_sections.py
"$VENV/bin/python" map/tools/qa_routes.py
"$VENV/bin/python" map/tools/check_resources.py map/Mytishchi.blend map/qa/Mytishchi_resources.json
"$VENV/bin/python" map/tools/check_resources.py map/MytishchiMini.blend map/qa/MytishchiMini_resources.json
echo "== portable preview (glTF viewers only, not a mod)"
"$VENV/bin/python" map/tools/export_preview.py 2>&1 | { grep -v -E "\| INFO:|Draco is not available|MeshOptimizer is not available" || true; }
echo "== download/Mytishchi_Blender.blend (textures packed, link on the main page)"
"$VENV/bin/python" map/tools/make_download.py 2>&1 | { grep -v -E "Read blend" || true; }
if [ "${1:-}" = "--renders" ]; then
  echo "== renders"
  "$VENV/bin/python" map/tools/render_views.py
  "$VENV/bin/python" map/tools/render_scale.py
  "$VENV/bin/python" map/tools/make_icon.py
fi
python3 - <<'PY'
import json, sys
bad = 0
for f in ("map/qa/Mytishchi_report.json", "map/qa/MytishchiMini_report.json"):
    r = json.load(open(f, encoding="utf-8"))
    print(f, "errors:", len(r["errors"]), "warnings:", len(r["warnings"]))
    bad += len(r["errors"])
sys.exit(1 if bad else 0)
PY
echo "== done: map/Mytishchi.blend"
