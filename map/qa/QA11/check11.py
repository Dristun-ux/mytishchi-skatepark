import bpy,numpy as np
from mathutils.bvhtree import BVHTree
dg=bpy.context.evaluated_depsgraph_get()
ts=[BVHTree.FromObject(o,dg) for o in bpy.data.objects if o.name.endswith('_Ground')]
def z(x,y):
 return max(p.z for t in ts if (p:=t.ray_cast((x,y,4),(0,0,-1))[0]))



def height(t,u):
 return z(11.9+(t+u)*.70710678,15.6+(u-t)*.70710678)
def stats(n,a):
 print(n, len(a),round(min(a),5),round(max(a),5))
stats('deck',[height(t,u) for t in np.linspace(3.79,4.78,51) for u in np.linspace(-1.3,1.15,101)])
stats('run',[height(-7.45,u) for u in np.linspace(-1.6,1.05,101)])
q=np.array([p.co[:] for p in bpy.data.objects['Q2_Coping_Grind'].data.vertices])[:-2].reshape(-1,16,3).mean(1)
stats('pipe',[v for x,y,v in q if x-y>0 and abs(x+y-27.5)<3.3])
for d in (-.6,0,.6):
 stats('roller '+str(d),[z(x,12.35+.32*(23.55-x)+d)-.45 for x in np.linspace(19.2,21,91)])
stats('crest over flat',[max(z(x,y) for y in np.linspace(12,14.7,100))-.45 for x in np.linspace(18.5,22.4,100)])
