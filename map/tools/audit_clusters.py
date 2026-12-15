"""Group rows of a surface audit CSV (tools/audit_surface.py) into places: python audit_clusters.py file.csv [kind]"""
import csv
import sys

import numpy as np

rows = [r for r in csv.DictReader(open(sys.argv[1], encoding="utf-8-sig"), delimiter=";")
        if r["kind"] == (sys.argv[2] if len(sys.argv) > 2 else "fold")]
if not rows:
    print("no rows")
    sys.exit(0)
P = np.array([[float(r["x"]), float(r["y"]), float(r["z"]), float(r["degrees"]), float(r["length_m"])] for r in rows])
lab = -np.ones(len(P), int)
k = 0
for i in range(len(P)):
    if lab[i] >= 0:
        continue
    st = [i]
    lab[i] = k
    while st:
        j = st.pop()
        d = np.hypot(*(P[:, :2] - P[j, :2]).T)
        for q in np.nonzero((d < 0.8) & (lab < 0))[0]:
            lab[q] = k
            st.append(q)
    k += 1
for c in range(k):
    m = lab == c
    Q = P[m]
    names = sorted({rows[i]["mesh"] for i in np.nonzero(m)[0]})
    print(f"{c:3d} n={m.sum():4d} {','.join(names):18s} xy=({Q[:, 0].mean():.2f}, {Q[:, 1].mean():.2f}) "
          f"z={Q[:, 2].min():.2f}..{Q[:, 2].max():.2f} deg_max={Q[:, 3].max():.1f} len_sum={Q[:, 4].sum():.2f}")
