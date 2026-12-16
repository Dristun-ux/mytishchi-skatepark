"""Acceptance sheets of QA-02: for each reference frame the photo, a render from the same camera, a 50 %
overlay, a close-up of photo and render, the camera status and the per-object status.

    python map/tools/acceptance.py [frame ...]      -> map/qa/acceptance/<frame>.jpg and README.md

Cameras come from map/qa/compare/cameras_solved.json ("calibrated": pose, focal, k1 solved by camcal.py or
camtransfer.py) or, when a frame is not calibrated, from the "guess"/"manual" camera of cameras.json, which
is set by eye; such a sheet is an estimate only. Mural regions keep their baked photo texture.
"""
import importlib.util
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "map" / "tools"))
spec = importlib.util.spec_from_file_location("camcal", ROOT / "map" / "tools" / "camcal.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
import render_views as rv  # noqa: E402

OUT = ROOT / "map" / "qa" / "acceptance"
CMP = ROOT / "map" / "qa" / "compare"
FRAMES = ["014", "020", "026", "036", "037", "058", "063", "073", "084", "089"]

# close-up box per frame (fractions of the frame: x0, y0, x1, y1) and the per-object statuses after review
CLOSE = {
    "014": (0.0, 0.45, 0.45, 1.0), "020": (0.50, 0.30, 1.0, 0.85), "026": (0.0, 0.45, 0.6, 1.0),
    "036": (0.55, 0.55, 1.0, 1.0), "037": (0.35, 0.15, 0.85, 0.65), "058": (0.55, 0.40, 1.0, 0.95),
    "063": (0.30, 0.35, 0.80, 1.0), "073": (0.0, 0.55, 0.6, 1.0), "084": (0.30, 0.40, 0.75, 0.75),
    "089": (0.0, 0.55, 0.55, 1.0),
}
STATUS = json.loads((ROOT / "map" / "qa" / "acceptance_status.json").read_text(encoding="utf-8")) \
    if (ROOT / "map" / "qa" / "acceptance_status.json").exists() else {}


def camera_for(key, cfg, solved):
    W, H = Image.open(ROOT / cfg["file"]).size
    s = solved.get(key, {})
    if s.get("mode") == "calibrated":
        cam = cc.from_json(s)
        how = f"калибровка: f {s['focal_px']:.0f} px, k1 {s['k1']:.3f}, RMS {s['rms_px']:.1f} px, точек {s['n_points']}"
        if s.get("from"):
            how += " (автоперенос с " + ", ".join(s["from"]) + ")"
        return cam, how, s["rms_px"]
    g = cfg.get("guess") or cfg.get("manual")
    return cc.guess_cam(g, W, H), "камера на глаз (не откалибрована)", None


def render(cam, W, H, path):
    sc = bpy.context.scene
    rv_scene = rv.setup(samples=24, res=(W, H)) if "QA_Sun" not in bpy.data.objects else sc
    cam_d = bpy.data.cameras.new("ACC")
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.sensor_width = 36.0
    cam_d.lens = cam["f"] * 36.0 / W
    cam_d.clip_start = 0.05
    cam_d.clip_end = 1000
    ob = bpy.data.objects.new("ACC", cam_d)
    rv_scene.collection.objects.link(ob)
    Rw = cam["R"].T @ np.diag([1.0, -1.0, -1.0])
    C = -cam["R"].T @ cam["t"]
    M = Matrix.Identity(4)
    for i in range(3):
        for j in range(3):
            M[i][j] = Rw[i, j]
        M[i][3] = C[i]
    ob.matrix_world = M
    rv_scene.camera = ob
    rv_scene.render.resolution_x, rv_scene.render.resolution_y = W, H
    rv_scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(ob)
    return cc.distort_image(Image.open(path).convert("RGB"), cam)


def font(n):
    return ImageFont.truetype(cc.FONT, n)


def sheet(key, cfg, photo, rend, how, st):
    W, H = photo.size
    s = 900 / W
    w, h = 900, int(H * s)
    ph, rd = photo.resize((w, h)), rend.resize((w, h))
    ov = Image.blend(ph, rd, 0.5)
    x0, y0, x1, y1 = CLOSE.get(key, (0.33, 0.33, 0.66, 0.66))
    box = (int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H))
    cw = 450
    ch = int(cw * (box[3] - box[1]) / (box[2] - box[0]))
    cp, cr = photo.crop(box).resize((cw, ch)), rend.crop(box).resize((cw, ch))
    lines = [f"{key}  {cfg['file']}", how, "статус: " + st.get("overall", "—")] + \
            [f"  {k}: {v}" for k, v in st.get("objects", {}).items()] + \
            ([("заметка: " + st["note"])] if st.get("note") else [])
    th = 22 * len(lines) + 12
    S = Image.new("RGB", (1800, h + max(h, ch) + th), (20, 20, 22))
    S.paste(ph, (0, 0))
    S.paste(rd, (900, 0))
    S.paste(ov, (0, h))
    S.paste(cp, (900, h))
    S.paste(cr, (1350, h))
    d = ImageDraw.Draw(S)
    for (x, y, t) in ((6, 4, "фото"), (906, 4, "рендер той же камерой"), (6, h + 4, "наложение 50 %"),
                      (906, h + 4, "крупно: фото"), (1356, h + 4, "крупно: рендер")):
        d.rectangle([x - 4, y - 2, x + 9 * len(t) + 4, y + 18], fill=(0, 0, 0))
        d.text((x, y), t, fill=(255, 230, 120), font=font(14))
    # close-up box on the overlay
    d.rectangle([box[0] * s, h + box[1] * s, box[2] * s, h + box[3] * s], outline=(255, 230, 120), width=2)
    y = h + max(h, ch) + 6
    for i, t in enumerate(lines):
        d.text((8, y + 22 * i), t, fill=(255, 255, 255) if i else (255, 230, 120), font=font(16))
    OUT.mkdir(parents=True, exist_ok=True)
    S.save(OUT / f"{key}.jpg", quality=86)


def main(keys):
    cc.open_scene()
    cfgs = json.loads((CMP / "cameras.json").read_text(encoding="utf-8"))
    solved = json.loads((CMP / "cameras_solved.json").read_text(encoding="utf-8"))
    rows = []
    for key in keys:
        cfg = cfgs[key]
        photo = Image.open(ROOT / cfg["file"]).convert("RGB")
        cam, how, rms = camera_for(key, cfg, solved)
        tmp = ROOT / "map" / "build" / f"acc_{key}.png"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        rend = render(cam, photo.size[0], photo.size[1], tmp).resize(photo.size)
        st = STATUS.get(key, {})
        sheet(key, cfg, photo, rend, how, st)
        rows.append((key, cfg["file"], how, st.get("overall", "—")))
        print(key, how, st.get("overall", "—"))
    md = ["# Приёмка по кадрам (QA-02)", "",
          "Каждый лист: фото, рендер той же камерой, наложение 50 %, крупный план и статусы объектов.",
          "Статусы: «подтверждено» — совпадает с фото при откалиброванной камере; «оценка» — камера на глаз,",
          "калибровка с большой ошибкой или деталь видна плохо; «не видно» — объекта нет в кадре.",
          "Сборка: `python map/tools/acceptance.py`; статусы — `map/qa/acceptance_status.json`.", "",
          "| Кадр | Файл | Камера | Итог |", "|---|---|---|---|"]
    allkeys = sorted(set(keys) | {p.stem for p in OUT.glob("*.jpg")})
    for key in allkeys:
        cfg = cfgs.get(key, {})
        _, how, _ = camera_for(key, cfg, solved) if cfg else (None, "", None)
        md.append(f"| [{key}]({key}.jpg) | `{cfg.get('file', '')}` | {how} | {STATUS.get(key, {}).get('overall', '—')} |")
    (OUT / "README.md").write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:] or FRAMES)
