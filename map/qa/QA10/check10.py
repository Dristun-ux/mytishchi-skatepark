import bpy,numpy as np
from mathutils.bvhtree import BVHTree
dg=bpy.context.evaluated_depsgraph_get()
ts=[BVHTree.FromObject(o,dg) for o in bpy.data.objects if o.name.endswith('_Ground')]
def z(x,y):
 return max(p.z for t in ts if (p:=t.ray_cast((x,y,4),(0,0,-1))[0]))



for d in (-1.6,-1,-.5,0,.5,1,1.6):
 t=np.arange(-8,8,.01)
 h=np.array([z(11.9+(s+d)*.70710678,15.6+(d-s)*.70710678)-.45 for s in t])
 a=np.degrees(np.arctan(np.diff(h)/.01))
 print(d, 'launch', round(float(a.max()),2),'angle steps A/B/exit',*[round(float(abs(np.diff(a[(t[:-1]>l)&(t[:-1]<r)])).max()),2) for l,r in [(-7.3,-3.9),(1,3.72),(4.9,7.6)]])
print('shoulder',[round(z(x,12.35+.24*(23.55-x))-.45,3) for x in np.arange(18.5,23.6,.2)])
