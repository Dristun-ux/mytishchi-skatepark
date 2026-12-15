"""Small test scene for the export chain: a real fragment of the map (lower street with Q4 and N3),
one rail (R4), its posts and the spawn. Output: map/MytishchiMini.blend

    python map/generator/build_mini.py      (bpy module)  or  blender -b -P map/generator/build_mini.py
"""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bpy  # noqa: E402

import build_scene as bs  # noqa: E402
from plan import Params  # noqa: E402
from terrain import build_mesh  # noqa: E402

BOX = (14.0, -12.5, 38.0, 1.0)


def main(out=bs.ROOT / "map" / "MytishchiMini.blend"):
    P = Params()
    bs.reset_scene()
    res = build_mesh(verbose=False)
    m = res["model"]
    ground = bs.Ground(res)
    court = m.court                        # same hoop position as build_scene.py
    A = np.array(court.exterior.coords[0])
    D = np.array(court.exterior.coords[3])
    B = np.array(court.exterior.coords[1])
    hoop = m.xy("H4").mean(axis=0)
    bs.textures.build_all(bs.TEX_DIR, (float((hoop - A) @ (D - A) / np.linalg.norm(D - A)),
                                       float((hoop - A) @ (B - A) / np.linalg.norm(B - A))))
    xyz, tris = res["xyz"], res["tris"]
    C = xyz[tris].mean(axis=1)
    x0, y0, x1, y1 = BOX
    sel = np.nonzero((C[:, 0] > x0) & (C[:, 0] < x1) & (C[:, 1] > y0) & (C[:, 1] < y1))[0]
    T = tris[sel]
    used, inv = np.unique(T.ravel(), return_inverse=True)
    mats = sorted(set(res["material"][sel]))
    fm = [mats.index(x) for x in res["material"][sel]]
    c = bs.coll("Mini")
    bs.make_mesh("MINI_Street_Ground", xyz[used], inv.reshape(-1, 3), mats, fm, c)
    bs.rail("R4", m.xy("R4"), ground, P, P.raw("rails")["R4"], c, brace=True)
    bs.build_copings(m, P, c)
    for ob in list(c.objects):
        if ob.name.endswith("_Grind") and not ob.name.startswith(("Q4", "R4")):
            bpy.data.objects.remove(ob)
    x, y = 23.45, -9.0
    z = float(ground.z(np.array([[x, y]]))[0])
    bs.empty("spawn", (x, y, z + 0.02), math.radians(90 - 90), c, 1.0)
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True, relative_remap=True)
    print("saved", out)


if __name__ == "__main__":
    main()
