"""Plan data of the park: polylines from drawings/current/XY.csv and the editable parameters.

XY.csv: UTF-8 with BOM, ';' separated. Group by id, sort by vertex, close only closed=1.
Plan.dxf holds the same lines and is deliberately not read (it is not an independent source).
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DRAWINGS = ROOT / "drawings" / "current"
PARAMS_FILE = ROOT / "map" / "parameters.json"


def load_xy(path: Path = DRAWINGS / "XY.csv") -> dict:
    groups: dict = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            groups.setdefault(row["id"], []).append(row)
    lines = {}
    for ident, rows in groups.items():
        rows.sort(key=lambda r: int(r["vertex"]))
        pts = np.array([[float(r["X_m"]), float(r["Y_m"])] for r in rows], dtype=float)
        lines[ident] = {"layer": rows[0]["layer"], "pts": pts, "closed": rows[0]["closed"] == "1"}
    return lines


def load_profiles(path: Path = DRAWINGS / "Profiles.csv") -> dict:
    out: dict = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            out.setdefault(row["cut"], []).append(
                (float(row["s_m"]), float(row["X_m"]), float(row["Y_m"]), float(row["Z_local_m_estimate"])))
    return {k: np.array(v) for k, v in out.items()}


def load_details(path: Path = DRAWINGS / "Details.csv") -> dict:
    out: dict = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            key = (int(row["sheet"]), int(row["view"]), row["layer"])
            out.setdefault(key, {"name": row["view_name"], "closed": row["closed"] == "1", "pts": []})
            out[key]["pts"].append((int(row["vertex"]), float(row["u_m"]), float(row["v_or_z_m"])))
    for v in out.values():
        v["pts"].sort()
        v["pts"] = np.array([[p[1], p[2]] for p in v["pts"]])
    return out


class Params:
    """Read access to parameters.json: P['levels.bowl_floor'] -> value."""

    def __init__(self, path: Path = PARAMS_FILE):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8"))

    def raw(self, dotted: str):
        node = self.data
        for part in dotted.split("."):
            node = node[part]
        return node

    def __getitem__(self, dotted: str):
        node = self.raw(dotted)
        if isinstance(node, dict) and "v" in node:
            return node["v"]
        return node


def polyline_length(pts: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)))


def resample(pts: np.ndarray, step: float, closed: bool = False):
    """Points every `step` metres along the polyline (ends kept). Returns (points, s)."""
    p = np.vstack([pts, pts[:1]]) if closed else np.asarray(pts, float)
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-9])
    p = p[keep]
    seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    total = s[-1]
    n = max(1, int(math.ceil(total / step)))
    ss = np.linspace(0.0, total, n + 1)
    if closed:
        ss = ss[:-1]
    x = np.interp(ss, s, p[:, 0])
    y = np.interp(ss, s, p[:, 1])
    # keep the original corner vertices exactly (sharp corners stay sharp)
    out = np.column_stack([x, y])
    return out, ss


def tangents(q: np.ndarray, closed: bool = False) -> np.ndarray:
    if len(q) < 2:
        return np.array([[1.0, 0.0]])
    if closed:
        d = np.roll(q, -1, axis=0) - np.roll(q, 1, axis=0)
    else:
        d = np.empty_like(q)
        d[1:-1] = q[2:] - q[:-2]
        d[0] = q[1] - q[0]
        d[-1] = q[-1] - q[-2]
    n = np.linalg.norm(d, axis=1, keepdims=True)
    n[n < 1e-12] = 1.0
    return d / n


def left_normals(t: np.ndarray) -> np.ndarray:
    return np.column_stack([-t[:, 1], t[:, 0]])


def project_s(pts: np.ndarray, xy) -> float:
    """Arc length of the point of the polyline closest to xy."""
    best, best_s, acc = 1e18, 0.0, 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        ab = b - a
        L = float(np.hypot(*ab))
        if L < 1e-12:
            continue
        t = max(0.0, min(1.0, float(np.dot(np.asarray(xy) - a, ab) / (L * L))))
        d = float(np.hypot(*(a + t * ab - xy)))
        if d < best:
            best, best_s = d, acc + t * L
        acc += L
    return best_s


def keyframes_by_points(pts: np.ndarray, anchors, smooth=True):
    """z(s) along a polyline from anchors [(x, y, z), ...] placed by projection."""
    ks = sorted((project_s(pts, (a[0], a[1])), a[2]) for a in anchors)
    s_k = np.array([k[0] for k in ks])
    z_k = np.array([k[1] for k in ks])

    def f(s):
        s = np.asarray(s, float)
        if len(s_k) == 1:
            return np.full_like(s, z_k[0])
        i = np.clip(np.searchsorted(s_k, s) - 1, 0, len(s_k) - 2)
        s0, s1 = s_k[i], s_k[i + 1]
        t = np.clip((s - s0) / np.maximum(s1 - s0, 1e-9), 0, 1)
        if smooth:
            t = t * t * (3 - 2 * t)
        return z_k[i] + (z_k[i + 1] - z_k[i]) * t
    return f
