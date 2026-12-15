"""Top view of the generated ground: height colours with hill shading, walls in red."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "generator"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection

from terrain import build_mesh


def main(out, xlim=(-14, 40), ylim=(-19, 30), dpi=60):
    r = build_mesh(verbose=False)
    xyz, tris = r["xyz"], r["tris"]
    g = ~r["is_wall"]
    p = xyz[tris[g]]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    light = np.array([-0.5, 0.6, 0.75])
    light /= np.linalg.norm(light)
    shade = np.clip(n @ light, 0, 1)
    z = p[:, :, 2].mean(axis=1)
    cmap = plt.get_cmap("terrain")
    col = cmap(np.clip(z / 2.2, 0, 1))[:, :3] * (0.35 + 0.65 * shade[:, None])
    fig, ax = plt.subplots(figsize=((xlim[1] - xlim[0]) / 2.2, (ylim[1] - ylim[0]) / 2.2))
    ax.add_collection(PolyCollection(p[:, :, :2], facecolors=col, edgecolors="none"))
    w = xyz[tris[r["is_wall"]]]
    for t in w:
        ax.plot(t[:, 0], t[:, 1], "r-", lw=0.6)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.grid(True, lw=0.2)
    ax.set_xticks(np.arange(xlim[0], xlim[1] + 1, 2))
    ax.set_yticks(np.arange(ylim[0], ylim[1] + 1, 2))
    fig.savefig(out, dpi=dpi, bbox_inches="tight")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) > 1:
        main(a[0], (float(a[1]), float(a[2])), (float(a[3]), float(a[4])), int(a[5]))
    else:
        main(a[0])
