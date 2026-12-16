"""Project the reference photos onto the decal regions (QA-02) and bake map/textures/graffiti_<X>.png.

    python map/tools/bake_graffiti.py [L1 S2 F1 ...]

Regions are made by the generator: faces with material graffiti_<X> whose UVs are the continuous metric map of
the surface normalised to the region box (object property mt_graffiti_regions). Sources per region are listed in
SOURCES below; each needs a calibrated camera in map/qa/compare/cameras_solved.json (map/tools/camcal.py).

For every texel: the 3D point and normal from the region triangles; for every source the point is projected
with the calibrated camera (focal, k1) and kept only if it faces the camera, lies inside the frame and outside
the masks (subtitles, riders) and the ray from the camera reaches it without hitting the model first (depth
visibility through a BVH of everything drawn). Sources are blended by priority x cos(angle) x pixels per metre,
after a per-source gain that matches the primary source where they overlap. Texels no photo sees keep the
procedural base material (reconstruction) and are marked in map/qa/graffiti/<X>_coverage.png (white = photo,
black = reconstruction). The photo is colour-matched to the base material along the region border and
feathered into it, so the edge does not show. No shadows are baked on purpose: sources flagged "shadows"
get their low-frequency luminance flattened before blending.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import cv2
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "map" / "generator"))
import camcal  # noqa: E402

TEX = ROOT / "map" / "textures"
QA = ROOT / "map" / "qa" / "graffiti"
CMP = ROOT / "map" / "qa" / "compare"

# region -> sources: frame, priority, masks [x0, y0, x1, y1] in photo pixels, shadows (flatten low frequencies)
SOURCES = {
    "L1": [{"frame": "062", "priority": 1.0, "masks": [[186, 438, 350, 476], [415, 150, 480, 255]]},
           {"frame": "036", "priority": 0.15, "shadows": True, "masks": [[185, 460, 275, 476], [370, 310, 460, 440]]},
           {"frame": "052", "priority": 0.8, "shadows": True, "masks": [[245, 95, 320, 265], [185, 435, 505, 476]]},
           {"frame": "049", "priority": 0.5, "shadows": True, "masks": [[260, 220, 410, 360]]},
           {"frame": "066", "priority": 0.4, "shadows": True, "masks": [[480, 160, 700, 430]]},
           {"frame": "067", "priority": 0.3, "shadows": True, "masks": []}],
    "S2": [{"frame": "037", "priority": 1.0, "shadows": True, "masks": [[190, 436, 272, 476], [550, 180, 600, 280]]}],
    "Q3W": [{"frame": "032", "priority": 1.0, "masks": [[345, 275, 420, 355], [585, 335, 690, 405]]},
            {"frame": "072", "priority": 1.0, "masks": []},
            {"frame": "058", "priority": 0.5, "masks": [[395, 370, 490, 476], [625, 315, 715, 370]]},
            {"frame": "061", "priority": 0.5, "masks": [[455, 380, 505, 476], [185, 462, 275, 476], [340, 300, 380, 335]]}],
    "Q3E": [{"frame": "058", "priority": 1.0, "masks": [[395, 370, 490, 476], [625, 315, 715, 370]]},
            {"frame": "032", "priority": 0.5, "masks": [[345, 275, 420, 355], [585, 335, 690, 405]]},
            {"frame": "061", "priority": 0.5, "masks": [[455, 380, 505, 476], [185, 462, 275, 476], [340, 300, 380, 335]]}],
    "F1": [],
}


def region_mesh(gname):
    for ob in bpy.data.objects:
        reg = ob.get("mt_graffiti_regions")
        if not reg:
            continue
        reg = json.loads(reg)
        if gname not in reg:
            continue
        me = ob.data
        mi = [i for i, m in enumerate(me.materials) if m and m.name == gname][0]
        uvl = me.uv_layers.active.data
        tris, uvs = [], []
        M = ob.matrix_world
        for p in me.polygons:
            if p.material_index != mi:
                continue
            vs = [M @ me.vertices[v].co for v in p.vertices]
            us = [uvl[li].uv for li in p.loop_indices]
            for k in range(1, len(vs) - 1):
                tris.append([tuple(vs[0]), tuple(vs[k]), tuple(vs[k + 1])])
                uvs.append([tuple(us[0]), tuple(us[k]), tuple(us[k + 1])])
        return ob, reg[gname], np.array(tris), np.array(uvs)
    raise SystemExit(f"region {gname} not in the scene")


def rasterize(tris, uvs, W, H):
    """Per texel: 3D point and normal (NaN outside). Row 0 is v = 1."""
    P = np.full((H, W, 3), np.nan)
    N = np.full((H, W, 3), np.nan)
    px = uvs[..., 0] * W - 0.5
    py = (1 - uvs[..., 1]) * H - 0.5
    for t in range(len(tris)):
        x, y = px[t], py[t]
        x0, x1 = int(max(0, math.floor(x.min()))), int(min(W - 1, math.ceil(x.max())))
        y0, y1 = int(max(0, math.floor(y.min()))), int(min(H - 1, math.ceil(y.max())))
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(d) < 1e-12:
            continue
        l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        l2 = 1 - l0 - l1
        ins = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not ins.any():
            continue
        T = tris[t]
        pts = l0[ins, None] * T[0] + l1[ins, None] * T[1] + l2[ins, None] * T[2]
        n = np.cross(T[1] - T[0], T[2] - T[0])
        n = n / (np.linalg.norm(n) + 1e-12)
        P[gy[ins], gx[ins]] = pts
        N[gy[ins], gx[ins]] = n
    return P, N


def scene_bvh():
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for ob in bpy.data.objects:
        if ob.type != "MESH" or ob.hide_render or ob.get("sk8_guide"):
            continue
        if ob.data.materials and all((m.get("sk8_material") or {}).get("invisible", 0) for m in ob.data.materials if m):
            continue
        if any(c.name.startswith(("95_", "96_", "99_")) for c in ob.users_collection):
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        off = len(verts)
        M = ob.matrix_world
        verts += [tuple(M @ v.co) for v in me.vertices]
        polys += [tuple(off + i for i in p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys, epsilon=0.0)


def project_source(src, P, N, inside, bvh, cams):
    key = src["frame"]
    cfg = json.loads((CMP / "cameras.json").read_text(encoding="utf-8"))[key]
    cam = camcal.from_json(cams[key])
    img = np.asarray(Image.open(ROOT / cfg["file"]).convert("RGB"), np.float32) / 255
    Hh, Ww = img.shape[:2]
    idx = np.argwhere(inside)
    pts = P[inside]
    nrm = N[inside]
    C = np.asarray(cam["C"], float)
    d = C - pts
    dist = np.linalg.norm(d, axis=1)
    cosang = np.einsum("ij,ij->i", nrm, d / dist[:, None])
    uv, depth = camcal.project(pts, cam)
    ok = (cosang > 0.12) & (depth > 0) & (uv[:, 0] > 2) & (uv[:, 0] < Ww - 3) & (uv[:, 1] > 2) & (uv[:, 1] < Hh - 3)
    for x0, y0, x1, y1 in src.get("masks", []):
        ok &= ~((uv[:, 0] >= x0) & (uv[:, 0] <= x1) & (uv[:, 1] >= y0) & (uv[:, 1] <= y1))
    Cv = Vector(C)
    for i in np.nonzero(ok)[0]:                         # depth visibility
        dirv = Vector(pts[i] - C) / dist[i]
        hit = bvh.ray_cast(Cv, dirv, dist[i] - 0.03)
        if hit[0] is not None:
            ok[i] = False
    col = np.zeros((len(pts), 3), np.float32)
    if ok.any():
        crd = np.vstack([uv[ok, 1], uv[ok, 0]])
        col[ok] = np.stack([ndimage.map_coordinates(img[..., k], crd, order=1) for k in range(3)], axis=1)
    ppm = cam["f"] / dist                                  # photo pixels per metre at the point
    w = np.where(ok, src.get("priority", 1.0) * np.clip(cosang, 0, 1) * np.clip(ppm / 60.0, 0, 1), 0.0)
    H, W = inside.shape
    C_img = np.zeros((H, W, 3), np.float32)
    W_img = np.zeros((H, W), np.float32)
    C_img[idx[:, 0], idx[:, 1]] = col
    W_img[idx[:, 0], idx[:, 1]] = w
    return C_img, W_img, {"frame": key, "visible_texels": int(ok.sum()), "median_px_per_m": float(np.median(ppm[ok])) if ok.any() else 0}


MIN_NCC = 0.35


def agreement(ca, cb, m, texel):
    """NCC of the band-passed luminance (details 3..30 cm) of two projections where both see the surface."""
    def band(c):
        lum = c.mean(axis=2)
        lo = ndimage.gaussian_filter(lum, 0.30 / texel)
        hi = ndimage.gaussian_filter(lum, 0.03 / texel)
        return hi - lo
    a, b = band(ca)[m], band(cb)[m]
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / max(np.sqrt((a * a).sum() * (b * b).sum()), 1e-9))


def flatten_shadows(c, w, texel, sigma_m=0.6):
    m = (w > 0).astype(np.float32)
    lum = c.mean(axis=2)
    s = sigma_m / texel
    num = ndimage.gaussian_filter(lum * m, s)
    den = ndimage.gaussian_filter(m, s) + 1e-6
    low = num / den
    ref = np.median(lum[m > 0]) if m.any() else 1.0
    gain = np.clip(ref / np.maximum(low, 1e-3), 0.5, 2.5)
    return np.clip(c * gain[..., None], 0, 1)


def bake(gname, cams, bvh):
    region = gname.replace("graffiti_", "")
    ob, reg, tris, uvs = region_mesh(gname)
    meta_src = TEX / f"{gname}.json"
    base_png = TEX / f"{gname}.png"
    sys.path.insert(0, str(ROOT / "map" / "generator"))
    from build_scene import GRAFFITI_BASE, MATS
    base, texel = GRAFFITI_BASE[gname]
    origin, size = np.array(reg["origin"]), np.array(reg["size"])
    W = int(min(4096, max(64, round(size[0] / texel))))
    H = int(min(4096, max(64, round(size[1] / texel))))
    # base material over the region (same as the generator's placeholder)
    src = np.asarray(Image.open(TEX / MATS[base][0]).convert("RGB"), np.float32) / 255
    tile = MATS[base][1]
    u = origin[0] + (np.arange(W) + 0.5) / W * size[0]
    v = origin[1] + (1 - (np.arange(H) + 0.5) / H) * size[1]
    iu = (np.mod(u / tile, 1.0) * src.shape[1]).astype(int) % src.shape[1]
    iv = ((1 - np.mod(v / tile, 1.0)) * src.shape[0]).astype(int) % src.shape[0]
    fallback = src[iv[:, None], iu[None, :]]
    P, N = rasterize(tris, uvs, W, H)
    inside = ~np.isnan(P[..., 0])
    layers, info = [], []
    for s in SOURCES.get(region, []):
        if s["frame"] not in cams or cams[s["frame"]].get("mode") != "calibrated":
            print(f"  {gname}: frame {s['frame']} not calibrated, skipped")
            continue
        c, w, inf = project_source(s, P, N, inside, bvh, cams)
        if s.get("shadows"):
            c = flatten_shadows(c, w, texel)
        layers.append((c, w))
        info.append(inf)
        print(f"  {gname}: {inf}")
    if not layers:
        print(f"  {gname}: no calibrated source, placeholder kept")
        return None
    # exposure: match every source to the first one where both see the surface; a source whose pattern does
    # not agree with the primary there (normalised cross-correlation of band-passed luminance) is dropped:
    # its camera does not register on this surface
    c0, w0 = layers[0]
    keep = [0]
    for i in range(1, len(layers)):
        c, w = layers[i]
        both = (w0 > 0) & (w > 0)
        if both.sum() > 200:
            g = np.median(c0[both], axis=0) / np.maximum(np.median(c[both], axis=0), 1e-3)
            layers[i] = (np.clip(c * np.clip(g, 0.5, 2.0), 0, 1), w)
            info[i]["gain"] = [round(float(x), 3) for x in g]
            ncc = agreement(c0, layers[i][0], both, texel)
            info[i]["ncc_vs_primary"] = round(ncc, 3)
            if ncc < MIN_NCC:
                print(f"  {gname}: frame {info[i]['frame']} disagrees with {info[0]['frame']} (NCC {ncc:.2f}), dropped")
                info[i]["dropped"] = True
                continue
        keep.append(i)
    layers = [layers[i] for i in keep]
    wsum = sum(w for _, w in layers)
    photo = sum(c * w[..., None] for c, w in layers) / np.maximum(wsum, 1e-9)[..., None]
    cover = wsum > 0
    # soften the coverage edge (where the photos stop seeing the surface)
    a = ndimage.gaussian_filter(cover.astype(np.float32), 0.08 / texel)
    a = np.where(cover, a, 0.0)
    # colour match to the base material along the region border, then feather into it
    dist = ndimage.distance_transform_edt(inside) * texel
    band = inside & cover & (dist < 0.35)
    gain = np.ones(3)
    if band.sum() > 100:
        gain = np.clip(np.median(fallback[band], axis=0) / np.maximum(np.median(photo[band], axis=0), 1e-3), 0.6, 1.6)
        photo = np.clip(photo * gain, 0, 1)
    a = a * np.clip(dist / 0.30, 0, 1)
    out = photo * a[..., None] + fallback * (1 - a[..., None])
    # texels outside the triangles: dilate the result so mip-maps do not bleed the background in
    if (~inside).any():
        _, (iy, ix) = ndimage.distance_transform_edt(~inside, return_indices=True)
        out = out[iy, ix]
    Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8)).save(base_png, optimize=True)
    QA.mkdir(parents=True, exist_ok=True)
    cov = np.zeros((H, W, 3), np.uint8)
    cov[inside] = (60, 60, 60)
    cov[inside & (a > 0.5)] = (255, 255, 255)
    Image.fromarray(cov).save(QA / f"{region}_coverage.png")
    meta = {"origin": [float(x) for x in origin], "size": [float(x) for x in size], "texel_m": texel,
            "texture_px": [W, H], "sources": info, "border_gain": [round(float(x), 3) for x in gain],
            "photo_share": round(float((a[inside] > 0.5).mean()), 3),
            "note": "photo projection with depth visibility (map/tools/bake_graffiti.py); unseen parts = base material"}
    meta_src.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"  {gname}: {W}x{H}, photo share {meta['photo_share']:.0%} -> {base_png.name}")
    return meta


def main(names):
    camcal.open_scene()
    cams = json.loads((CMP / "cameras_solved.json").read_text(encoding="utf-8"))
    bvh = scene_bvh()
    for n in names or list(SOURCES):
        bake("graffiti_" + n, cams, bvh)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
