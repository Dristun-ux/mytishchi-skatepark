"""Continuous metric UVs for the riding surfaces (QA-02: no box projection jumps).

The ground is split into islands only at real creases (dihedral angle above `crease_deg`: coping tops,
drops, wall tops) and at material borders. Each island gets one continuous map, close to isometric:

1. Frame per triangle. Islands that face up use the tangent lying over world X, t1 = (1, 0, dz/dx),
   so a flat gets UV = (x, y) and a slope or a transition is unrolled along its fall line.
   Wall islands use t1 = horizontal along the wall and t2 = up, so UV = (length along the wall, height).
2. One Poisson solve with these frames as target gradients, then as-rigid-as-possible iterations
   (local rotation per triangle, global sparse solve) to remove the stretch of the frame field.

UVs are in metres; the caller divides by the material tile size. Seams lie only on crease and material
edges, so neighbouring triangles across a smooth edge share UVs exactly.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu


def face_normals(V, F):
    P = V[F]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    a = np.linalg.norm(n, axis=1)
    return n / np.maximum(a, 1e-15)[:, None], 0.5 * a


def islands(V, F, fmat, crease_deg=30.0):
    """Label faces: connected through edges with a dihedral angle below crease_deg and the same material."""
    T, nV = len(F), len(V)
    n, _ = face_normals(V, F)
    e = np.sort(np.stack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]], 1).reshape(-1, 2), axis=1)
    fid = np.repeat(np.arange(T), 3)
    key = e[:, 0].astype(np.int64) * nV + e[:, 1]
    o = np.argsort(key, kind="stable")
    ks = key[o]
    same = ks[1:] == ks[:-1]
    a, b = fid[o][:-1][same], fid[o][1:][same]
    ok = ((n[a] * n[b]).sum(1) > np.cos(np.radians(crease_deg))) & (fmat[a] == fmat[b])
    A = sp.coo_matrix((np.ones(int(ok.sum())), (a[ok], b[ok])), shape=(T, T))
    return connected_components(A, directed=False)[1]


def _frames(n, wall):
    if wall:
        t1 = np.cross(np.array([0.0, 0.0, 1.0]), n)
        bad = np.linalg.norm(t1, axis=1) < 1e-6
        t1[bad] = (1.0, 0.0, 0.0)
    else:
        nz = np.clip(n[:, 2], 0.05, None)
        t1 = np.column_stack([np.ones(len(n)), np.zeros(len(n)), -n[:, 0] / nz])
    t1 /= np.linalg.norm(t1, axis=1)[:, None]
    t1 -= (t1 * n).sum(1)[:, None] * n
    t1 /= np.maximum(np.linalg.norm(t1, axis=1), 1e-12)[:, None]
    t2 = np.cross(n, t1)
    return t1, t2


def island_uv(V, F, iters=10):
    """V (n,3), F (T,3) local indices of one island -> per-vertex UV (n,2) in metres, distortion stats."""
    nV, T = len(V), len(F)
    n, area = face_normals(V, F)
    wall = float(np.average(n[:, 2], weights=area + 1e-12)) < 0.35
    t1, t2 = _frames(n, wall)
    P = V[F]
    e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    D = np.stack([np.column_stack([(e1 * t1).sum(1), (e1 * t2).sum(1)]),
                  np.column_stack([(e2 * t1).sum(1), (e2 * t2).sum(1)])], axis=2)      # (T,2,2): columns e1, e2
    det = D[:, 0, 0] * D[:, 1, 1] - D[:, 0, 1] * D[:, 1, 0]
    good = np.abs(det) > 1e-12
    Dinv = np.zeros_like(D)
    Dinv[good] = np.linalg.inv(D[good])
    # gradient of a linear function in the local frame: g = D^-T [f1-f0, f2-f0]
    M = np.transpose(Dinv, (0, 2, 1)) @ np.array([[-1.0, 1.0, 0.0], [-1.0, 0.0, 1.0]])   # (T,2,3)
    rows = (np.arange(T)[:, None, None] * 2 + np.arange(2)[None, :, None]).repeat(3, axis=2)
    cols = np.broadcast_to(F[:, None, :], (T, 2, 3))
    G = sp.csr_matrix((M.ravel(), (rows.ravel(), cols.ravel())), shape=(2 * T, nV))
    w = np.where(good, area, 0.0).repeat(2)
    Wm = sp.diags(w)
    L = (G.T @ Wm @ G).tocsc()
    # translation gauge: weak pull towards a projection, so flats end up at UV = (x, y)
    if wall:
        prior = np.column_stack([V @ np.mean(t1, 0), V[:, 2]])
    else:
        prior = V[:, :2].copy()
    eps = 1e-7 * float(L.diagonal().mean() + 1e-12)
    lu = splu((L + eps * sp.identity(nV, format="csc")).tocsc())
    R = np.broadcast_to(np.eye(2), (T, 2, 2)).copy()

    def solve(R):
        u = lu.solve(G.T @ (w * R[:, 0, :].ravel()) + eps * prior[:, 0])
        v = lu.solve(G.T @ (w * R[:, 1, :].ravel()) + eps * prior[:, 1])
        return np.column_stack([u, v])

    uv = solve(R)
    for _ in range(iters):
        J = np.stack([(G @ uv[:, 0]).reshape(T, 2), (G @ uv[:, 1]).reshape(T, 2)], axis=1)   # rows: grad u, grad v
        U, S, Vt = np.linalg.svd(J)
        R = U @ Vt
        neg = np.linalg.det(R) < 0
        U[neg, :, 1] *= -1
        R[neg] = U[neg] @ Vt[neg]
        uv = solve(R)
    uv += np.average(prior - uv, axis=0, weights=np.bincount(F.ravel(), minlength=nV) + 1e-12)
    J = np.stack([(G @ uv[:, 0]).reshape(T, 2), (G @ uv[:, 1]).reshape(T, 2)], axis=1)
    S = np.linalg.svd(J, compute_uv=False)
    flips = int(np.sum((np.linalg.det(J) <= 0) & good))
    return uv, S[good], flips


def continuous_uv(V, F, fmat, crease_deg=30.0, iters=10, skip=(), family=None):
    """Per-corner UVs (T,3,2) in metres for a whole mesh, islands as above. Faces whose material id is in
    `skip` get NaN (the caller maps them otherwise). `family` (per face) replaces the material ids when
    splitting islands, so a decal material can share one continuous map with the concrete around it.
    Returns uv, report dict."""
    V = np.asarray(V, float)
    F = np.asarray(F, np.int64)
    fmat = np.asarray(fmat)
    lab = islands(V, F, fmat if family is None else np.asarray(family), crease_deg)
    out = np.full((len(F), 3, 2), np.nan)
    sig, flips, n_isl = [], 0, 0
    for k in np.unique(lab):
        sel = np.nonzero(lab == k)[0]
        if fmat[sel[0]] in skip:
            continue
        used, inv = np.unique(F[sel].ravel(), return_inverse=True)
        Fi = inv.reshape(-1, 3)
        uv, S, fl = island_uv(V[used], Fi, iters)
        out[sel] = uv[Fi]
        sig.append(S)
        flips += fl
        n_isl += 1
    S = np.vstack(sig) if sig else np.ones((1, 2))
    stretch = np.maximum(S[:, 0], 1 / np.maximum(S[:, 1], 1e-9))
    rep = {"islands": n_isl, "flipped": flips, "stretch_p50": float(np.percentile(stretch, 50)),
           "stretch_p95": float(np.percentile(stretch, 95)), "stretch_max": float(stretch.max())}
    return out, rep
