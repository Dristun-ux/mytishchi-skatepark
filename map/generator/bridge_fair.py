def fair_bridge(v, f, locked=()):
    import numpy as np
    # World metres. Only alter interior Z. Keep every border and survey pin.
    edge = {}
    grad = {}
    neighbours = {}
    for i, t in enumerate(f):
        for a,b in zip(t, np.roll(t,1)):
            edge.setdefault(tuple(sorted((a,b))),[]).append(i)
            neighbours.setdefault(a,set()).add(i)
        x,y,z = v[t].mean(axis=0)
        if 21.5 < x+y < 30 and .9 < x-y < 4.4 and z > 1:
            A = np.column_stack((v[t,:2], np.ones(3)))
            if abs(np.linalg.det(A)) > 1e-6:
                grad[i] = np.linalg.inv(A)[:2]
    fixed = set(locked)
    for pair, fs in edge.items():
        if len(fs)!=2: fixed.update(pair)
    ids = [i for i,(x,y,z) in enumerate(v)
           if 22 < x+y < 29.4 and 1.55 < x-y < 3.6 and z>1
           and i not in fixed and neighbours.get(i) and neighbours[i] <= grad.keys()]
    if not ids: return
    col = {k:j for j,k in enumerate(ids)}
    M, r = [], []
    for (a,b),fs in edge.items():
        if len(fs)!=2 or not all(i in grad for i in fs): continue
        if not any(k in col for i in fs for k in f[i]): continue
        D = np.zeros((2,len(ids)))
        g = np.zeros(2)
        for i,sign in zip(fs,(1,-1)):
            G = sign*grad[i]
            g += G @ v[f[i],2]
            for j,k in enumerate(f[i]):
                if k in col: D[:,col[k]] += G[:,j]
        w = np.sqrt(np.linalg.norm(v[a,:2]-v[b,:2]))
        M.extend(w*D)
        r.extend(-w*g)
    if M:
        dz = np.linalg.lstsq(M,r,rcond=None)[0]
        if not np.all(np.isfinite(dz)) or np.max(np.abs(dz)) > .13:
            raise ValueError("Bridge geometry changed, review before applying correction")
        v[ids,2] += dz


def correct_deck(res):
    import numpy as np
    faces = res["tris"][res["label"] == "W_deck"]
    if not len(faces):
        return
    used, inv = np.unique(faces.ravel(), return_inverse=True)
    v = res["xyz"][used].copy()
    fair_bridge(v, inv.reshape(-1, 3))
    res["xyz"][used, 2] = v[:, 2]


def smooth_bridge(me):
    import math, bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.normal_update()
    def inside(f):
        x,y,z = f.calc_center_median()
        return 24 < x+y < 29 and 1.6 < x-y < 3.49 and z > 1 and f.normal.z > .80
    patch = {f for f in bm.faces if inside(f)}
    for f in patch:
        f.smooth = True
    for e in {e for f in patch for e in f.edges}:
        e.smooth = (e.is_contiguous and all(f in patch for f in e.link_faces)
                    and e.calc_face_angle() < math.radians(25))
    bm.to_mesh(me)
    bm.free()
    me.update()
