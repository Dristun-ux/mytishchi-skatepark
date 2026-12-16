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


def concrete(path, base=(0.62, 0.61, 0.58), seed=1, contrast=0.16, stains=True):
    n = fbm(SIZE, seed)
    fine = _noise(SIZE, 1, seed + 99) * 0.5 + _noise(SIZE, 2, seed + 98) * 0.5
    v = 1 + (n - 0.5) * contrast * 2 + (fine - 0.5) * 0.06
    if stains:
        st = fbm(SIZE, seed + 5, ((4, 0.6), (16, 0.4)))
        v *= 1 - np.clip((st - 0.62) * 1.2, 0, 0.12)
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
    flat(outdir / "metal_orange.png", (0.85, 0.30, 0.08), 21)
    flat(outdir / "metal_yellow.png", (0.92, 0.72, 0.10), 22)
    flat(outdir / "paint_black.png", (0.06, 0.06, 0.06), 23, var=0.1)
    flat(outdir / "metal_dark.png", (0.16, 0.17, 0.18), 24)
    flat(outdir / "metal_galv.png", (0.55, 0.57, 0.58), 25)
    flat(outdir / "bark.png", (0.30, 0.24, 0.18), 26, var=0.2)
    flat(outdir / "leaves.png", (0.20, 0.36, 0.13), 27, var=0.25)
    flat(outdir / "soil.png", (0.26, 0.20, 0.14), 28, var=0.2)
    flat(outdir / "board_blue.png", (0.12, 0.30, 0.55), 29)
    flat(outdir / "white.png", (0.92, 0.92, 0.90), 30, var=0.02)
