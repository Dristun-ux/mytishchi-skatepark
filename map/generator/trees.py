"""Trees of the park surroundings (QA-02): silver birches and spruces built from a trunk, branches and
alpha-tested foliage cards. Own procedural work, deterministic (fixed seeds).

Positions come from the drone ortho photo (frame 000, foto_parka/dron/fk_01_drone_topdown.jpg, 14.6 px/m,
origin F1 at pixel 449, 505): crowns picked by eye, species by colour (golden autumn crowns with white trunks =
birch, dark green = spruce). The friend's spring photos (v2_123 = 084, v1_046 = 041) show the same mix: birches
north-west and south, spruces along the east side. Each species has a few variant meshes; every tree is an object
that shares one of them (instances), turned and scaled.
"""
from __future__ import annotations

import math

import numpy as np

S, OX, OY = 14.6, 449, 505          # drone ortho: px per m, origin pixel

# (px, py, crown radius px, species) read off the drone ortho; B = birch, S = spruce
CROWNS_PX = [
    # west, golden birches
    (55, 300, 55, "B"), (25, 195, 30, "B"), (45, 445, 45, "B"), (135, 255, 35, "B"), (120, 390, 35, "B"),
    (20, 520, 30, "B"),
    # south-west
    (90, 770, 75, "B"), (45, 620, 25, "B"), (170, 690, 30, "B"), (30, 845, 30, "B"),
    # south
    (600, 800, 40, "B"), (760, 780, 60, "B"), (690, 735, 30, "B"), (465, 765, 22, "B"), (375, 825, 22, "B"),
    (325, 830, 18, "B"),
    # south-east and east, pale birches with white trunks
    (945, 825, 25, "B"), (995, 820, 28, "B"), (1060, 800, 30, "B"), (1100, 600, 45, "B"), (1220, 600, 50, "B"),
    (1150, 740, 55, "B"), (1250, 770, 40, "B"), (1270, 690, 30, "B"), (1240, 235, 40, "B"),
    # north
    (370, 35, 35, "B"), (450, 30, 40, "B"), (215, 25, 40, "B"), (1100, 15, 30, "B"),
    # spruces: the row along the east side and a few south-west
    (1050, 262, 22, "S"), (1055, 355, 20, "S"), (1095, 378, 18, "S"), (1125, 410, 20, "S"), (1060, 425, 18, "S"),
    (1125, 465, 25, "S"), (1070, 478, 18, "S"), (1165, 500, 20, "S"), (1195, 455, 20, "S"), (250, 770, 15, "S"),
    (315, 755, 18, "S"), (640, 8, 15, "S"),
]


def crowns():
    """[(x, y, crown radius m, species)] in plan metres."""
    return [((px - OX) / S, (OY - py) / S, r / S, sp) for px, py, r, sp in CROWNS_PX]


# ------------------------------------------------------------------------------------------------ geometry
def tapered_tube(path, radii, sides=8, tile=1.0):
    """Tube with a radius per path point; returns verts, faces, per-loop uv (u = length / tile, v = around)."""
    P = np.asarray(path, float)
    radii = np.asarray(radii, float)
    n = len(P)
    T = np.zeros_like(P)
    T[1:-1] = P[2:] - P[:-2]
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    ref = np.array([1.0, 0, 0]) if abs(T[0][2]) > 0.9 else np.array([0, 0, 1.0])
    N = np.cross(ref, T[0])
    N /= np.linalg.norm(N)
    verts = []
    for i in range(n):
        if i > 0:
            N = N - np.dot(N, T[i]) * T[i]
            N /= np.linalg.norm(N)
        B = np.cross(T[i], N)
        for k in range(sides):
            a = 2 * math.pi * k / sides
            verts.append(P[i] + radii[i] * (math.cos(a) * N + math.sin(a) * B))
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]) / tile
    faces, uv = [], []
    for i in range(n - 1):
        for k in range(sides):
            a = i * sides + k
            b = i * sides + (k + 1) % sides
            faces.append((a, b, b + sides, a + sides))
            v0, v1 = k / sides, (k + 1) / sides
            uv += [(s[i], v0), (s[i], v1), (s[i + 1], v1), (s[i + 1], v0)]
    return np.array(verts), faces, uv


def card(center, normal, up, w, h):
    """Quad facing `normal`; returns 4 verts and their uv (0..1)."""
    n = np.asarray(normal, float)
    n /= np.linalg.norm(n)
    u = np.cross(up, n)
    if np.linalg.norm(u) < 1e-6:
        u = np.cross([1.0, 0, 0], n)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    c = np.asarray(center, float)
    V = [c - u * w / 2 - v * h / 2, c + u * w / 2 - v * h / 2, c + u * w / 2 + v * h / 2, c - u * w / 2 + v * h / 2]
    return V, [(0, 0), (1, 0), (1, 1), (0, 1)]


class MeshBuf:
    def __init__(self):
        self.V, self.F, self.UV, self.M = [], [], [], []

    def add(self, verts, faces, uv, mat):
        o = len(self.V)
        self.V += [tuple(v) for v in verts]
        self.F += [tuple(o + i for i in f) for f in faces]
        self.UV += list(uv)
        self.M += [mat] * len(faces)

    def quad(self, verts, uv, mat):
        self.add(verts, [(0, 1, 2, 3)], uv, mat)


def birch(H, seed):
    """Silver birch of height H: slightly bent white trunk, upswept branches, oval crown of leaf cards.
    Returns (trunk MeshBuf, crown MeshBuf); crown materials: 0 = bark (branches), 1 = leaves."""
    rng = np.random.default_rng(seed)
    trunk, crown = MeshBuf(), MeshBuf()
    nseg = 10
    z = np.linspace(-0.2, 0.92 * H, nseg)
    bend = np.cumsum(rng.normal(0, 0.04 * H / nseg, (nseg, 2)), axis=0)
    path = np.column_stack([bend, z])
    r0 = 0.012 * H + 0.04
    radii = r0 * (1 - 0.85 * np.clip(z / (0.92 * H), 0, 1)) + 0.01
    v, f, uv = tapered_tube(path, radii, 8)
    trunk.add(v, f, uv, 0)
    cz, rz, rr = 0.66 * H, 0.30 * H, 0.21 * H
    for k in range(9):                                   # main branches, swept up
        t = rng.uniform(0.40, 0.85)
        p0 = np.array([np.interp(t * 0.92 * H, z, path[:, 0]), np.interp(t * 0.92 * H, z, path[:, 1]), t * 0.92 * H])
        a = rng.uniform(0, 2 * math.pi)
        L = rr * rng.uniform(0.6, 1.0)
        d = np.array([math.cos(a), math.sin(a), rng.uniform(0.6, 1.2)])
        d /= np.linalg.norm(d)
        pts = [p0, p0 + d * L * 0.5 + np.array([0, 0, 0.05 * L]), p0 + d * L]
        v, f, uv = tapered_tube(pts, [0.035 * r0 / 0.1 + 0.01, 0.02, 0.008], 5)
        crown.add(v, f, uv, 0)
    for _ in range(int(55 + H * 3)):                     # leaf cards, denser at the shell
        while True:
            q = rng.uniform(-1, 1, 3)
            if 0.35 < np.linalg.norm(q) <= 1.0:
                break
        c = np.array([q[0] * rr, q[1] * rr, cz + q[2] * rz])
        nrm = rng.normal(0, 1, 3)
        sz = rng.uniform(1.1, 1.7) * (H / 14) ** 0.5
        V, U = card(c, nrm, [0, 0, 1], sz, sz)
        crown.quad(V, U, 1)
        # hanging twigs of the birch: some cards nearly vertical at the crown bottom
    for _ in range(int(H)):
        a = rng.uniform(0, 2 * math.pi)
        c = np.array([math.cos(a) * rr * 0.8, math.sin(a) * rr * 0.8, cz - rz * rng.uniform(0.3, 0.8)])
        V, U = card(c, [math.cos(a), math.sin(a), 0.0], [0, 0, 1], 0.9, 1.6)
        crown.quad(V, U, 1)
    return trunk, crown


def spruce(H, seed):
    """Norway spruce of height H: straight trunk, whorls of drooping branch cards forming a cone."""
    rng = np.random.default_rng(seed)
    trunk, crown = MeshBuf(), MeshBuf()
    z = np.linspace(-0.2, 0.98 * H, 6)
    path = np.column_stack([np.zeros(6), np.zeros(6), z])
    radii = (0.02 * H + 0.03) * (1 - 0.9 * np.clip(z / H, 0, 1)) + 0.008
    v, f, uv = tapered_tube(path, radii, 7)
    trunk.add(v, f, uv, 0)
    R = 0.24 * H + 0.2
    zs = np.arange(0.08 * H, 0.96 * H, max(0.18, 0.05 * H))
    for i, zz in enumerate(zs):
        L = R * (1 - zz / H) ** 0.85 + 0.12
        nb = 7 if L > 0.6 else 5
        off = rng.uniform(0, 2 * math.pi)
        for k in range(nb):
            a = off + 2 * math.pi * k / nb + rng.normal(0, 0.12)
            d = np.array([math.cos(a), math.sin(a), 0.0])
            droop = math.radians(rng.uniform(8, 22))
            tip = np.array([0, 0, zz]) + d * L * math.cos(droop) - np.array([0, 0, L * math.sin(droop)])
            mid = (np.array([0, 0, zz]) + tip) / 2
            side = np.cross([0, 0, 1.0], d)
            nrm = np.cross(tip - np.array([0, 0, zz]), side)
            w = max(0.35, 0.5 * L)
            # card along the branch: u from the trunk to the tip
            ax = (tip - np.array([0, 0, zz])) / np.linalg.norm(tip - np.array([0, 0, zz]))
            sd = side * w / 2
            V = [np.array([0, 0, zz]) - sd, tip - sd, tip + sd, np.array([0, 0, zz]) + sd]
            crown.quad(V, [(0, 0), (1, 0), (1, 1), (0, 1)], 1)
            _ = (mid, nrm, ax)
    # top: two crossed cards
    for a in (0.0, math.pi / 2):
        d = np.array([math.cos(a), math.sin(a), 0.0])
        top = np.array([0, 0, 0.9 * H])
        V = [top - d * 0.25, top + d * 0.25, top + d * 0.05 + np.array([0, 0, 0.12 * H]),
             top - d * 0.05 + np.array([0, 0, 0.12 * H])]
        crown.quad(V, [(0, 0.2), (0, 0.8), (1, 0.55), (1, 0.45)], 1)
    return trunk, crown
