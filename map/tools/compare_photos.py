"""Photo-versus-render comparisons.

For every frame in map/qa/compare/cameras.json the camera is recovered and the scene is rendered from it:
  * "ortho": drone frame 000 aligned to the plan as on atlas sheet 08 (px = x0 + k*X, py = y0 - k*Y);
  * "points": [[X, Y, Z, u, v], ...] world points and their pixels picked on the photo; focal length and
    pose are found with OpenCV solvePnP over a focal grid (principal point in the image centre).
Output: map/qa/compare/<frame>.jpg  (photo | render, then a 50 % overlay with the reprojected points)
and map/qa/compare/cameras_solved.json (focal length, reprojection error, camera position).

python map/tools/compare_photos.py [frame ...]     (bpy module, opencv-python, pillow)
"""
import json
import math
import sys
from pathlib import Path

import bpy
import cv2
import numpy as np
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_views as rv  # noqa: E402

OUT = ROOT / "map" / "qa" / "compare"


def solve(points, W, H):
    P = np.array([p[:3] for p in points], float)
    uv = np.array([p[3:5] for p in points], float)
    best = None
    for f in np.geomspace(0.35 * W, 6.0 * W, 160):
        K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]], float)
        flags = cv2.SOLVEPNP_SQPNP if len(P) >= 3 else cv2.SOLVEPNP_ITERATIVE
        ok, rvec, tvec = cv2.solvePnP(P, uv, K, None, flags=flags)
        if not ok:
            continue
        ok, rvec, tvec = cv2.solvePnP(P, uv, K, None, rvec, tvec, True, cv2.SOLVEPNP_ITERATIVE)
        pr, _ = cv2.projectPoints(P, rvec, tvec, K, None)
        R, _ = cv2.Rodrigues(rvec)
        if np.any((R @ P.T + tvec)[2] <= 0):
            continue
        err = float(np.sqrt(np.mean(np.sum((pr[:, 0] - uv) ** 2, axis=1))))
        if best is None or err < best[0]:
            best = (err, f, rvec, tvec, pr[:, 0])
    return best


def place_camera(R, t, f, W, H, name):
    cam_d = bpy.data.cameras.new(name)
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.sensor_width = 36.0
    cam_d.lens = f * 36.0 / W
    cam_d.clip_end = 1000
    cam = bpy.data.objects.new(name, cam_d)
    bpy.context.scene.collection.objects.link(cam)
    Rw = R.T @ np.diag([1.0, -1.0, -1.0])      # OpenCV camera (x right, y down, z forward) -> Blender
    C = (-R.T @ t).ravel()
    M = Matrix.Identity(4)
    for i in range(3):
        for j in range(3):
            M[i][j] = Rw[i, j]
        M[i][3] = C[i]
    cam.matrix_world = M
    return cam, C


def ortho_camera(spec, W, H, name):
    k = spec["px_per_m"]
    x0, y0 = spec["origin_px"]
    cam_d = bpy.data.cameras.new(name)
    cam_d.type = "ORTHO"
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.ortho_scale = W / k
    cam_d.clip_end = 500
    cam = bpy.data.objects.new(name, cam_d)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = ((W / 2 - x0) / k, (y0 - H / 2) / k, 120.0)
    cam.rotation_euler = (0, 0, 0)
    return cam


def compose(photo, render_png, out, marks=None, note=""):
    a = Image.open(photo).convert("RGB")
    b = Image.open(render_png).convert("RGB").resize(a.size)
    W, H = a.size
    ov = Image.blend(a, b, 0.5)
    if marks:
        d = ImageDraw.Draw(ov)
        for (u, v), (pu, pv) in marks:
            d.ellipse((u - 4, v - 4, u + 4, v + 4), outline=(255, 255, 0), width=2)
            d.line((u, v, pu, pv), fill=(255, 0, 0), width=2)
            d.ellipse((pu - 2, pv - 2, pu + 2, pv + 2), fill=(255, 0, 0))
    top = Image.new("RGB", (W * 2, H), "white")
    top.paste(a, (0, 0))
    top.paste(b, (W, 0))
    canvas = Image.new("RGB", (W * 2, H * 2 + 24), "white")
    canvas.paste(top, (0, 0))
    canvas.paste(ov.resize((W, H)), (W // 2, H))
    d = ImageDraw.Draw(canvas)
    d.text((8, H * 2 + 6), note, fill=(0, 0, 0))
    canvas.save(out, quality=88)


def main(only):
    cfg = json.loads((OUT / "cameras.json").read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "map" / "Mytishchi.blend"))
    for c in bpy.data.collections:
        if c.name.startswith("95_Guides"):
            c.hide_render = True
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.data.materials and all(
                (m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            ob.hide_render = True
    sc = rv.setup(samples=16)
    solved = {}
    sp = OUT / "cameras_solved.json"
    if sp.exists():
        solved = json.loads(sp.read_text(encoding="utf-8"))
    for key, spec in cfg.items():
        if key.startswith("_") or (only and key not in only):
            continue
        photo = ROOT / spec["file"]
        W, H = Image.open(photo).size
        sc.render.resolution_x, sc.render.resolution_y = W, H
        marks = None
        if "manual" in spec:                          # camera set by eye: loc, look-at point, horizontal FOV
            mc = spec["manual"]
            cam_d = bpy.data.cameras.new("CMP_" + key)
            cam_d.sensor_fit = "HORIZONTAL"
            cam_d.sensor_width = 36.0
            cam_d.lens = 18.0 / math.tan(math.radians(mc["fov_h"]) / 2)
            cam_d.clip_end = 1000
            cam = bpy.data.objects.new("CMP_" + key, cam_d)
            sc.collection.objects.link(cam)
            cam.location = mc["loc"]
            cam.rotation_euler = (Vector(mc["look"]) - Vector(mc["loc"])).to_track_quat("-Z", "Y").to_euler()
            note = f"{key}: camera set by eye at {mc['loc']}, horizontal FOV {mc['fov_h']} deg"
            solved[key] = {"mode": "manual", **mc}
        elif "ortho" in spec:
            cam = ortho_camera(spec["ortho"], W, H, "CMP_" + key)
            note = f"{key}: orthographic top view, {spec['ortho']['px_per_m']} px/m as on atlas sheet 08"
            solved[key] = {"mode": "ortho", **spec["ortho"]}
        else:
            err, f, rvec, tvec, pr = solve(spec["points"], W, H)
            R, _ = cv2.Rodrigues(rvec)
            cam, C = place_camera(R, tvec, f, W, H, "CMP_" + key)
            if spec.get("level"):                    # keep the view direction, remove the roll
                fwd = cam.matrix_world.to_3x3() @ Vector((0, 0, -1))
                cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()
            marks = [((p[3], p[4]), tuple(q)) for p, q in zip(spec["points"], pr)]
            fov = math.degrees(2 * math.atan(W / 2 / f))
            note = (f"{key}: camera at ({C[0]:.1f}, {C[1]:.1f}, {C[2]:.1f}) m, horizontal FOV {fov:.0f} deg, "
                    f"{len(spec['points'])} points, reprojection RMS {err:.1f} px. Yellow = picked, red = model.")
            solved[key] = {"mode": "points", "camera_xyz": [round(float(x), 2) for x in C],
                           "fov_h_deg": round(fov, 1), "focal_px": round(float(f), 1),
                           "rms_px": round(err, 2), "n_points": len(spec["points"])}
        sc.camera = cam
        tmp = OUT / f"_{key}_render.png"
        sc.render.filepath = str(tmp)
        bpy.ops.render.render(write_still=True)
        compose(photo, tmp, OUT / f"{key}.jpg", marks, note)
        tmp.unlink()
        print("compare", key, solved[key])
    sp.write_text(json.dumps(solved, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main([a for a in sys.argv[1:]])
