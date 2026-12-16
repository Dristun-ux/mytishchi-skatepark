"""Procedural textures of the map (own work, free to ship in the mod). Writes PNG files.

Deterministic: fixed seeds, so a rebuild gives identical files.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 1024


def _noise(size, scale, seed):
    rng = np.random.default_rng(seed)
    n = max(2, size // scale)
    small = rng.random((n + 1, n + 1))
    img = Image.fromarray((small * 255).astype(np.uint8)).resize((size, size), Image.BICUBIC)
    return np.asarray(img, dtype=np.float32) / 255.0


def _tileable(a):
    """Blend opposite borders so the texture repeats without visible seams."""
    s = a.shape[0]
    w = s // 8
    out = a.copy()
    ramp = np.linspace(0, 1, w)[:, None] if a.ndim == 2 else np.linspace(0, 1, w)[:, None, None]
    out[:w] = a[:w] * ramp + a[-w:] * (1 - ramp)
    out[:, :w] = (out[:, :w].swapaxes(0, 1) * ramp + out[:, -w:].swapaxes(0, 1) * (1 - ramp)).swapaxes(0, 1)
    return out


def fbm(size, seed, octaves=((8, 0.5), (32, 0.25), (128, 0.15), (512, 0.1))):
    acc = np.zeros((size, size), np.float32)
    for i, (scale, amp) in enumerate(octaves):
        acc += amp * _noise(size, max(1, size // scale), seed + i * 17)
    acc /= sum(a for _, a in octaves)
    return _tileable(acc)


def _save(arr, path):
    arr = np.clip(arr, 0, 1)
    Image.fromarray((arr * 255).astype(np.uint8)).save(path, optimize=True)


# ---------------------------------------------------------------------------------------- relief maps
def _normal(h, k, path):
    """Tangent-space normal map (OpenGL, green = +v) from a tileable height field h (0..1); k = slope gain."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = -(np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5        # rows run down, v runs up
    n = np.stack([-dx * k, -dy * k, np.ones_like(h)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(path, optimize=True)


def _rough(r, path):
    Image.fromarray((np.clip(r, 0, 1) * 255 + 0.5).astype(np.uint8), mode="L").save(path, optimize=True)


def _pits(size, seed, density=0.0012):
    """Sparse round air voids of cast concrete (about 1-3 px), tileable (impulses wrap around)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((size, size), np.float32)
    for dens, blur in ((density, 0.8), (density * 0.25, 1.6)):
        imp = np.zeros((size, size), np.float32)
        n = int(size * size * dens)
        imp[rng.integers(0, size, n), rng.integers(0, size, n)] = 1.0
        big = np.tile(imp, (3, 3))                           # blur with wrap-around
        b = np.asarray(Image.fromarray((big * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur)),
                       np.float32)[size:2 * size, size:2 * size]
        out = np.maximum(out, b / max(b.max(), 1e-6))
    return out


def concrete_relief(path_stem, seed=1, rough=(0.62, 0.80), k=6.0, broom=False):
    """Micro relief of troweled (bowl) or broom-finished (street) concrete: pores, fine grain, slight
    undulation; roughness lower where wheels polish it, pits rough."""
    fine = _noise(SIZE, 1, seed + 31) * 0.6 + _noise(SIZE, 2, seed + 32) * 0.4
    und = fbm(SIZE, seed + 33, ((4, 0.6), (16, 0.4)))
    pits = _pits(SIZE, seed + 34)
    h = 0.25 * fine + 0.35 * und - 0.45 * pits
    if broom:
        st = _noise(SIZE, 1, seed + 35)
        st = np.asarray(Image.fromarray((st * 255).astype(np.uint8)).resize((SIZE, 6)).resize((SIZE, SIZE),
                        Image.BICUBIC), np.float32) / 255
        h = h + 0.35 * st
    _normal(h, k, f"{path_stem}_n.png")
    r0, r1 = rough
    wear = fbm(SIZE, seed + 36, ((4, 0.5), (16, 0.3), (64, 0.2)))
    r = r0 + (r1 - r0) * wear + 0.15 * pits + (fine - 0.5) * 0.05
    _rough(r, f"{path_stem}_r.png")


def concrete(path, base=(0.62, 0.61, 0.58), seed=1, contrast=0.08, stains=True):
    n = fbm(SIZE, seed)
    fine = _noise(SIZE, 1, seed + 99) * 0.5 + _noise(SIZE, 2, seed + 98) * 0.5
    v = 1 + (n - 0.5) * contrast * 2 + (fine - 0.5) * 0.06
    if stains:
        st = fbm(SIZE, seed + 5, ((4, 0.6), (16, 0.4)))
        t = np.clip((st - 0.48) / 0.30, 0, 1)            # soft-edged damp/dirt patches, no hard outlines
        v *= 1 - 0.07 * t * t * (3 - 2 * t)
    rgb = np.stack([v * base[0], v * base[1], v * base[2]], axis=-1)
    _save(rgb, path)


def asphalt(path, base=(0.27, 0.27, 0.28), seed=3):
    n = fbm(SIZE, seed, ((16, 0.4), (64, 0.3), (256, 0.3)))
    grit = _noise(SIZE, 1, seed + 7)
    v = 0.85 + (n - 0.5) * 0.25 + (grit - 0.5) * 0.35
    rgb = np.stack([v * base[0], v * base[1], v * base[2]], axis=-1)
    _save(rgb, path)


def wall(path, seed=11):
    """Retaining wall: board-formed concrete with vertical streaks."""
    n = fbm(SIZE, seed)
    y = np.linspace(0, 1, SIZE)[:, None]
    boards = 0.03 * np.sign(np.sin(y * math.pi * 2 * 8))
    streak = _noise(SIZE, 2, seed + 3)
    streak = np.asarray(Image.fromarray((streak * 255).astype(np.uint8)).resize((SIZE, 8)).resize((SIZE, SIZE)), np.float32) / 255
    v = 0.95 + (n - 0.5) * 0.3 + boards - (streak - 0.5) * 0.1
    base = (0.56, 0.56, 0.54)
    rgb = np.stack([v * base[0], v * base[1], v * base[2]], axis=-1)
    _save(rgb, path)


def graffiti_wall(path, seed=21):
    """Wall with abstract colour pieces (no copied artwork): F1 retaining wall on the court side."""
    wall(path, seed)
    img = Image.open(path).convert("RGB")
    rng = np.random.default_rng(seed)
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    palette = [(222, 63, 52), (39, 112, 196), (250, 196, 40), (60, 170, 90), (230, 230, 230), (30, 30, 30),
               (190, 80, 170)]
    for _ in range(26):
        c = palette[rng.integers(len(palette))]
        x, y = rng.integers(0, SIZE, 2)
        w, h = rng.integers(60, 260), rng.integers(40, 180)
        shape = rng.integers(3)
        if shape == 0:
            d.ellipse([x, y, x + w, y + h], fill=c + (200,))
        elif shape == 1:
            d.rounded_rectangle([x, y, x + w, y + h], radius=int(min(w, h) / 3), fill=c + (190,))
        else:
            pts = [(int(x + rng.integers(-120, 120)), int(y + rng.integers(-90, 90))) for _ in range(5)]
            d.line(pts, fill=c + (230,), width=int(rng.integers(8, 22)), joint="curve")
    over = over.filter(ImageFilter.GaussianBlur(1.2))
    img.paste(over, (0, 0), over)
    img.save(path, optimize=True)


def tiles(path, seed=5):
    """Grey concrete pavers 0.2 x 0.1 m in running bond (texture covers 2 x 2 m)."""
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", (SIZE, SIZE), (90, 90, 90))
    d = ImageDraw.Draw(img)
    pw, ph = SIZE // 10, SIZE // 20
    for r in range(20):
        off = (pw // 2) * (r % 2)
        for c in range(-1, 11):
            g = int(150 + rng.integers(-14, 14))
            x0 = c * pw + off
            d.rectangle([x0 + 2, r * ph + 2, x0 + pw - 3, r * ph + ph - 3], fill=(g, g - 2, g - 6))
    arr = np.asarray(img, np.float32) / 255
    arr = arr * (0.9 + 0.2 * fbm(SIZE, seed + 1)[..., None])
    _save(arr, path)


def grass(path, seed=7):
    n = fbm(SIZE, seed)
    blades = _noise(SIZE, 1, seed + 2)
    v = 0.75 + (n - 0.5) * 0.5 + (blades - 0.5) * 0.3
    rgb = np.stack([0.27 * v, 0.42 * v, 0.17 * v], axis=-1)
    _save(rgb, path)


def wood(path, seed=9):
    y = np.linspace(0, 1, SIZE)[:, None]
    x = np.linspace(0, 1, SIZE)[None, :]
    n = fbm(SIZE, seed, ((4, 0.5), (32, 0.5)))
    grain = 0.5 + 0.5 * np.sin((y * 40 + n * 6) * math.pi)
    planks = (np.floor(y * 6) % 2) * 0.06
    gap = (np.abs((y * 6) % 1 - 0.0) < 0.02)
    v = 0.8 + grain * 0.15 - planks
    v = np.where(gap, 0.35, v)
    rgb = np.stack([0.55 * v, 0.38 * v, 0.24 * v], axis=-1) * np.ones_like(x)[..., None]
    _save(rgb, path)


def court(path, size_m=(16.05, 12.80), px_per_m=96, hoop_uv=None):
    """Asphalt court with white markings. u along the long side (16.05 m), v across (12.80 m).

    The hoop is near u = hoop_uv[0] on the side v = hoop_uv[1]; markings are drawn around it.
    """
    W = int(size_m[0] * px_per_m)
    H = int(size_m[1] * px_per_m)
    rng = np.random.default_rng(13)
    base = np.asarray(Image.new("RGB", (W, H), (78, 88, 96)), np.float32) / 255
    n = np.asarray(Image.fromarray((rng.random((H // 8, W // 8)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32) / 255
    base = base * (0.9 + 0.2 * n[..., None])
    img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    lw = max(3, int(0.05 * px_per_m))
    col = (235, 235, 228)

    def P(u, v):
        return (u * px_per_m, (size_m[1] - v) * px_per_m)
    m = 0.15
    d.rectangle([P(m, size_m[1] - m), P(size_m[0] - m, m)], outline=col, width=lw)
    hu, hv = hoop_uv
    # base line 1.575 m behind the ring centre; key (paint) 4.9 wide, 5.8 deep from it
    side = 1 if hv > size_m[1] / 2 else -1
    base_v = hv + side * 1.575
    key_v = base_v - side * 5.8
    d.line([P(m, base_v), P(size_m[0] - m, base_v)], fill=col, width=lw)
    d.rectangle([P(hu - 2.45, max(base_v, key_v)), P(hu + 2.45, min(base_v, key_v))], outline=col, width=lw)
    r = 1.8
    cx, cy = P(hu, key_v)
    d.ellipse([cx - r * px_per_m, cy - r * px_per_m, cx + r * px_per_m, cy + r * px_per_m], outline=col, width=lw)
    # three point line r 6.75 from the ring centre
    hc_v = hv
    r3 = 6.75
    cx, cy = P(hu, hc_v)
    bbox = [cx - r3 * px_per_m, cy - r3 * px_per_m, cx + r3 * px_per_m, cy + r3 * px_per_m]
    if side > 0:
        d.arc(bbox, 0, 180, fill=col, width=lw)
    else:
        d.arc(bbox, 180, 360, fill=col, width=lw)
    for du in (-r3, r3):
        d.line([P(hu + du, base_v), P(hu + du, hc_v)], fill=col, width=lw)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    img.save(path, optimize=True)


def flat(path, rgb, seed=0, var=0.06):
    n = fbm(256, seed, ((8, 0.6), (64, 0.4)))
    v = 1 + (n - 0.5) * var * 2
    arr = np.stack([v * rgb[0], v * rgb[1], v * rgb[2]], axis=-1)
    Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)).save(path, optimize=True)


def asphalt_relief(stem, seed=3):
    rng = np.random.default_rng(seed + 50)
    # aggregate: random bumps 2..5 px
    h = np.zeros((SIZE, SIZE), np.float32)
    for _ in range(int(SIZE * SIZE * 0.012)):
        y, x = rng.integers(0, SIZE, 2)
        h[y, x] = rng.random()
    h = np.asarray(Image.fromarray((h * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
                   .filter(ImageFilter.GaussianBlur(1.2)), np.float32) / 255
    h = h + 0.3 * _noise(SIZE, 1, seed + 51)
    _normal(h, 5.0, f"{stem}_n.png")
    _rough(0.86 + 0.08 * (1 - h) + 0.03 * fbm(SIZE, seed + 52), f"{stem}_r.png")


def wall_relief(stem, seed=11):
    """Board-formed retaining wall: board joints every 1/8 of the tile, wood grain imprint, pores."""
    y = np.linspace(0, 1, SIZE, endpoint=False)[:, None]
    ph = (y * 8) % 1.0
    joint = np.exp(-((np.minimum(ph, 1 - ph) * SIZE / 8) / 1.5) ** 2)
    grain = _noise(SIZE, 1, seed + 41)
    grain = np.asarray(Image.fromarray((grain * 255).astype(np.uint8)).resize((SIZE // 16, SIZE))
                       .resize((SIZE, SIZE), Image.BICUBIC), np.float32) / 255
    h = 0.5 * grain.T * 0.6 - 0.8 * joint - 0.25 * _pits(SIZE, seed + 42) + 0.2 * fbm(SIZE, seed + 43)
    _normal(h, 5.0, f"{stem}_n.png")
    _rough(0.86 + 0.08 * fbm(SIZE, seed + 44) + 0.06 * joint, f"{stem}_r.png")


def tiles_relief(stem):
    """Pavers 0.2 x 0.1 m (same layout as tiles()): chamfered edges, sand joints."""
    pw, ph = SIZE // 10, SIZE // 20
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    row = yy // ph
    off = (pw // 2) * (row % 2)
    lx = (xx - off) % pw
    ly = yy % ph
    d = np.minimum.reduce([lx, pw - 1 - lx, ly, ph - 1 - ly]).astype(np.float32)
    h = np.clip(d / 3.0, 0, 1) + 0.1 * _noise(SIZE, 1, 61)
    _normal(h, 4.0, f"{stem}_n.png")
    _rough(np.where(d < 2, 0.97, 0.82) + 0.04 * fbm(SIZE, 62), f"{stem}_r.png")


def wood_relief(stem, seed=9):
    y = np.linspace(0, 1, SIZE)[:, None]
    n = fbm(SIZE, seed, ((4, 0.5), (32, 0.5)))
    grain = 0.5 + 0.5 * np.sin((y * 40 + n * 6) * math.pi)
    gap = np.exp(-(((y * 6) % 1.0) * SIZE / 6 / 2.0) ** 2) + np.exp(-((1 - (y * 6) % 1.0) * SIZE / 6 / 2.0) ** 2)
    h = 0.3 * grain - 1.2 * gap + 0.1 * _noise(SIZE, 1, seed + 71)
    h = h * np.ones((1, SIZE))
    _normal(h, 4.0, f"{stem}_n.png")
    _rough(0.72 + 0.1 * grain + 0.1 * np.clip(gap, 0, 1), f"{stem}_r.png")


def metal_worn(stem, paint, bare=(0.52, 0.53, 0.55), top=(0.10, 0.40), seed=81, paint_rough=0.55):
    """Round tube texture: u = length (1 m per tile, 1024 px), v = around (256 px, v = 0.25 on top).
    Paint (or dark mill scale) with a band polished bare by grinds on top, longitudinal scratches,
    chips at the band edge."""
    W, H = 1024, 256
    rng = np.random.default_rng(seed)
    v = (np.arange(H)[::-1] + 0.5)[:, None] / H                  # row 0 is v = 1
    edge = 0.035
    a, b = top
    nz = (fbm(SIZE, seed, ((8, 0.5), (32, 0.3), (128, 0.2)))[:H, :W] - 0.5) * 0.06
    wear = np.clip(np.minimum((v - a + nz) / edge, (b - v + nz) / edge), 0, 1)
    scratch = _noise(SIZE, 1, seed + 1)[:H, :W]
    scratch = np.asarray(Image.fromarray((scratch * 255).astype(np.uint8)).resize((W // 64, H))
                         .resize((W, H), Image.BICUBIC), np.float32) / 255
    mott = fbm(SIZE, seed + 2, ((4, 0.5), (16, 0.3), (64, 0.2)))[:H, :W]
    pc = np.array(paint, np.float32) * (0.85 + 0.3 * mott[..., None])
    bc = np.array(bare, np.float32) * (0.8 + 0.4 * scratch[..., None])
    rgb = pc * (1 - wear[..., None]) + bc * wear[..., None]
    Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8)).save(f"{stem}.png", optimize=True)
    _rough(paint_rough + 0.1 * mott - (paint_rough - 0.25) * wear + 0.08 * scratch * wear, f"{stem}_r.png")
    h = 0.4 * scratch * wear + 0.3 * (1 - wear) * mott
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    dy = -(np.roll(h, -1, 0) - np.roll(h, 1, 0)) * 0.5
    n = np.stack([-dx * 3, -dy * 3, np.ones_like(h)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(f"{stem}_n.png", optimize=True)


def leaves_birch(path, seed=91):
    """Birch leaf cluster card (RGBA 512): small rhombic leaves of spring green on thin twigs, round falloff."""
    N = 512
    rng = np.random.default_rng(seed)
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = N / 2
    for _ in range(9):                                   # twigs from the card centre
        a = rng.uniform(0, 2 * math.pi)
        L = rng.uniform(0.25, 0.45) * N
        d.line([(c, c), (c + math.cos(a) * L, c + math.sin(a) * L)], fill=(70, 55, 40, 255), width=2)
    clumps = [(c + N * 0.40 * math.sqrt(rng.random()) * math.cos(a), c + N * 0.40 * math.sqrt(rng.random()) * math.sin(a))
              for a in rng.uniform(0, 2 * math.pi, 26)]   # leaves gather on short shoots: dense clumps, open gaps
    for i in range(2600):
        if i < 2000:
            cx, cy = clumps[i % len(clumps)]
            r, a = N * 0.09 * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        else:
            r, a = N * 0.46 * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
            x, y = c + r * math.cos(a), c + r * math.sin(a)
        if math.hypot(x - c, y - c) > N * 0.47:
            continue
        L = rng.uniform(9, 16)
        w = L * 0.62
        t = rng.uniform(0, math.pi)
        g = rng.uniform(0.75, 1.15) * (1.0 - 0.25 * (math.hypot(x - c, y - c) / (N * 0.46)) ** 2 * rng.random())
        col = (int(min(255, 122 * g)), int(min(255, 160 * g)), int(min(255, 52 * g)), 255)   # young May leaves (frames 061-073)
        pts = [(x + math.cos(t) * L / 2, y + math.sin(t) * L / 2), (x + math.cos(t + 1.57) * w / 2, y + math.sin(t + 1.57) * w / 2),
               (x - math.cos(t) * L / 2, y - math.sin(t) * L / 2), (x - math.cos(t + 1.57) * w / 2, y - math.sin(t + 1.57) * w / 2)]
        d.polygon(pts, fill=col)
    img.save(path, optimize=True)


def spruce_branch(path, seed=93):
    """Spruce branch card (RGBA 512 x 256): stem along u from the trunk (u = 0) to the tip, needled side shoots,
    dark green; the card narrows to the tip."""
    W, H = 512, 256
    rng = np.random.default_rng(seed)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cy = H / 2
    d.line([(0, cy), (W - 4, cy)], fill=(60, 45, 30, 255), width=4)
    for i in range(34):                                  # side shoots
        x0 = 20 + i * (W - 40) / 34
        half = (H / 2 - 8) * (1 - 0.75 * x0 / W)
        for sgn in (-1, 1):
            x1 = x0 + half * 0.7
            y1 = cy + sgn * half
            d.line([(x0, cy), (x1, y1)], fill=(55, 45, 30, 255), width=2)
            for k in range(22):                          # needles along the shoot
                t = k / 22
                px, py = x0 + (x1 - x0) * t, cy + (y1 - cy) * t
                for s2 in (-1, 1):
                    a = math.atan2(y1 - cy, x1 - x0) + s2 * 0.9
                    L = rng.uniform(6, 10)
                    g = rng.uniform(0.8, 1.2)
                    d.line([(px, py), (px + math.cos(a) * L, py + math.sin(a) * L)],
                           fill=(int(30 * g), int(70 * g), int(40 * g), 255), width=2)
    for k in range(60):                                  # needles on the stem
        px = rng.uniform(0, W - 10)
        for s2 in (-1, 1):
            d.line([(px, cy), (px + 6, cy + s2 * 9)], fill=(28, 66, 38, 255), width=2)
    img.save(path, optimize=True)


def bark_birch(path, seed=95):
    """Birch bark around a tube (u = length, v = around): chalk white, black horizontal lenticels."""
    N = 512
    rng = np.random.default_rng(seed)
    n = fbm(N, seed, ((8, 0.6), (64, 0.4)))
    base = np.stack([0.86 * (0.92 + 0.12 * n), 0.85 * (0.92 + 0.12 * n), 0.80 * (0.92 + 0.12 * n)], -1)
    img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    for _ in range(140):                                 # lenticels: short dark dashes around the trunk
        x = rng.uniform(0, N)
        y = rng.uniform(0, N)
        L = rng.uniform(15, 70)
        w = rng.uniform(1.5, 4)
        g = int(rng.uniform(15, 60))
        d.line([(x, y), (x + rng.normal(0, 2), y + L)], fill=(g, g, g), width=int(w))
    for _ in range(25):                                  # dark patches
        x, y = rng.uniform(0, N, 2)
        r = rng.uniform(6, 22)
        d.ellipse([x - r * 0.5, y - r, x + r * 0.5, y + r], fill=(45, 42, 40))
    img.filter(ImageFilter.GaussianBlur(0.6)).save(path, optimize=True)


def build_all(outdir: Path, hoop_uv):
    outdir.mkdir(parents=True, exist_ok=True)
    concrete(outdir / "concrete.png")
    concrete(outdir / "concrete_street.png", base=(0.55, 0.55, 0.53), seed=4, contrast=0.2)
    concrete(outdir / "concrete_dark.png", base=(0.20, 0.20, 0.20), seed=8, contrast=0.25, stains=False)
    asphalt(outdir / "asphalt.png")
    wall(outdir / "wall.png")
    # random graffiti removed (QA-02): murals are projected from the photos by map/tools/bake_graffiti.py
    tiles(outdir / "tiles.png")
    grass(outdir / "grass.png")
    wood(outdir / "wood.png")
    court(outdir / "court.png", hoop_uv=hoop_uv)
    concrete_relief(str(outdir / "concrete"), seed=1, rough=(0.55, 0.78))
    concrete_relief(str(outdir / "concrete_street"), seed=4, rough=(0.72, 0.88), broom=True)
    asphalt_relief(str(outdir / "asphalt"))
    wall_relief(str(outdir / "wall"))
    tiles_relief(str(outdir / "tiles"))
    wood_relief(str(outdir / "wood"))
    metal_worn(str(outdir / "metal_coping"), paint=(0.11, 0.11, 0.12), paint_rough=0.6, seed=81)
    metal_worn(str(outdir / "metal_rail"), paint=(0.78, 0.20, 0.07), paint_rough=0.5, seed=83)
    flat(outdir / "metal_yellow.png", (0.92, 0.72, 0.10), 22)
    flat(outdir / "paint_black.png", (0.06, 0.06, 0.06), 23, var=0.1)
    flat(outdir / "metal_dark.png", (0.16, 0.17, 0.18), 24)
    flat(outdir / "metal_galv.png", (0.55, 0.57, 0.58), 25)
    flat(outdir / "bark.png", (0.30, 0.24, 0.18), 26, var=0.2)
    flat(outdir / "leaves.png", (0.20, 0.36, 0.13), 27, var=0.25)
    leaves_birch(outdir / "leaves_birch.png")
    spruce_branch(outdir / "spruce_branch.png")
    bark_birch(outdir / "bark_birch.png")
    flat(outdir / "soil.png", (0.26, 0.20, 0.14), 28, var=0.2)
    flat(outdir / "board_blue.png", (0.12, 0.30, 0.55), 29)
    flat(outdir / "white.png", (0.92, 0.92, 0.90), 30, var=0.02)
