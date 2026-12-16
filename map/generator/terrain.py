"""Ground surface of the whole park as one constrained triangulation.

The plan is split into faces (polygons bounded by walls, copings and park borders). Every face has
its own height rule:
  floor  : Z = max(base level, ramps)      ramps rise from the base to their top line (coping)
  shepard: Z = inverse-distance blend of the top lines around a deck (exact on each line)
  custom : niche of the eurogap, outer bank P2, outside ground
Where neighbouring faces (or the two sides of a ramp end) have different heights, the vertices are
duplicated and a vertical wall is inserted, so drops, end cuts and retaining walls stay sharp.

All coordinates: metres, plan X right, Y up, Z up, origin of F1 (drawings/current/XY.csv).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

from plan import Params, keyframes_by_points, load_xy

# ----------------------------------------------------------------------------------------------
# transition shapes: cubic Bezier (0,0) (a,0) (b,c) (1,1); u = 0 at the toe, 1 at the top edge
# taken from the section builder in drawings/build.py
SHAPES = {
    "quarter": (0.56, 0.955, 0.50),   # generic quarter
    "roll": (0.35, 0.68, 1.00),       # section A (roll-in)
    "rollB": (0.36, 0.74, 1.00),      # section B, smooth side of the funbox
    "pocket": (0.55, 0.94, 0.53),     # section B, steep side (Q2)
    "spineW": (0.582, 0.958, 0.481),  # section E, west face of the spine (S1)
    "spineE": (0.496, 0.952, 0.525),  # section E, east face of the spine (S2)
    "q3": (0.55, 0.964, 0.558),       # section D, street side of Q3
    "q4": (0.627, 0.947, 0.497),      # section D, Q4
    "volcano": (0.60, 0.833, 0.33),   # section V
    "wallride": (0.45, 0.975, 0.40),  # steep side wall of N4 (markup 155)
    "linear": None,
}
SHAPE_NAMES = list(SHAPES)


def _shape_lut(name, n=4001):
    if SHAPES[name] is None:
        u = np.linspace(0, 1, n)
        return u, u
    a, b, c = SHAPES[name]
    t = np.linspace(0, 1, n)
    s = 1 - t
    x = 3 * s * s * t * a + 3 * s * t * t * b + t ** 3
    y = 3 * s * t * t * c + t ** 3
    return x, y


_LUT = {k: _shape_lut(k) for k in SHAPES}


def shape_value(name, u):
    x, y = _LUT[name]
    return np.interp(np.clip(u, 0, 1), x, y)


def shape_slope(name, u):
    """dv/du of the profile (for mesh row spacing)."""
    x, y = _LUT[name]
    dydx = np.gradient(y) / np.maximum(np.gradient(x), 1e-12)
    return np.interp(np.clip(u, 0, 1), x, dydx)


# ----------------------------------------------------------------------------------------------
def densify(pts, step, keep=True):
    pts = np.asarray(pts, float)
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        L = float(np.hypot(*(b - a)))
        if L < 1e-9:
            continue
        n = max(1, int(math.ceil(L / step)))
        for i in range(1, n + 1):
            out.append(a + (b - a) * i / n)
    return np.array(out)


def smooth_along(v, s, sigma):
    if sigma <= 0 or len(v) < 3:
        return v
    out = np.empty_like(v)
    for i, si in enumerate(s):
        w = np.exp(-0.5 * ((s - si) / sigma) ** 2)
        out[i] = np.sum(w * v) / np.sum(w)
    return out


def smooth_odd(v, t, sigma):
    """Gaussian smoothing along parameter t with odd reflection at both ends: end values and end
    slopes are kept, so a smoothed toe still meets its neighbours exactly at the chain ends."""
    v = np.asarray(v, float)
    t = np.asarray(t, float)
    if sigma <= 0 or len(v) < 3:
        return v.copy()
    span = 3 * sigma
    l = t <= t[0] + span
    r = t >= t[-1] - span
    tl = 2 * t[0] - t[l][::-1]
    vl = 2 * v[0] - v[l][::-1]
    tr_ = 2 * t[-1] - t[r][::-1]
    vr = 2 * v[-1] - v[r][::-1]
    T = np.concatenate([tl[:-1], t, tr_[1:]])
    Vv = np.concatenate([vl[:-1], v, vr[1:]])
    out = np.empty_like(v)
    for i, ti in enumerate(t):
        m = np.abs(T - ti) < span
        w = np.exp(-0.5 * ((T[m] - ti) / sigma) ** 2)
        out[i] = np.sum(w * Vv[m]) / np.sum(w)
    out[0], out[-1] = v[0], v[-1]
    return out


def seg_nearest(P, V):
    """Nearest point on polyline V for points P. Returns (dist, seg index, t in [0,1])."""
    a = V[:-1]
    b = V[1:]
    ab = b - a
    L2 = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-18)
    best_d = np.full(len(P), np.inf)
    best_i = np.zeros(len(P), int)
    best_t = np.zeros(len(P))
    CH = max(1, 4_000_000 // max(1, len(a)))
    for k in range(0, len(P), CH):
        p = P[k:k + CH]
        rel = p[:, None, :] - a[None, :, :]
        t = np.clip(np.einsum("mnj,nj->mn", rel, ab) / L2[None, :], 0, 1)
        q = a[None, :, :] + t[..., None] * ab[None, :, :]
        d = np.hypot(p[:, None, 0] - q[..., 0], p[:, None, 1] - q[..., 1])
        i = np.argmin(d, axis=1)
        r = np.arange(len(p))
        best_d[k:k + CH] = d[r, i]
        best_i[k:k + CH] = i
        best_t[k:k + CH] = t[r, i]
    return best_d, best_i, best_t


# ----------------------------------------------------------------------------------------------
@dataclass
class Part:
    pts: np.ndarray
    shape: str
    D: object = "toe"          # "toe" (ray to the toe line) or a number


@dataclass
class Chain:
    """A transition along a top line. side 'L' or 'R' of the drawing direction is the down side."""
    name: str
    parts: list
    side: str
    zbot: float
    anchors: list                       # [(x, y, z_top)]
    toe: np.ndarray | None = None
    cut_start: bool = True
    cut_end: bool = True
    smooth_anchor: bool = True
    blend: float = 0.6                  # half width of shape blending at part joints
    d_minmax: tuple = (0.3, 4.0)
    d_sigma: float = 0.35
    step: float = 0.20
    ztop_fn: object = None              # optional f(x, y) -> z overriding anchors

    def __post_init__(self):
        pts, shp, dspec, bounds = [], [], [], []
        for k, part in enumerate(self.parts):
            p = densify(part.pts, self.step)
            if pts and np.allclose(pts[-1], p[0], atol=1e-6):
                p = p[1:]
            if k > 0:
                bounds.append(len(pts))
            for q in p:
                pts.append(q)
                shp.append(SHAPE_NAMES.index(part.shape))
                dspec.append(part.D)
        V = np.array(pts)
        self.V = V
        seg = np.linalg.norm(np.diff(V, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])
        e = np.diff(V, axis=0) / np.maximum(seg[:, None], 1e-12)
        self.e = e
        nl = np.column_stack([-e[:, 1], e[:, 0]])
        self.n = nl if self.side == "L" else -nl
        # vertex normals (average of adjacent segment normals)
        vn = np.zeros_like(V)
        vn[:-1] += self.n
        vn[1:] += self.n
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
        self.vn = vn
        # top heights
        if self.ztop_fn is not None:
            self.ztop = np.array([self.ztop_fn(x, y) for x, y in V])
        else:
            f = keyframes_by_points(V, self.anchors, smooth=self.smooth_anchor)
            self.ztop = f(self.s)
        # shape weights, blended around part joints
        K = len(SHAPE_NAMES)
        W = np.zeros((len(V), K))
        W[np.arange(len(V)), np.array(shp)] = 1.0
        Ws = W.copy()
        for bi in bounds:
            sb = self.s[bi]
            a_shape = shp[bi - 1]
            b_shape = shp[bi]
            if a_shape == b_shape:
                continue
            m = np.abs(self.s - sb) < self.blend
            t = np.clip((self.s[m] - (sb - self.blend)) / (2 * self.blend), 0, 1)
            t = t * t * (3 - 2 * t)
            Ws[m] = 0
            Ws[m, a_shape] = 1 - t
            Ws[m, b_shape] = t
        self.W = Ws
        # convex vertices (turn away from the down side)
        cr = e[:-1, 0] * e[1:, 1] - e[:-1, 1] * e[1:, 0]
        self.convex = (cr < -1e-9) if self.side == "L" else (cr > 1e-9)
        # ---- loft: every top vertex gets one toe point (fans at sharp convex corners) ----
        # The surface is the bilinear strip between the top line and the toe points, so neighbouring
        # cross-sections never cross and the height is single valued (no max over overlapping slabs).
        self._loft(dspec)

    # ------------------------------------------------------------------------------------------
    def _loft(self, dspec):
        V, s, n = self.V, self.s, self.n
        N = len(V)
        vn = self.vn
        # direction field: vertex normals smoothed along the line over about half the depth
        toe_line = LineString(self.toe) if self.toe is not None else None
        fixed = np.array([ds != "toe" for ds in dspec])
        Dfix = np.array([float(ds) if ds != "toe" else np.nan for ds in dspec])
        # sharp convex corners -> fan rays from the same top point
        A, dirs, src, Wv, zt, sv = [], [], [], [], [], []
        for i in range(N):
            if 0 < i < N - 1 and self.convex[i - 1]:
                a0 = math.atan2(n[i - 1][1], n[i - 1][0])
                a1 = math.atan2(n[i][1], n[i][0])
                da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
                if abs(da) > math.radians(12):
                    k = int(math.ceil(abs(da) / math.radians(3)))
                    for j in range(k + 1):
                        a = a0 + da * j / k
                        A.append(V[i]); dirs.append((math.cos(a), math.sin(a))); src.append(i)
                    continue
            A.append(V[i]); dirs.append(vn[i]); src.append(i)
        A = np.array(A, float)
        dirs = np.array(dirs, float)
        src = np.array(src)
        corner = np.zeros(len(A), bool)
        corner[1:] |= src[1:] == src[:-1]
        corner[:-1] |= src[1:] == src[:-1]
        # smoothing parameter: arc length of the top line, fans count with their arc at the typical depth
        Dtyp = float(np.nanmedian(np.where(fixed, Dfix, 2.0)))
        dA = np.linalg.norm(np.diff(A, axis=0), axis=1)
        dang = np.abs(np.arctan2(dirs[:-1, 0] * dirs[1:, 1] - dirs[:-1, 1] * dirs[1:, 0],
                                 np.einsum("ij,ij->i", dirs[:-1], dirs[1:])))
        sa = np.concatenate([[0.0], np.cumsum(np.maximum(dA, dang * Dtyp * 0.5) + 1e-6)])
        self.Lt = sa
        # smooth directions (not at fans) so that rays on concave bends spread instead of crossing
        sig = max(0.15, 0.35 * Dtyp)
        ds_ = dirs.copy()
        for c in range(2):
            sm = smooth_odd(dirs[:, c], sa, sig)
            ds_[:, c] = np.where(corner, dirs[:, c], sm)
        dirs = ds_ / np.maximum(np.linalg.norm(ds_, axis=1, keepdims=True), 1e-12)
        # toe points
        B = np.full_like(A, np.nan)
        fx = fixed[src]
        if toe_line is not None and (~fx).any():
            sig_toe = np.full(len(A), np.nan)
            for j in np.nonzero(~fx)[0]:
                ray = LineString([A[j] + dirs[j] * 0.02, A[j] + dirs[j] * 8.0])
                hit = ray.intersection(toe_line)
                if hit.is_empty:
                    continue
                pts_hit = np.array([c for g in getattr(hit, "geoms", [hit]) for c in g.coords])
                q = pts_hit[np.argmin(np.linalg.norm(pts_hit - A[j], axis=1))]
                sig_toe[j] = toe_line.project(Point(q))
            ok = ~np.isnan(sig_toe)
            if ok.sum() >= 2:
                idx = np.nonzero(~fx)[0]
                st = sig_toe[idx]
                good = ~np.isnan(st)
                st = np.interp(np.arange(len(idx)), np.nonzero(good)[0], st[good])
                # monotone along the line (same order as the top line), then smoothed
                sgn = 1.0 if st[-1] >= st[0] else -1.0
                up = np.maximum.accumulate(sgn * st)
                dn = np.minimum.accumulate((sgn * st)[::-1])[::-1]
                st = sgn * 0.5 * (up + dn)
                st = smooth_odd(st, sa[idx], self.d_sigma)
                for j, v in zip(idx, st):
                    p = toe_line.interpolate(float(v))
                    B[j] = (p.x, p.y)
        # fixed depth (or toe not reached): offset along the smoothed direction
        D0 = np.where(fx, Dfix[src], np.nan)
        miss = np.isnan(B[:, 0])
        if miss.any():
            Dm = D0.copy()
            have = ~np.isnan(B[:, 0])
            if have.any():
                Dh = np.linalg.norm(B[have] - A[have], axis=1)
                Dm[miss & np.isnan(Dm)] = np.interp(np.nonzero(miss & np.isnan(Dm))[0], np.nonzero(have)[0], Dh)
            Dm[np.isnan(Dm)] = 1.5
            B[miss] = A[miss] + dirs[miss] * Dm[miss, None]
        # depth limits, smoothing of depth across fixed/toe junctions
        Dv = np.linalg.norm(B - A, axis=1)
        dvec = (B - A) / np.maximum(Dv[:, None], 1e-12)
        Dc = np.clip(Dv, *self.d_minmax)
        Dc = np.where(fx, D0, Dc)
        if fx.any() and (~fx).any():
            Ds = smooth_odd(Dc, sa, self.d_sigma)
            Dc = np.where(fx & (np.abs(Ds - Dc) < 1e-9), Dc, Ds)
        B = A + dvec * Dc[:, None]
        self.LA, self.LB, self.Lsrc = A, B, src
        self.Lzt = self.ztop[src]
        self.LW = self.W[src]
        # strip quads and spatial index
        quads = [Polygon([A[i], A[i + 1], B[i + 1], B[i]]) for i in range(len(A) - 1)]
        self.Lquads = quads
        self.Ltree = shapely.STRtree(quads)
        self.crossings = int(sum(1 for i in range(len(A) - 1)
                                 if LineString([A[i], B[i]]).crosses(LineString([A[i + 1], B[i + 1]]))))
        # compatibility fields (per top vertex)
        Dt = np.zeros(N)
        vnt = np.zeros((N, 2))
        for j, i in enumerate(src):
            Dt[i] = Dc[j]
            vnt[i] = dvec[j]
        self.D = Dt
        self.vn = vnt
        self.Dmax = float(Dc.max())
        lo = np.minimum(A.min(axis=0), B.min(axis=0)) - 0.1
        hi = np.maximum(A.max(axis=0), B.max(axis=0)) + 0.1
        self.bbox = (lo, hi)

    # profile value with blended shapes
    def _v(self, u, Wm):
        v = np.zeros_like(u)
        for k, name in enumerate(SHAPE_NAMES):
            wk = Wm[:, k]
            if np.any(wk > 0):
                v += wk * shape_value(name, u)
        return v

    def locate(self, P):
        """Strip coordinates of points: (point index, quad index, f along, w across: 0 top, 1 toe)."""
        P = np.asarray(P, float)
        pi, qi = self.Ltree.query(shapely.points(P), predicate="dwithin", distance=2e-3)
        if len(pi) == 0:
            return pi, qi, np.zeros(0), np.zeros(0)
        A0, A1 = self.LA[qi], self.LA[qi + 1]
        B0, B1 = self.LB[qi], self.LB[qi + 1]
        X = P[pi]
        # Newton on X = A0 + f (A1-A0) + w (B0-A0) + f w (A0-A1-B0+B1)
        e1, e2, e3 = A1 - A0, B0 - A0, A0 - A1 - B0 + B1
        f = np.full(len(pi), 0.5)
        w = np.full(len(pi), 0.5)
        for _ in range(12):
            R = A0 + f[:, None] * e1 + w[:, None] * e2 + (f * w)[:, None] * e3 - X
            J00 = e1[:, 0] + w * e3[:, 0]
            J10 = e1[:, 1] + w * e3[:, 1]
            J01 = e2[:, 0] + f * e3[:, 0]
            J11 = e2[:, 1] + f * e3[:, 1]
            det = J00 * J11 - J01 * J10
            det = np.where(np.abs(det) < 1e-14, 1e-14, det)
            df = (J11 * R[:, 0] - J01 * R[:, 1]) / det
            dw = (-J10 * R[:, 0] + J00 * R[:, 1]) / det
            f -= df
            w -= dw
        R = A0 + f[:, None] * e1 + w[:, None] * e2 + (f * w)[:, None] * e3 - X
        # strict along the strip (neighbouring quads share the ray, end rays are cuts with walls),
        # lenient only on the top-line side
        good = (np.hypot(R[:, 0], R[:, 1]) < 1e-6) & (f > -1e-9) & (f < 1 + 1e-9) & \
            (w > -2e-3 / np.maximum(self.D.max(), 1e-3)) & (w < 1 + 1e-4)
        return pi[good], qi[good], np.clip(f[good], 0, 1), np.clip(w[good], 0, 1)

    def eval(self, P):
        """Height of the transition at P (-inf where the strip does not cover P)."""
        P = np.asarray(P, float)
        Z = np.full(len(P), -np.inf)
        if len(P) == 0:
            return Z
        lo, hi = self.bbox
        idx = np.nonzero(np.all((P >= lo) & (P <= hi), axis=1))[0]
        if len(idx) == 0:
            return Z
        pi, qi, f, w = self.locate(P[idx])
        if len(pi) == 0:
            return Z
        zt = self.Lzt[qi] * (1 - f) + self.Lzt[qi + 1] * f
        Wm = self.LW[qi] * (1 - f[:, None]) + self.LW[qi + 1] * f[:, None]
        z = self.zbot + (zt - self.zbot) * self._v(1 - w, Wm)
        best = np.full(len(idx), -np.inf)
        np.maximum.at(best, pi, z)
        Z[idx] = best
        return Z

    def strip_uv(self, P):
        """(s along the top line, arc length down the profile from the top) in metres, nan outside."""
        P = np.asarray(P, float)
        out = np.full((len(P), 2), np.nan)
        pi, qi, f, w = self.locate(P)
        if len(pi) == 0:
            return out
        s_top = self.s[self.Lsrc]
        s_q = s_top[qi] * (1 - f) + s_top[qi + 1] * f
        # arc length of the profile from the top (u = 1) down to u = 1 - w
        D = np.linalg.norm((self.LB[qi] - self.LA[qi]) * (1 - f[:, None]) + (self.LB[qi + 1] - self.LA[qi + 1]) * f[:, None], axis=1)
        zt = self.Lzt[qi] * (1 - f) + self.Lzt[qi + 1] * f
        Wm = self.LW[qi] * (1 - f[:, None]) + self.LW[qi + 1] * f[:, None]
        H = zt - self.zbot
        ts = np.linspace(0, 1, 33)
        arc = np.zeros(len(pi))
        for a, b in zip(ts[:-1], ts[1:]):
            wa, wb = w * a, w * b
            za = self._v(1 - wa, Wm) * H
            zb_ = self._v(1 - wb, Wm) * H
            arc += np.hypot((wb - wa) * D, zb_ - za)
        res = np.column_stack([s_q, arc])
        # one value per point (first hit)
        first = np.unique(pi, return_index=True)[1]
        out[pi[first]] = res[first]
        return out

    def nearest_ztop(self, P):
        d, i, t = seg_nearest(P, self.V)
        return d, self.ztop[i] * (1 - t) + self.ztop[i + 1] * t

    def end_cuts(self):
        out = []
        if self.cut_start:
            out.append((self.LA[0], self.LB[0] + (self.LB[0] - self.LA[0]) * 0.05 / max(self.D[0], 1e-3)))
        if self.cut_end:
            out.append((self.LA[-1], self.LB[-1] + (self.LB[-1] - self.LA[-1]) * 0.05 / max(self.D[-1], 1e-3)))
        return out


@dataclass
class Radial:
    """Volcano: plateau radius r0 at z_top, toe radius r1 at z_bot."""
    name: str
    c: tuple
    r0: float
    r1: float
    ztop: float
    zbot: float
    shape: str = "volcano"

    def eval(self, P):
        r = np.hypot(P[:, 0] - self.c[0], P[:, 1] - self.c[1])
        u = 1 - (r - self.r0) / (self.r1 - self.r0)
        z = self.zbot + (self.ztop - self.zbot) * shape_value(self.shape, u)
        z = np.where(r <= self.r0, self.ztop, z)
        return np.where(r <= self.r1, z, -np.inf)


@dataclass
class Master:
    """Line with known top height for Shepard interpolation on decks."""
    name: str
    V: np.ndarray
    z: np.ndarray

    def nearest_ztop(self, P):
        d, i, t = seg_nearest(P, self.V)
        return d, self.z[i] * (1 - t) + self.z[i + 1] * t


def master_from_chain(ch: Chain, i0=0, i1=None):
    return Master(ch.name, ch.V[i0:i1], ch.ztop[i0:i1])


def master_const(name, pts, z, step=0.25):
    V = densify(pts, step)
    return Master(name, V, np.full(len(V), float(z)))


# ----------------------------------------------------------------------------------------------
@dataclass
class Face:
    label: str
    kind: str                         # floor | shepard | custom
    base: float = 0.0
    ramps: list = field(default_factory=list)
    masters: list = field(default_factory=list)
    power: float = 6.0
    fn: object = None
    material: str = "concrete"
    polys: list = field(default_factory=list)

    def eval(self, P):
        P = np.asarray(P, float)
        if self.kind == "floor":
            Z = np.full(len(P), float(self.base))
            for r in self.ramps:
                Z = np.maximum(Z, r.eval(P))
            return Z
        if self.kind == "shepard":
            num = np.zeros(len(P))
            den = np.zeros(len(P))
            exact = np.full(len(P), np.nan)
            for m in self.masters:
                d, z = m.nearest_ztop(P)
                hit = d < 1e-7
                exact = np.where(hit & np.isnan(exact), z, exact)
                w = 1.0 / np.maximum(d, 1e-7) ** self.power
                num += w * z
                den += w
            Z = num / den
            return np.where(np.isnan(exact), Z, exact)
        return self.fn(P)


# ----------------------------------------------------------------------------------------------
class Model:
    def __init__(self, P: Params | None = None):
        self.P = P or Params()
        self.L = load_xy()
        self._build()

    def xy(self, ident):
        return self.L[ident]["pts"].copy()

    def _build(self):
        P, L = self.P, self.xy
        zb = P["levels.bowl_floor"]
        hr = lambda k: zb + P[f"heights_rel_bowl.{k}"]
        z_q1 = hr("Q1")
        z_a = hr("A_top")
        z_q2 = hr("Q2")
        z_fun = hr("funbox_table")
        z_sp = hr("spine")
        z_sps = hr("spine_south")
        z_q3 = P["heights_abs.ridge_Q3"]         # sheet 06 D-D': flat ridge 1.65 from Q3 to Q4
        z_crest = P["heights_abs.ridge_Q3"]
        z_q4 = P["heights_abs.Q4_top"]
        z_l1 = hr("L1")
        z_ne = zb + P["levels.ne_deck_rel"]
        z_c1 = hr("C1")
        z_v = hr("volcano")
        self.levels = dict(zb=zb, q1=z_q1, a=z_a, q2=z_q2, fun=z_fun, spine=z_sp, q3=z_q3, crest=z_crest,
                           q4=z_q4, l1=z_l1, ne=z_ne, c1=z_c1, volcano=z_v)
        T1 = L("T1")
        # ---------------- upper bowl: west chain Q1 - A - Q2 - S1 (down side left) ----------------
        S1 = L("S1")
        q2 = L("Q2")
        self.W = Chain(
            "W", [Part(L("Q1"), "quarter"), Part(L("A"), "roll"), Part(q2, "pocket"),
                  Part(S1, "spineW", D=1.65)],
            side="L", zbot=zb, toe=T1, cut_start=True, cut_end=True,
            anchors=[(7.6, 26.5, z_q1), (7.6, 23.5, z_q1), (7.42, 22.1, z_a), (6.2, 15.2, z_a),
                     (8.6, 12.85, z_q2), (11.8, 10.8, z_q2), (13.2, 11.65, z_q2 - 0.12),
                     (14.54, 12.96, z_fun), (15.6, 14.0, z_fun + 0.10), (16.0, 15.0, z_sps),
                     (16.03, 17.0, z_sp), (16.05, 19.45, z_sp)], d_minmax=(1.2, 3.2))
        # ---------------- east chain S2 - B - Q3 (down side left) ----------------
        self.E = Chain(
            "E", [Part(L("S2"), "spineE", D=1.25), Part(L("B"), "rollB"), Part(L("Q3"), "q3")],
            side="L", zbot=zb, toe=T1,
            anchors=[(16.15, 19.45, z_sp), (16.15, 17.0, z_sp), (16.75, 14.85, z_sps),
                     (17.0, 14.0, z_fun + 0.10), (15.43, 12.07, z_fun), (14.2, 10.8, z_fun + 0.03),
                     (13.6, 9.0, z_fun + 0.15), (14.4, 7.1, z_q3), (37.2, 1.8, z_q3)],
            d_minmax=(1.1, 3.0))
        # ---------------- N bank + L wall (down side right) ----------------
        l2_top = lambda y: z_l1 - P["heights_rel_bowl.L2_drop_total"] * np.clip(
            (P["heights_rel_bowl.L2_drop_start_y"] - y) / (P["heights_rel_bowl.L2_drop_start_y"] - 9.1), 0, 1)
        self.l2_top = l2_top
        n2 = L("N2")
        n2 = np.vstack([[24.8, 26.62], n2[1:]])          # extend the bank to the outer bank P2
        n1 = np.vstack([[22.65, 26.55], L("N1")[1:]])
        toeL = np.vstack([n1, L("T2")[1:]])
        self.Lw = Chain(
            "L", [Part(n2, "linear", D="toe"), Part(L("L1"), "quarter"), Part(L("L2"), "quarter")],
            side="R", zbot=zb, toe=toeL, anchors=[(0, 0, 0)],
            ztop_fn=lambda x, y: float(l2_top(y)) if x > 30.0 else z_l1, blend=0.8, d_minmax=(1.6, 2.6))
        self.N_bank_x = (22.65, 24.8)
        # ---------------- volcano ----------------
        self.V = Radial("V", (23.55, 12.35), 0.60, 2.65, z_v, zb)
        # ---------------- eurogap bank (down side right = south) ----------------
        self.Ebank = Chain("E7", [Part(np.array([[30.9, 11.25], [37.2, 11.25]]), "linear", D=2.10)],
                           side="R", zbot=zb, anchors=[(30.9, 11.25, z_ne), (37.2, 11.25, z_ne)])
        self.kicker = Chain("E3", [Part(np.array([[33.05, 11.7], [34.75, 11.7]]), "linear",
                                        D=1.50)], side="L", zbot=z_ne,
                            anchors=[(33.05, 11.7, z_ne + P["heights_rel_bowl.eurogap_kick"]),
                                     (34.75, 11.7, z_ne + P["heights_rel_bowl.eurogap_kick"])])
        # back roll of the L deck down to the NE deck (down side right = east)
        self.back = Chain("L1back", [Part(np.array([[30.9, 14.9], [31.0, 20.5], [30.6, 26.85]]), "roll",
                                          D=P["transitions.L1_back_width"])],
                          side="R", zbot=z_ne, anchors=[(30.9, 14.9, z_l1), (30.6, 26.85, z_l1)])
        c1 = L("C1")
        self.C1 = Chain("C1", [Part(c1, "roll")], side="R", zbot=z_ne, toe=L("T3"),
                        anchors=[(c1[0, 0], c1[0, 1], z_c1), (c1[-1, 0], c1[-1, 1], z_c1)],
                        d_minmax=(0.45, 2.0))
        # ---------------- lower zone: Q4 + N3 (down side right) and N4 wallride ----------------
        q4 = L("Q4")
        n3 = L("N3")
        self.Q4 = Chain("Q4", [Part(q4, "q4"), Part(n3, "linear")], side="R", zbot=0.0,
                        toe=L("T4"), anchors=[(16.4, 3.55, z_q4), (35.55, -8.3, z_q4)],
                        blend=P["transitions.N3_blend_len"] / 2, d_minmax=(1.0, 2.6))
        n4_top = lambda x, y: float(np.interp(x, [33.4, 35.55], [0.0, z_q4]))
        self.N4 = Chain("N4", [Part(np.array([[33.4, -8.3], [36.9, -8.3]]), "wallride",
                                    D=P["transitions.N4_length"])], side="R", zbot=0.0,
                        anchors=[(0, 0, 0)], ztop_fn=n4_top)
        # ---------------- polygons ----------------
        self.P0 = Polygon(L("P0"))
        self.court = Polygon(L("H1"))
        wo = P["walls.f1_west_wall_offset"]
        diag_c = 20.4 - P["walls.f1_diag_wall_offset"] * math.sqrt(2)     # x + y = diag_c
        self.diag_c = diag_c
        u_ring = [(7.6, 26.5), (-wo, 26.5), (-wo, diag_c + wo)]
        u_ring += [tuple(p) for p in q4] + [tuple(p) for p in n3[1:]]
        u_ring += [(37.2, -8.3)]
        # east and north border of U follows P0 from (37.2,-8.3) round to (7.6,26.5)
        p0 = L("P0")
        ring_u = self._p0_path(p0, (37.2, -8.3), (7.6, 26.5))
        self.U = Polygon(u_ring + ring_u).buffer(0)
        self.world = box(-26.0, -30.0, 54.0, 44.0)

    @staticmethod
    def _p0_path(p0, a, b):
        """Part of the P0 ring from point a to point b in drawing order (both inserted)."""
        ring = LineString(np.vstack([p0, p0[:1]]))
        sa = ring.project(Point(a))
        sb = ring.project(Point(b))
        Ltot = ring.length
        if sb < sa:
            sb += Ltot
        coords = [a]
        cs = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([p0, p0[:1]]), axis=0), axis=1))])
        for k in range(2):
            for c, p in zip(cs[:-1] + k * Ltot, p0):
                if sa < c < sb:
                    coords.append(tuple(p))
        coords.append(b)
        return coords


# ----------------------------------------------------------------------------------------------
def outside_level(Pm: Params):
    zn = Pm["levels.outside_north"]
    ze = Pm["levels.outside_east_top"]
    x0, x1 = Pm["levels.outside_north_x0"], Pm["levels.outside_north_x1"]
    yb, yt = Pm["levels.outside_east_y_bottom"], Pm["levels.outside_east_y_top"]

    def ss(t):
        t = np.clip(t, 0, 1)
        return t * t * (3 - 2 * t)

    def f(P):
        x, y = P[:, 0], P[:, 1]
        a = zn * ss((x - x0) / (x1 - x0)) * ss((y - 24.0) / 2.5)
        b = ze * ss((y - yb) / (yt - yb)) * ss((x - 34.5) / 2.7)
        return np.maximum(a, b)
    return f


# ----------------------------------------------------------------------------------------------
def _ext(pts, a=0.0, b=0.0):
    """Extend a polyline at its start by a and at its end by b metres (straight)."""
    pts = np.asarray(pts, float)
    out = pts.copy()
    if a:
        d = pts[0] - pts[1]
        out = np.vstack([pts[0] + d / np.linalg.norm(d) * a, out])
    if b:
        d = pts[-1] - pts[-2]
        out = np.vstack([out, pts[-1] + d / np.linalg.norm(d) * b])
    return out


SEEDS = {
    "U_floor": [(12, 20), (25, 8), (35, 5), (12, 25.5), (23.0, 24.0)],
    "W_deck": [(3, 24), (14.6, 12.4), (25, 1), (36.3, -4), (16.1, 18.0), (7, 14), (14.0, 6.0)],
    "L_deck": [(27, 23), (30.65, 12)],
    "NE_floor": [(34, 20), (32, 11.5), (35.8, 11.5)],
    "E_niche": [(33.9, 11.2)],
    "C1_plat": [(35.64, 25.28), (34.0, 26.5)],
    "P2_bank": [(37.08, 15.0), (25.0, 26.95)],
    "L_low": [(0, 0), (20, -6), (-5, 20), (36, -12), (-8, 5)],
}


def build_faces(m: Model):
    L = m.xy
    lines = []
    p0 = L("P0")
    lines.append(np.vstack([p0, p0[:1]]))
    wo = m.P["walls.f1_west_wall_offset"]
    q4 = L("Q4")
    n3 = L("N3")
    lines.append(np.vstack([[(7.6, 26.5), (-wo, 26.5), (-wo, m.diag_c + wo)], q4, n3[1:], [(37.2, -8.3)]]))
    lines.append(m.W.V)
    lines.append(np.array([[16.05, 19.45], [16.15, 19.45]]))
    lines.append(m.E.V)
    p2 = L("P2")
    lines.append(np.vstack([p2, [(37.2, 9.4)]]))
    lines.append(np.vstack([_ext(m.Lw.V, a=0.2), [(30.9, 9.1), (30.9, 11.25), (30.9, 14.9)]]))
    lines.append(np.array([(30.9, 11.25), (33.05, 11.25), (33.05, 10.7), (34.75, 10.7), (34.75, 11.25),
                           (37.0, 11.25)]))
    lines.append(np.array([(33.05, 11.25), (33.05, 11.7), (34.75, 11.7), (34.75, 11.25)]))
    lines.append(m.back.V)
    lines.append(_ext(m.C1.V, a=0.25, b=0.3))
    mls = unary_union([LineString(l) for l in lines])
    polys = list(polygonize(mls))
    faces = {k: [] for k in SEEDS}
    unl = []
    for pg in polys:
        lab = None
        for k, seeds in SEEDS.items():
            if any(pg.contains(Point(s)) for s in seeds):
                lab = k
                break
        if lab is None:
            unl.append(pg)
        else:
            faces[lab].append(pg)
    small = [u for u in unl if u.area < 0.02]
    big = [u for u in unl if u.area >= 0.02]
    if big:
        msg = "; ".join(f"{u.representative_point().coords[0]} a={u.area:.3f}" for u in big)
        raise RuntimeError("faces without seed: " + msg)
    # tiny slivers: attach to the neighbour with the longest shared border
    for u in small:
        best, bl = None, 0
        for k, pl in faces.items():
            for pg in pl:
                l = u.boundary.intersection(pg.boundary).length
                if l > bl:
                    best, bl = k, l
        if best:
            faces[best].append(u)
    out = {k: unary_union(v) for k, v in faces.items() if v}
    out["OUT"] = m.world.difference(m.P0)
    return out, lines


def make_face_rules(m: Model, polys):
    zb = m.levels["zb"]
    out_f = outside_level(m.P)
    rules = {}
    rules["U_floor"] = Face("U_floor", "floor", base=zb, ramps=[m.W, m.E, m.Lw, m.V, m.Ebank])
    ws = []
    ws.append(master_from_chain(m.W))
    ws.append(master_from_chain(m.E))
    ws.append(master_from_chain(m.Q4))
    ws.append(Master("N4", m.N4.V, m.N4.ztop))
    ws.append(master_const("crest", [(20.4, 0.0), (37.2, 0.0)], m.levels["crest"]))
    ws.append(master_const("D3", [(-0.3, 22.1), (7.42, 22.1)], m.levels["a"]))
    ws.append(master_const("D2", [(-0.3, 23.5), (7.6, 23.5)], m.levels["q1"]))
    ws.append(master_const("Nwall", [(-0.3, 26.5), (7.6, 26.5)], m.levels["q1"]))
    rules["W_deck"] = Face("W_deck", "shepard", masters=ws)
    l3 = densify(np.array([(30.9, 9.1), (30.9, 14.9)]), 0.1)
    ls = [master_from_chain(m.Lw), Master("L3", l3, m.l2_top(l3[:, 1])),
          Master("back", m.back.V, m.back.ztop)]
    rules["L_deck"] = Face("L_deck", "shepard", masters=ls)
    rules["NE_floor"] = Face("NE_floor", "floor", base=m.levels["ne"], ramps=[m.back, m.C1, m.kicker])
    zk = m.levels["ne"] + m.P["heights_rel_bowl.eurogap_kick"] - m.P["heights_rel_bowl.eurogap_lip_drop"]
    bank = lambda y: zb + (m.levels["ne"] - zb) * (y - 9.15) / 2.10

    def niche(P):
        y = P[:, 1]
        z_end = bank(10.7)
        return z_end + (zk - z_end) * np.clip((y - 10.7) / 1.0, 0, 1)
    rules["E_niche"] = Face("E_niche", "custom", fn=niche)
    rules["C1_plat"] = Face("C1_plat", "floor", base=m.levels["c1"])
    rules["L_low"] = Face("L_low", "floor", base=0.0, ramps=[m.Q4, m.N4])
    rules["OUT"] = Face("OUT", "custom", fn=out_f, material="grass")
    # outer bank P2: straight slope from the inner edge (P2 line) to the park border P0
    p2 = densify(np.vstack([m.xy("P2"), [(37.2, 9.4)]]), 0.1)
    inner = np.zeros(len(p2))
    t = np.vstack([p2[1:] - p2[:-1], p2[-1:] - p2[-2:-1]])
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    nin = np.column_stack([t[:, 1], -t[:, 0]])  # right of the drawing direction = inside the park
    for i, (q, n) in enumerate(zip(p2, nin)):
        probe = q + n * 0.03
        lab = None
        for k in ("U_floor", "L_deck", "NE_floor", "C1_plat", "W_deck"):
            if k in polys and polys[k].contains(Point(probe)):
                lab = k
                break
        inner[i] = rules[lab].eval(q[None, :])[0] if lab else zb
    ring = LineString(np.vstack([m.xy("P0"), m.xy("P0")[:1]]))
    p2m = Master("P2", p2, inner)

    def p2bank(P):
        d1, z1 = p2m.nearest_ztop(P)
        d2 = np.array([ring.distance(Point(p)) for p in P])
        q = np.array([ring.interpolate(ring.project(Point(p))).coords[0] for p in P])
        z2 = out_f(q)
        w = d1 / np.maximum(d1 + d2, 1e-9)
        return z1 + (z2 - z1) * w
    rules["P2_bank"] = Face("P2_bank", "custom", fn=p2bank)
    mats = {"U_floor": "concrete", "W_deck": "concrete", "L_deck": "concrete", "NE_floor": "concrete",
            "E_niche": "concrete_dark", "C1_plat": "concrete", "L_low": "concrete_street",
            "OUT": "grass", "P2_bank": "concrete"}
    for k, r in rules.items():
        r.material = mats[k]
    return rules


# ----------------------------------------------------------------------------------------------
def profile_u_levels(shapes, H, D, step):
    us = {0.0, 1.0}
    for name in shapes:
        x, y = _LUT[name]
        px = x * D
        py = y * H
        arc = np.concatenate([[0], np.cumsum(np.hypot(np.diff(px), np.diff(py)))])
        n = max(2, int(math.ceil(arc[-1] / step)))
        for a in np.linspace(0, arc[-1], n + 1):
            us.add(float(np.interp(a, arc, x)))
    u = np.array(sorted(us))
    keep = [u[0]]
    for v in u[1:]:
        if v - keep[-1] > 0.004:
            keep.append(v)
    if keep[-1] != 1.0:
        keep[-1] = 1.0
    return np.array(keep)


def chain_points(ch: Chain, step, along=0.15):
    """Mesh points on the loft rays (cross-sections) of a chain; extra rays where they spread."""
    used = [SHAPE_NAMES[k] for k in range(len(SHAPE_NAMES)) if ch.W[:, k].max() > 0]
    H = float(np.max(ch.ztop - ch.zbot))
    us = profile_u_levels(used, max(H, 0.05), float(np.median(ch.D)), step)
    w = 1 - us[:-1]                    # the top row is the constraint line itself
    A, B = ch.LA, ch.LB
    rays = [(A[0], B[0])]
    for i in range(len(A) - 1):
        gap = max(np.linalg.norm(B[i + 1] - B[i]), np.linalg.norm(A[i + 1] - A[i]))
        k = max(1, int(math.ceil(gap / along)))
        for j in range(1, k + 1):
            f = j / k
            rays.append((A[i] * (1 - f) + A[i + 1] * f, B[i] * (1 - f) + B[i + 1] * f))
    pts = np.array([a + (b - a) * wi for a, b in rays for wi in w])
    return thin_points(pts, 0.04)


def thin_points(pts, r):
    """Drop points closer than r to an earlier kept point (rays crowd together at fan apexes)."""
    from scipy.spatial import cKDTree
    if len(pts) < 2:
        return pts
    tree = cKDTree(pts)
    keep = np.ones(len(pts), bool)
    for i, j in sorted(tree.query_pairs(r)):
        if keep[i] and keep[j]:
            keep[j] = False
    return pts[keep]


def radial_points(r: Radial, step):
    us = profile_u_levels([r.shape], r.ztop - r.zbot, r.r1 - r.r0, step)
    pts = []
    for u in us:
        rad = r.r0 + (1 - u) * (r.r1 - r.r0)
        n = max(12, int(2 * math.pi * rad / 0.12))
        for j in range(n):
            a = 2 * math.pi * j / n
            pts.append((r.c[0] + rad * math.cos(a), r.c[1] + rad * math.sin(a)))
    pts.append(r.c)
    return np.array(pts)


def grid(poly, step, offset=(0.0, 0.0)):
    x0, y0, x1, y1 = poly.bounds
    xs = np.arange(math.floor(x0 / step) * step + offset[0], x1 + step, step)
    ys = np.arange(math.floor(y0 / step) * step + offset[1], y1 + step, step)
    X, Y = np.meshgrid(xs, ys)
    P = np.column_stack([X.ravel(), Y.ravel()])
    return P[shapely.contains_xy(poly, P[:, 0], P[:, 1])]


def build_mesh(m: Model | None = None, verbose=True):
    import triangle as tr
    from scipy.spatial import cKDTree

    m = m or Model()
    Pm = m.P
    polys, blines = build_faces(m)
    rules = make_face_rules(m, polys)
    # ---------- constraint segments ----------
    cuts = []
    for ch in (m.W, m.E, m.Lw, m.Ebank, m.kicker, m.back, m.C1, m.Q4, m.N4):
        cuts += [np.array(c) for c in ch.end_cuts()]
    extra = [np.array([(20.4, 0.0), (37.2, 0.0)])]                    # crest of the ridge (F1)
    extra.append(np.vstack([m.xy("H1"), m.xy("H1")[:1]]))              # court border (material)
    path = path_polygon(m)
    extra.append(np.array(path.exterior.coords))
    for intr in path.interiors:
        extra.append(np.array(intr.coords))
    wb = np.array(m.world.exterior.coords)
    all_lines = blines + cuts + extra + [wb]
    seg_step = Pm["mesh.segment"]
    dl = []
    for l in all_lines:
        dl.append(LineString(densify(l, 0.25)))
    noded = unary_union(dl)
    # clip to world
    noded = noded.intersection(m.world.buffer(1e-6))
    verts = {}
    V = []
    S = []

    def vid(c):
        key = (round(c[0], 6), round(c[1], 6))
        if key not in verts:
            verts[key] = len(V)
            V.append(key)
        return verts[key]
    geoms = getattr(noded, "geoms", [noded])
    for g in geoms:
        cs = list(g.coords)
        for a, b in zip(cs[:-1], cs[1:]):
            ia, ib = vid(a), vid(b)
            if ia != ib:
                S.append((ia, ib))
    Vc = np.array(V)
    seg_tree_pts = Vc
    # ---------- free points ----------
    step = Pm["mesh.ramp_dd"] * 0.8
    free = []
    for ch in (m.W, m.E, m.Lw, m.Ebank, m.kicker, m.back, m.C1, m.Q4, m.N4):
        free.append(chain_points(ch, 0.09))
    free.append(radial_points(m.V, 0.09))
    park = m.P0
    free.append(grid(park, Pm["mesh.flat"]))
    free.append(grid(m.world.difference(park.buffer(4.0)), Pm["mesh.outside"]))
    free.append(grid(park.buffer(4.0).difference(park), 0.9))
    nrow = sum(len(f) for f in free[:-3])
    is_row = np.zeros(sum(len(f) for f in free), bool)
    is_row[:nrow] = True
    F = np.vstack(free)
    inw = shapely.contains_xy(m.world.buffer(-0.01), F[:, 0], F[:, 1])
    F = F[inw]
    is_row = is_row[inw]
    # label free points and keep only meaningful ones
    lab = np.full(len(F), "", dtype=object)
    for k, pg in polys.items():
        inside = shapely.contains_xy(pg, F[:, 0], F[:, 1])
        lab[inside & (lab == "")] = k
    F = F[lab != ""]
    is_row = is_row[lab != ""]
    lab = lab[lab != ""]
    keep = np.ones(len(F), bool)
    # drop flat-grid points that fall into transitions (rows cover them) - floor faces only
    for k in ("U_floor", "NE_floor", "L_low"):
        sel = np.nonzero(lab == k)[0]
        if len(sel) == 0:
            continue
        z = rules[k].eval(F[sel])
        base = rules[k].base
        ongrid = np.zeros(len(sel), bool)
        fs = Pm["mesh.flat"]
        gx = np.abs(F[sel, 0] / fs - np.round(F[sel, 0] / fs)) < 1e-6
        gy = np.abs(F[sel, 1] / fs - np.round(F[sel, 1] / fs)) < 1e-6
        ongrid = gx & gy
        keep[sel[ongrid & (z > base + 1e-4)]] = False
        # transition rows that ended up below other transitions (not the visible surface)
    F = F[keep]
    is_row = is_row[keep]
    # remove points too close to the constraint vertices/segments
    segs = np.array(S)
    A = Vc[segs[:, 0]]
    B = Vc[segs[:, 1]]
    mid = (A + B) / 2
    half = np.linalg.norm(B - A, axis=1) / 2
    tree = cKDTree(mid)
    cand = tree.query_ball_point(F, r=float(half.max()) + 0.04)
    ok = np.ones(len(F), bool)
    for i, cl in enumerate(cand):
        if not cl:
            continue
        cl = np.array(cl)
        a = A[cl]
        ab = B[cl] - a
        t = np.clip(np.einsum("ij,ij->i", F[i] - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12), 0, 1)
        d = np.linalg.norm(a + ab * t[:, None] - F[i], axis=1)
        if d.min() < (0.004 if is_row[i] else 0.035):
            ok[i] = False
    F = F[ok]
    # dedupe free points
    tf = cKDTree(F)
    pairs = tf.query_pairs(0.006, output_type="ndarray")
    drop = np.zeros(len(F), bool)
    if len(pairs):
        drop[np.maximum(pairs[:, 0], pairs[:, 1])] = True
    F = F[~drop]
    allV = np.vstack([Vc, F])
    if verbose:
        print(f"constraint vertices {len(Vc)}, segments {len(S)}, free points {len(F)}")
    T = tr.triangulate({"vertices": allV, "segments": np.array(S)}, "pQ")
    XY = T["vertices"]
    TRI = T["triangles"]
    if verbose:
        print(f"triangulation: {len(XY)} vertices, {len(TRI)} triangles")
    # ---------- face of each triangle ----------
    C = XY[TRI].mean(axis=1)
    tlab = np.full(len(TRI), "", dtype=object)
    for k, pg in polys.items():
        inside = shapely.contains_xy(pg, C[:, 0], C[:, 1])
        tlab[inside & (tlab == "")] = k
    if np.any(tlab == ""):
        # centroid exactly on a border: use a tiny inward probe
        for i in np.nonzero(tlab == "")[0]:
            p = Point(C[i])
            best = min(polys, key=lambda k: polys[k].distance(p))
            tlab[i] = best
    # ---------- heights ----------
    # vertices lying on cut lines need a per-triangle evaluation (nudged towards the centroid)
    cut_lines = MultiLineString([LineString(c) for c in cuts])
    on_cut = shapely.distance(shapely.points(XY), cut_lines) < 1e-6
    nV = len(XY)
    corner_z = np.zeros(TRI.shape)
    for k, rule in rules.items():
        ts = np.nonzero(tlab == k)[0]
        if len(ts) == 0:
            continue
        vv = np.unique(TRI[ts].ravel())
        z_v = np.full(nV, np.nan)
        z_v[vv] = rule.eval(XY[vv])
        cz = z_v[TRI[ts]]
        # nudged evaluation on cut vertices
        mask = on_cut[TRI[ts]]
        if np.any(mask):
            ti, ci = np.nonzero(mask)
            vtx = TRI[ts][ti, ci]
            cen = C[ts][ti]
            d = cen - XY[vtx]
            d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
            cz[ti, ci] = rule.eval(XY[vtx] + d * 2e-5)
        corner_z[ts] = cz
    if not np.all(np.isfinite(corner_z)):
        bad = np.nonzero(~np.isfinite(corner_z))
        raise RuntimeError(f"non finite heights at {XY[TRI[bad[0][0]]]} face {tlab[bad[0][0]]}")
    # ---------- merge copies of each vertex with equal height ----------
    tol = 2e-4
    out_xyz = []
    copy_id = np.zeros(TRI.shape, int)
    per_v = [[] for _ in range(nV)]
    for t in range(len(TRI)):
        for c in range(3):
            per_v[TRI[t, c]].append((corner_z[t, c], t, c))
    copies = [[] for _ in range(nV)]
    for v in range(nV):
        items = sorted(per_v[v])
        groups = []
        for z, t, c in items:
            if groups and z - groups[-1][0][-1] <= tol:
                groups[-1][0].append(z)
                groups[-1][1].append((t, c))
            else:
                groups.append(([z], [(t, c)]))
        for zs, tcs in groups:
            idx = len(out_xyz)
            zm = float(np.mean(zs))
            out_xyz.append((XY[v, 0], XY[v, 1], zm))
            copies[v].append((zm, idx))
            for t, c in tcs:
                copy_id[t, c] = idx
    out_xyz = np.array(out_xyz)
    faces_out = copy_id.copy()
    # ---------- vertical walls along edges whose two sides disagree ----------
    # every copy of a corner vertex between the bottom and top of a wall is used on the wall side,
    # so walls meeting at a corner share their vertical edges (no cracks at the columns)
    edge_map = {}
    for t in range(len(TRI)):
        for c in range(3):
            a, b = TRI[t, c], TRI[t, (c + 1) % 3]
            key = (min(a, b), max(a, b))
            edge_map.setdefault(key, []).append((t, c))
    wall_tris = []
    wall_from = []

    def column(v, z1, z2):
        lo, hi = min(z1, z2) - 1e-9, max(z1, z2) + 1e-9
        return [i for z, i in sorted(copies[v], reverse=True) if lo <= z <= hi]
    for key, lst in edge_map.items():
        if len(lst) != 2:
            continue
        (t1, c1), (t2, c2) = lst
        a1, b1 = copy_id[t1, c1], copy_id[t1, (c1 + 1) % 3]     # a->b in t1
        b2, a2 = copy_id[t2, c2], copy_id[t2, (c2 + 1) % 3]     # same edge reversed in t2
        if a1 == a2 and b1 == b2:
            continue
        va, vb = TRI[t1, c1], TRI[t1, (c1 + 1) % 3]
        hi_t = t1 if (out_xyz[a1, 2] + out_xyz[b1, 2]) >= (out_xyz[a2, 2] + out_xyz[b2, 2]) else t2
        lo_c = C[t2] if hi_t == t1 else C[t1]
        A = column(va, out_xyz[a1, 2], out_xyz[a2, 2])
        B = column(vb, out_xyz[b1, 2], out_xyz[b2, 2])
        i = j = 0
        tris_ = []
        while i < len(A) - 1 or j < len(B) - 1:
            if j >= len(B) - 1 or (i < len(A) - 1 and out_xyz[A[i + 1], 2] - out_xyz[A[-1], 2] >=
                                   out_xyz[B[j + 1], 2] - out_xyz[B[-1], 2]):
                tris_.append((A[i], B[j], A[i + 1]))
                i += 1
            else:
                tris_.append((A[i], B[j], B[j + 1]))
                j += 1
        for tri_ in tris_:
            p = out_xyz[list(tri_)]
            nrm = np.cross(p[1] - p[0], p[2] - p[0])
            if np.linalg.norm(nrm) < 1e-12:
                continue
            mid = p.mean(axis=0)
            if np.dot(nrm[:2], lo_c - mid[:2]) < 0:
                tri_ = (tri_[0], tri_[2], tri_[1])
            wall_tris.append(tri_)
            wall_from.append(hi_t)
    wall_tris = np.array(wall_tris, int).reshape(-1, 3)
    # orientation of the ground triangles: counter-clockwise seen from above (+Z)
    p = out_xyz[faces_out]
    nz = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 1, 1] - p[:, 0, 1]) * (p[:, 2, 0] - p[:, 0, 0])
    flip = nz < 0
    faces_out[flip] = faces_out[flip][:, [0, 2, 1]]
    # ---------- materials ----------
    tmat = np.array([rules[k].material for k in tlab], dtype=object)
    in_court = shapely.contains_xy(m.court, C[:, 0], C[:, 1]) & (tlab == "L_low")
    tmat[in_court] = "court"
    in_path = shapely.contains_xy(path, C[:, 0], C[:, 1]) & (tlab == "OUT")
    tmat[in_path] = "path"
    wmat = np.array(["wall"] * len(wall_tris), dtype=object)
    wlab = np.array([tlab[t] for t in wall_from], dtype=object)
    res = dict(xyz=out_xyz, tris=np.vstack([faces_out, wall_tris]),
               label=np.concatenate([tlab, wlab]), material=np.concatenate([tmat, wmat]),
               is_wall=np.concatenate([np.zeros(len(faces_out), bool), np.ones(len(wall_tris), bool)]))
    if verbose:
        print(f"mesh: {len(out_xyz)} vertices, {len(faces_out)} ground + {len(wall_tris)} wall triangles")
    from bridge_fair import correct_deck
    correct_deck(res)
    res["model"] = m
    res["polys"] = polys
    res["rules"] = rules
    return res


def path_polygon(m: Model):
    """Paved path along the north and east side (between P0 and P1)."""
    p1 = m.xy("P1")
    band = m.P0.buffer(1.75, join_style=2).difference(m.P0)
    zone = Polygon([(-13.5, 24.0), (-13.5, 29.5), (40.0, 29.5), (40.0, -13.5), (36.5, -13.5),
                    (36.5, 24.0)])
    pg = band.intersection(zone)
    if pg.geom_type != "Polygon":
        pg = max(pg.geoms, key=lambda g: g.area)
    return pg


if __name__ == "__main__":
    import sys
    import time
    t0 = time.time()
    res = build_mesh()
    print(f"{time.time() - t0:.1f} s")
