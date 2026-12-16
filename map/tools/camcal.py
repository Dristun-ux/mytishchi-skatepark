"""Camera calibration of the reference photos against the model (QA-02).

    python map/tools/camcal.py landmarks                 -> map/qa/compare/calib/landmarks.json (named 3D points)
    python map/tools/camcal.py overlay <frame> [...]     -> map/qa/compare/calib/<frame>.jpg
    python map/tools/camcal.py solve <frame> [...]       -> pose into map/qa/compare/cameras_solved.json + overlay

cameras.json, per frame: "file", and "points": [[X, Y, Z, u, v, "label"], ...] (pixels picked on the photo
at its own resolution) and/or "guess": {"loc": [...], "look": [...], "fov_h": deg} for the first overlay.
The solve fits pose, focal length (principal point in the centre) and, with 8 points or more, one radial
distortion term k1 (u = c + f * x * (1 + k1 * r^2)). Points should lie at different heights. The result keeps
the full pose: R (world -> OpenCV camera), t, camera position, focal, k1, frame size, RMS and per-point error.
The overlay draws the model's visible edges (Freestyle, distorted like the photo) in red over the photo,
picked points in yellow with their reprojection in cyan, and nearby named landmarks in green.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import cv2
import numpy as np
from mathutils import Matrix, Vector
from PIL import Image, ImageDraw, ImageFont
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
CMP = ROOT / "map" / "qa" / "compare"
OUT = CMP / "calib"
FONT = str(Path(__import__("matplotlib").__file__).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf")


# ------------------------------------------------------------------------------------------------ geometry
def project(P, cam):
    P = np.atleast_2d(np.asarray(P, float))
    Xc = (cam["R"] @ P.T).T + cam["t"]
    x = Xc[:, :2] / Xc[:, 2:3]
    r2 = (x ** 2).sum(1, keepdims=True)
    x = x * (1 + cam.get("k1", 0.0) * r2)
    uv = x * cam["f"] + np.array([cam["W"] / 2, cam["H"] / 2])
    return uv, Xc[:, 2]


def _pack(rvec, tvec, f, k1):
    return np.concatenate([np.ravel(rvec), np.ravel(tvec), [math.log(f), k1]])


def _cam(p, W, H):
    R, _ = cv2.Rodrigues(p[:3])
    return {"R": R, "t": p[3:6], "f": math.exp(p[6]), "k1": p[7], "W": W, "H": H}


def _line_res(lines, cam):
    """Distance in pixels from each observed pixel to the projected 3D line (a, b)."""
    out = []
    for ln in lines or []:
        ab, _ = project(np.array([ln["a"], ln["b"]], float), cam)
        d = ab[1] - ab[0]
        n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9)
        for uv in ln["uv"]:
            out.append(float(np.dot(np.asarray(uv, float) - ab[0], n)))
    return np.array(out)


def _vert_res(segs, cam):
    """Image segments of world-vertical edges (posts, poles): distance of their ends from the line
    through the segment middle and the vanishing point of the vertical."""
    out = []
    if not segs:
        return np.array(out)
    K = np.array([[cam["f"], 0, cam["W"] / 2], [0, cam["f"], cam["H"] / 2], [0, 0, 1.0]])
    vp = K @ cam["R"] @ np.array([0.0, 0.0, 1.0])
    for u0, v0, u1, v1 in segs:
        m = np.array([(u0 + u1) / 2, (v0 + v1) / 2, 1.0])
        ln = np.cross(m, vp)
        nrm = math.hypot(ln[0], ln[1]) or 1e-9
        for q in ((u0, v0, 1.0), (u1, v1, 1.0)):
            out.append(float(np.dot(ln, q)) / nrm)
    return np.array(out)


def solve(points, W, H, fit_k1=None, lines=None, fix_f=None, verticals=None):
    P = np.array([p[:3] for p in points], float)
    uv = np.array([p[3:5] for p in points], float)
    fit_k1 = len(P) >= 8 if fit_k1 is None else fit_k1
    best = None
    for f in ([fix_f] if fix_f else np.geomspace(0.35 * W, 6.0 * W, 120)):
        K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]], float)
        try:
            ok, rvec, tvec = cv2.solvePnP(P, uv, K, None, flags=cv2.SOLVEPNP_SQPNP)
            if not ok:
                continue
            ok, rvec, tvec = cv2.solvePnP(P, uv, K, None, rvec, tvec, True, cv2.SOLVEPNP_ITERATIVE)
        except cv2.error:
            continue
        cam = _cam(_pack(rvec, tvec, f, 0.0), W, H)
        pr, depth = project(P, cam)
        if np.any(depth <= 0):
            continue
        err = float(np.sqrt(np.mean(np.sum((pr - uv) ** 2, axis=1))))
        if best is None or err < best[0]:
            best = (err, _pack(rvec, tvec, f, 0.0))
    p0 = best[1]

    def full(p):
        if fix_f:
            p = np.concatenate([p[:6], [math.log(fix_f)], p[6:]])
        return p if fit_k1 else np.concatenate([p, [0.0]])

    def res(p):
        q = full(p)
        pr, _ = project(P, _cam(q, W, H))
        c = _cam(q, W, H)
        r = np.concatenate([(pr - uv).ravel(), _line_res(lines, c), _vert_res(verticals, c)])
        if fit_k1:
            r = np.concatenate([r, [3.0 * q[7]]])          # weak prior: small distortion
        return r

    x0 = p0 if fit_k1 else p0[:7]
    if fix_f:
        x0 = np.delete(x0, 6)
    nres = len(P) * 2 + sum(len(ln["uv"]) for ln in lines or []) + 2 * len(verticals or [])
    sol = least_squares(res, x0, method="lm" if nres > len(x0) else "trf")
    q = full(sol.x)
    cam = _cam(q, W, H)
    pr, _ = project(P, cam)
    per = np.linalg.norm(pr - uv, axis=1)
    cam["rms"] = float(np.sqrt(np.mean(per ** 2)))
    cam["per_point"] = per
    cam["C"] = -cam["R"].T @ cam["t"]
    cam["z_spread"] = float(np.ptp(P[:, 2]))
    cam["line_res"] = _line_res(lines, cam)
    cam["vert_res"] = _vert_res(verticals, cam)
    return cam


def to_json(cam, n):
    return {"mode": "calibrated", "frame_wh": [cam["W"], cam["H"]], "focal_px": round(cam["f"], 2),
            "fov_h_deg": round(math.degrees(2 * math.atan(cam["W"] / 2 / cam["f"])), 2),
            "k1": round(float(cam["k1"]), 5), "principal_px": [cam["W"] / 2, cam["H"] / 2],
            "R_world_to_cv": [[round(float(v), 7) for v in row] for row in cam["R"]],
            "t": [round(float(v), 5) for v in cam["t"]], "camera_xyz": [round(float(v), 3) for v in cam["C"]],
            "rms_px": round(cam["rms"], 2), "max_px": round(float(cam["per_point"].max()), 2), "n_points": n,
            "z_spread_m": round(cam["z_spread"], 2)}


def from_json(d):
    W, H = d["frame_wh"]
    return {"R": np.array(d["R_world_to_cv"]), "t": np.array(d["t"]), "f": d["focal_px"], "k1": d["k1"],
            "W": W, "H": H, "C": np.array(d["camera_xyz"])}


def guess_cam(g, W, H):
    loc = Vector(g["loc"])
    q = (Vector(g["look"]) - loc).to_track_quat("-Z", "Y")
    Rb = np.array(q.to_matrix())                     # Blender camera axes in world
    R = (Rb @ np.diag([1.0, -1.0, -1.0])).T          # world -> OpenCV
    f = W / 2 / math.tan(math.radians(g["fov_h"]) / 2)
    return {"R": R, "t": -R @ np.array(loc), "f": f, "k1": 0.0, "W": W, "H": H, "C": np.array(loc)}


# ------------------------------------------------------------------------------------------------ scene
def open_scene():
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "map" / "Mytishchi.blend"))
    for c in bpy.data.collections:
        if c.name.startswith(("95_", "96_", "99_")):
            c.hide_render = True
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.data.materials and all(
                (m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            ob.hide_render = True


def landmarks():
    """Named 3D points: plan vertices draped on the top surface, rail ends, lamp bases and tops,
    backboard corners, ring, bench and ledge corners."""
    from mathutils.bvhtree import BVHTree
    sys.path.insert(0, str(ROOT / "map" / "generator"))
    from plan import load_xy
    dg = bpy.context.evaluated_depsgraph_get()
    ground = []
    for c in bpy.data.collections:
        if c.name.startswith(("Z", "40_", "45_")):
            for ob in c.objects:
                if ob.type == "MESH":
                    ground.append((ob, BVHTree.FromObject(ob, dg)))

    def top(x, y):
        best = None
        for ob, t in ground:
            h = t.ray_cast(ob.matrix_world.inverted() @ Vector((x, y, 40)), Vector((0, 0, -1)))
            if h[0] is not None:
                z = (ob.matrix_world @ h[0]).z
                best = z if best is None else max(best, z)
        return best

    L = {}
    xy = load_xy()
    for k, v in xy.items():
        if k.startswith(("CUT_", "Z16", "P0", "P1", "U")):
            continue
        pts = v["pts"]
        step = max(1, len(pts) // 12)
        for i in range(0, len(pts), step):
            x, y = pts[i]
            z = top(x, y)
            if z is not None:
                L[f"{k}.{i}"] = [round(float(x), 3), round(float(y), 3), round(float(z), 3)]
    for ob in bpy.data.objects:
        if ob.type != "MESH" or ob.hide_render:
            continue
        n = ob.name
        V = np.array([tuple(ob.matrix_world @ v.co) for v in ob.data.vertices])
        if len(V) == 0:
            continue
        if n.endswith("_Grind") and n[0] == "R":
            a = V[np.argmin(V[:, 0] + V[:, 1] * 1e-3)]
            b = V[np.argmax(V[:, 0] + V[:, 1] * 1e-3)]
            L[n + ".end0"] = [round(float(c), 3) for c in a]
            L[n + ".end1"] = [round(float(c), 3) for c in b]
        if n.endswith("_Lamp"):
            c = V[:, :2].mean(0)
            L[n + ".base"] = [round(float(c[0]), 3), round(float(c[1]), 3), round(float(V[:, 2].min() + 0.1), 3)]
            L[n + ".top"] = [round(float(c[0]), 3), round(float(c[1]), 3), round(float(V[:, 2].max()), 3)]
        if n in ("H3_Backboard",):
            for lab, sel in (("top_a", (V[:, 2] > V[:, 2].max() - 0.01))
                             , ("bot_a", (V[:, 2] < V[:, 2].min() + 0.01))):
                Q = V[sel]
                s = Q[:, 0] - Q[:, 1]
                L[f"H3.{lab}0"] = [round(float(c), 3) for c in Q[np.argmin(s)]]
                L[f"H3.{lab}1"] = [round(float(c), 3) for c in Q[np.argmax(s)]]
        if n == "H4_Ring":
            L["H4.center"] = [round(float(c), 3) for c in V.mean(0)]
        if n.endswith("_Bench_Seat") or n.endswith("_Ledge") or n.endswith("_Stand_Board"):
            zt = V[:, 2].max()
            Q = V[V[:, 2] > zt - 0.005]
            for j, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))):
                i = int(np.argmax(sx * Q[:, 0] + sy * Q[:, 1]))
                L[f"{n}.c{j}"] = [round(float(c), 3) for c in Q[i]]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "landmarks.json").write_text(json.dumps(L, indent=0, ensure_ascii=False), encoding="utf-8")
    print(len(L), "landmarks")
    return L


def render_lines(cam, W, H, path):
    """Freestyle visible edges of the model from cam (undistorted), transparent background."""
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 1
    sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.resolution_percentage = 100
    sc.render.use_freestyle = True
    sc.render.film_transparent = True
    sc.render.line_thickness_mode = "ABSOLUTE"
    sc.render.line_thickness = 1.0
    vl = sc.view_layers[0]
    vl.use_freestyle = True
    fs = vl.freestyle_settings
    fs.crease_angle = math.radians(140)
    ls = fs.linesets[0] if fs.linesets else fs.linesets.new("L")
    ls.select_by_visibility = True
    ls.visibility = "VISIBLE"
    ls.select_silhouette = ls.select_border = ls.select_crease = True
    ls.linestyle = ls.linestyle or bpy.data.linestyles.new("LS")
    ls.linestyle.color = (1, 0.1, 0.1)
    if "CAL_HOLD" not in bpy.data.materials:
        hold = bpy.data.materials.new("CAL_HOLD")
        hold.use_nodes = True
        nt = hold.node_tree
        for nd in list(nt.nodes):
            nt.nodes.remove(nd)
        o = nt.nodes.new("ShaderNodeOutputMaterial")
        h = nt.nodes.new("ShaderNodeHoldout")
        nt.links.new(h.outputs[0], o.inputs[0])
        for ob in bpy.data.objects:
            if ob.type in ("MESH", "CURVE"):
                for s in ob.material_slots:
                    s.link = "OBJECT"
                    s.material = hold
    for o in bpy.data.objects:                 # tree crowns and the far belt would bury the park's edges
        if "mt_tree" in o and (o.name.endswith("_Crown") or o.get("mt_source") == "assumed_far"):
            o.hide_render = True
    cam_d = bpy.data.cameras.new("CAL")
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.sensor_width = 36.0
    cam_d.lens = cam["f"] * 36.0 / W
    cam_d.clip_end = 1000
    ob = bpy.data.objects.new("CAL", cam_d)
    sc.collection.objects.link(ob)
    Rw = cam["R"].T @ np.diag([1.0, -1.0, -1.0])
    M = Matrix.Identity(4)
    C = -cam["R"].T @ cam["t"]
    for i in range(3):
        for j in range(3):
            M[i][j] = Rw[i, j]
        M[i][3] = C[i]
    ob.matrix_world = M
    sc.camera = ob
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(ob)


def distort_image(img, cam):
    """Apply the k1 distortion of cam to an undistorted render (same f, centre)."""
    if abs(cam.get("k1", 0.0)) < 1e-6:
        return img
    W, H = cam["W"], cam["H"]
    a = np.asarray(img)
    u, v = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    xd = (u - W / 2) / cam["f"]
    yd = (v - H / 2) / cam["f"]
    xu, yu = xd.copy(), yd.copy()
    for _ in range(8):                               # invert x_d = x_u (1 + k1 r_u^2)
        r2 = xu ** 2 + yu ** 2
        xu = xd / (1 + cam["k1"] * r2)
        yu = yd / (1 + cam["k1"] * r2)
    mx = (xu * cam["f"] + W / 2).astype(np.float32)
    my = (yu * cam["f"] + H / 2).astype(np.float32)
    return Image.fromarray(cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderValue=0))


def overlay(key, spec, cam, L, note=""):
    photo = Image.open(ROOT / spec["file"]).convert("RGB")
    W, H = photo.size
    tmp = OUT / f"_{key}_lines.png"
    render_lines(cam, W, H, tmp)
    lines = distort_image(Image.open(tmp).convert("RGBA"), cam)
    tmp.unlink()
    s = 2
    base = photo.resize((W * s, H * s), Image.LANCZOS).convert("RGBA")
    base = Image.alpha_composite(base, lines.resize((W * s, H * s), Image.LANCZOS))
    d = ImageDraw.Draw(base)
    f = ImageFont.truetype(FONT, 10)
    for x in range(0, W, 50):
        d.line([(x * s, 0), (x * s, H * s)], fill=(255, 255, 0, 60), width=1)
        d.text((x * s + 2, 2), str(x), fill=(255, 255, 0, 200), font=f)
    for y in range(0, H, 50):
        d.line([(0, y * s), (W * s, y * s)], fill=(255, 255, 0, 60), width=1)
        d.text((2, y * s + 2), str(y), fill=(255, 255, 0, 200), font=f)
    names = list(L)
    P = np.array([L[n] for n in names])
    uv, dep = project(P, cam)
    for n, (u, v), z in zip(names, uv, dep):
        if z > 0 and 0 <= u < W and 0 <= v < H:
            d.ellipse((u * s - 2, v * s - 2, u * s + 2, v * s + 2), fill=(0, 255, 0, 255))
            d.text((u * s + 3, v * s - 5), n, fill=(120, 255, 120, 255), font=f)
    pts = spec.get("points", [])
    if pts:
        pr, _ = project(np.array([p[:3] for p in pts]), cam)
        for p, (pu, pv) in zip(pts, pr):
            d.ellipse((p[3] * s - 5, p[4] * s - 5, p[3] * s + 5, p[4] * s + 5), outline=(255, 255, 0, 255), width=2)
            d.line((p[3] * s, p[4] * s, pu * s, pv * s), fill=(0, 255, 255, 255), width=2)
            if len(p) > 5:
                d.text((p[3] * s + 6, p[4] * s + 4), str(p[5]), fill=(255, 255, 0, 255), font=f)
    for ln in spec.get("lines", []):
        ab, dep = project(np.array([ln["a"], ln["b"]], float), cam)
        if np.all(dep > 0):
            d.line([tuple(ab[0] * s), tuple(ab[1] * s)], fill=(255, 0, 255, 200), width=1)
        for u, v in ln["uv"]:
            d.ellipse((u * s - 3, v * s - 3, u * s + 3, v * s + 3), outline=(255, 0, 255, 255), width=2)
    d.rectangle([0, H * s - 22, W * s, H * s], fill=(0, 0, 0, 160))
    d.text((6, H * s - 18), note, fill=(255, 255, 255, 255), font=ImageFont.truetype(FONT, 13))
    OUT.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(OUT / f"{key}.jpg", quality=88)


def main(argv):
    cmd, keys = argv[0], argv[1:]
    open_scene()
    if cmd == "landmarks":
        landmarks()
        return
    L = json.loads((OUT / "landmarks.json").read_text(encoding="utf-8")) if (OUT / "landmarks.json").exists() \
        else landmarks()
    cfg = json.loads((CMP / "cameras.json").read_text(encoding="utf-8"))
    sp = CMP / "cameras_solved.json"
    solved = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    for key in keys:
        spec = cfg[key]
        W, H = Image.open(ROOT / spec["file"]).size
        if cmd == "solve":
            cam = solve(spec["points"], W, H, lines=spec.get("lines"), fix_f=spec.get("fix_focal_px"),
                        fit_k1=spec.get("fit_k1"), verticals=spec.get("verticals"))
            solved[key] = to_json(cam, len(spec["points"]))
            note = (f"{key}: f {cam['f']:.0f} px (FOV {solved[key]['fov_h_deg']:.0f}°), k1 {cam['k1']:.3f}, "
                    f"camera {np.round(cam['C'], 2).tolist()}, {len(spec['points'])} pts, "
                    f"RMS {cam['rms']:.1f} px, max {cam['per_point'].max():.1f} px, Z spread {cam['z_spread']:.2f} m")
            print(note)
            for p, e in zip(spec["points"], cam["per_point"]):
                print(f"   {str(p[5]) if len(p) > 5 else '':>18} {e:6.1f} px")
            if len(cam["line_res"]):
                print("   lines (px):", np.round(cam["line_res"], 1).tolist())
            if len(cam["vert_res"]):
                print("   verticals (px):", np.round(cam["vert_res"], 1).tolist())
        elif key in solved and solved[key].get("mode") == "calibrated" and "guess" not in spec:
            cam = from_json(solved[key])
            note = f"{key}: calibrated, RMS {solved[key]['rms_px']} px"
        else:
            cam = guess_cam(spec["guess"], W, H)
            note = f"{key}: guess {spec['guess']}"
        overlay(key, spec, cam, L, note)
    sp.write_text(json.dumps(solved, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
