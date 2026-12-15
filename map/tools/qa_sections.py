"""Compare sections of the generated ground with drawings/current/Profiles.csv.

Profiles.csv stores a local Z; the datum of each cut is given in DATUM (zero of the section).
Writes map/qa/sections.csv and map/qa/sections.png and prints max/median deviations.
"""
import csv
import sys
from pathlib import Path

import numpy as np
import shapely

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "map" / "generator"))
from plan import Params, load_profiles  # noqa: E402

DATUM = {"A": "bowl", "B": "bowl", "C": "bowl", "D": 0.0, "E": "bowl", "V": "bowl"}


def ground_sampler(xyz, tris):
    polys = shapely.polygons(xyz[tris][:, :, :2])
    tree = shapely.STRtree(polys)

    def z_at(P):
        out = np.full(len(P), np.nan)
        pts = shapely.points(P)
        for i, p in enumerate(pts):
            cand = tree.query(p, predicate="intersects")
            zs = []
            for c in cand:
                a, b, cc = xyz[tris[c]]
                M = np.array([[b[0] - a[0], cc[0] - a[0]], [b[1] - a[1], cc[1] - a[1]]])
                try:
                    l1, l2 = np.linalg.solve(M, P[i] - a[:2])
                except np.linalg.LinAlgError:
                    continue
                zs.append(a[2] + l1 * (b[2] - a[2]) + l2 * (cc[2] - a[2]))
            if zs:
                out[i] = max(zs)
        return out
    return z_at


def main(res=None, outdir=ROOT / "map" / "qa"):
    from terrain import build_mesh
    r = res or build_mesh(verbose=False)
    g = ~r["is_wall"]
    z_at = ground_sampler(r["xyz"], r["tris"][g])
    zb = Params()["levels.bowl_floor"]
    prof = load_profiles()
    rows = []
    summary = {}
    for cut, a in prof.items():
        datum = zb if DATUM[cut] == "bowl" else DATUM[cut]
        s, x, y, zl = a.T
        # dense resample of the drawing profile (keep vertical steps: equal s)
        zm = z_at(np.column_stack([x, y]))
        dz = zm - (zl + datum)
        # vertical steps: compare only away from equal-s pairs
        step = np.zeros(len(s), bool)
        step[1:] |= np.abs(np.diff(s)) < 1e-6
        step[:-1] |= np.abs(np.diff(s)) < 1e-6
        good = ~step & np.isfinite(dz)
        summary[cut] = (float(np.nanmax(np.abs(dz[good]))), float(np.nanmedian(np.abs(dz[good]))))
        for i in range(len(s)):
            rows.append((cut, f"{s[i]:.3f}", f"{x[i]:.3f}", f"{y[i]:.3f}", f"{zl[i] + datum:.4f}",
                         f"{zm[i]:.4f}", f"{dz[i]:.4f}", "step" if step[i] else ""))
    outdir.mkdir(parents=True, exist_ok=True)
    with (outdir / "sections.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["cut", "s_m", "X_m", "Y_m", "Z_drawing_abs", "Z_model", "dZ", "note"])
        w.writerows(rows)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axs = plt.subplots(3, 2, figsize=(14, 12))
        for ax, (cut, a) in zip(axs.ravel(), prof.items()):
            datum = zb if DATUM[cut] == "bowl" else DATUM[cut]
            s, x, y, zl = a.T
            ss = np.linspace(s.min(), s.max(), 600)
            xx = np.interp(ss, s, x)
            yy = np.interp(ss, s, y)
            ax.plot(s, zl + datum, "k-", lw=2, label="Profiles.csv")
            ax.plot(ss, z_at(np.column_stack([xx, yy])), "r-", lw=1, label="модель")
            mx, md = summary[cut]
            ax.set_title(f"{cut}: max |dZ| {mx * 100:.1f} см, медиана {md * 100:.1f} см")
            ax.set_aspect("equal")
            ax.grid(True, lw=0.3)
            ax.legend()
        fig.tight_layout()
        fig.savefig(outdir / "sections.png", dpi=70)
    except ImportError:
        pass
    for cut, (mx, md) in summary.items():
        print(f"section {cut}: max |dZ| = {mx * 100:.1f} cm, median = {md * 100:.1f} cm")
    return summary


if __name__ == "__main__":
    main()
