"""Calibrate a frame from already calibrated frames of the same place (QA-02).

    python map/tools/camtransfer.py <frame>:<ref>[,<ref>...] [<frame>:<refs> ...]

A frame that is not yet in cameras.json is added with its file from drawings/current/Sources.csv.

SIFT features are matched between the new photo and each reference photo (ratio test, mutual check, then a
fundamental-matrix RANSAC). A matched feature of a reference frame is cast as a ray from its calibrated camera
onto the model (BVH of everything drawn), which gives a 3D point; the new frame is then solved by PnP + RANSAC
over a focal grid and refined with map/tools/camcal.py (pose, focal). The 3D-2D pairs that survive are written
to cameras.json as "auto_points" of the frame (with the reference they came from), the pose to
cameras_solved.json, and the overlay to map/qa/compare/calib/<frame>.jpg. Rich texture (murals) gives the
matches; the accuracy is bounded by the reference cameras and the model surface.
"""
import json
import math
import sys
from pathlib import Path

import bpy  # noqa: F401  (provides mathutils)
import cv2
import numpy as np
from mathutils import Vector
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import camcal  # noqa: E402
import bake_graffiti  # noqa: E402

ROOT = camcal.ROOT
CMP = camcal.CMP


def ray_dir(cam, u, v):
    """Pixel -> world ray direction (inverts k1 by fixed-point iteration)."""
    x = np.array([(u - cam["W"] / 2) / cam["f"], (v - cam["H"] / 2) / cam["f"]])
    xu = x.copy()
    for _ in range(5):
        xu = x / (1 + cam.get("k1", 0.0) * (xu ** 2).sum())
    d = cam["R"].T @ np.array([xu[0], xu[1], 1.0])
    return d / np.linalg.norm(d)


def matches(img_a, img_b):
    sift = cv2.SIFT_create(nfeatures=6000, contrastThreshold=0.02)
    ga = cv2.cvtColor(img_a, cv2.COLOR_RGB2GRAY)
    gb = cv2.cvtColor(img_b, cv2.COLOR_RGB2GRAY)
    ka, da = sift.detectAndCompute(ga, None)
    kb, db = sift.detectAndCompute(gb, None)
    bf = cv2.BFMatcher(cv2.NORM_L2)
    ab = bf.knnMatch(da, db, k=2)
    ba = {m.queryIdx: m.trainIdx for m, n in (p for p in bf.knnMatch(db, da, k=2) if len(p) == 2)
          if m.distance < 0.8 * n.distance}
    pa, pb = [], []
    for pr in ab:
        if len(pr) < 2:
            continue
        m, n = pr
        if m.distance < 0.75 * n.distance and ba.get(m.trainIdx) == m.queryIdx:
            pa.append(ka[m.queryIdx].pt)
            pb.append(kb[m.trainIdx].pt)
    pa, pb = np.array(pa), np.array(pb)
    if len(pa) >= 8:
        F, inl = cv2.findFundamentalMat(pa, pb, cv2.FM_RANSAC, 2.0, 0.999)
        if inl is not None:
            keep = inl.ravel() > 0
            pa, pb = pa[keep], pb[keep]
    return pa, pb


def sources_file(key):
    import csv
    with open(ROOT / "drawings" / "current" / "Sources.csv", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh, delimiter=";"):
            if int(r["index"]) == int(key):
                return r["github_path"]
    raise SystemExit(f"frame {key} not in Sources.csv")


def main(argv):
    camcal.open_scene()
    bvh = bake_graffiti.scene_bvh()
    for item in argv:
        key, refs = item.split(":")
        try:
            transfer(key, refs.split(","), bvh)
        except SystemExit as e:
            print(e)


def transfer(key, refs, bvh):
    cfg = json.loads((CMP / "cameras.json").read_text(encoding="utf-8"))
    if key not in cfg:
        cfg[key] = {"file": sources_file(key)}
    sp = CMP / "cameras_solved.json"
    solved = json.loads(sp.read_text(encoding="utf-8"))
    img = np.asarray(Image.open(ROOT / cfg[key]["file"]).convert("RGB"))
    H, W = img.shape[:2]
    pts = []
    for r in refs:
        cam = camcal.from_json(solved[r])
        rimg = np.asarray(Image.open(ROOT / cfg[r]["file"]).convert("RGB"))
        pr, pn = matches(rimg, img)
        n3 = 0
        for (u, v), (un, vn) in zip(pr, pn):
            d = ray_dir(cam, u, v)
            hit = bvh.ray_cast(Vector(cam["C"]), Vector(d), 200.0)
            if hit[0] is None:
                continue
            X = np.array(hit[0])
            if abs(float(np.dot(np.array(hit[1]), d))) < 0.15:      # grazing: unreliable depth
                continue
            pts.append([float(X[0]), float(X[1]), float(X[2]), float(un), float(vn), f"auto<{r}"])
            n3 += 1
        print(f"{key} <- {r}: {len(pr)} matches, {n3} on the model")
    if len(pts) < 12:
        raise SystemExit(f"{key}: too few matches ({len(pts)}), not calibrated")
    P = np.array([p[:3] for p in pts])
    uv = np.array([p[3:5] for p in pts])
    best = None
    for f in np.geomspace(0.4 * W, 4.0 * W, 60):
        K = np.array([[f, 0, W / 2], [0, f, H / 2], [0, 0, 1]], float)
        ok, rv, tv, inl = cv2.solvePnPRansac(P, uv, K, None, reprojectionError=6.0, iterationsCount=2000,
                                             confidence=0.999, flags=cv2.SOLVEPNP_EPNP)
        if not ok or inl is None:
            continue
        n = len(inl)
        if best is None or n > best[0]:
            best = (n, f, inl.ravel())
    if best is None or best[0] < 10:
        raise SystemExit(f"{key}: PnP found no consistent pose, not calibrated")
    n, f, inl = best
    good = [pts[i] for i in inl]
    cam = camcal.solve(good, W, H, fit_k1=False)
    # second pass: re-admit pairs that fit the refined camera
    pr_all, dep = camcal.project(P, cam)
    err = np.linalg.norm(pr_all - uv, axis=1)
    good = [p for p, e, z in zip(pts, err, dep) if e < 5.0 and z > 0]
    cam = camcal.solve(good, W, H, fit_k1=False)
    if cam["rms"] > 4.0 or len(good) < 10:
        raise SystemExit(f"{key}: RMS {cam['rms']:.1f} px with {len(good)} pairs, not accepted")
    solved[key] = camcal.to_json(cam, len(good))
    solved[key]["from"] = refs
    cfg[key]["auto_points"] = [[round(v, 4) if isinstance(v, float) else v for v in p] for p in good]
    (CMP / "cameras.json").write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    sp.write_text(json.dumps(solved, indent=1, ensure_ascii=False), encoding="utf-8")
    note = (f"{key}: from {refs}, f {cam['f']:.0f} px (FOV {solved[key]['fov_h_deg']:.0f} deg), camera "
            f"{np.round(cam['C'], 2).tolist()}, {len(good)} auto pts (RANSAC {n}), RMS {cam['rms']:.1f} px, "
            f"Z spread {cam['z_spread']:.2f} m")
    print(note)
    L = json.loads((camcal.OUT / "landmarks.json").read_text(encoding="utf-8"))
    spec = dict(cfg[key])
    spec["points"] = []
    camcal.overlay(key, spec, cam, L, note)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
