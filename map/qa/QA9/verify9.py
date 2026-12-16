import bpy,numpy as np
from mathutils.bvhtree import BVHTree
dg=bpy.context.evaluated_depsgraph_get()
ts=[BVHTree.FromObject(o,dg) for o in bpy.data.objects if o.name.endswith('_Ground')]
def z(x,y):
 return max(p.z for t in ts if (p:=t.ray_cast((x,y,4),(0,0,-1))[0]))


print('files',[(im.name,im.filepath) for im in bpy.data.images if im.source=='FILE' and not im.packed_file])
print('all paths',[im.filepath for im in bpy.data.images if im.source=='FILE'])
for x,y in [(23.55,12.35),(7.5,24),(4,19.7),(30.4,15),(35,25.9),(16.4,3.55)]:print(x,y,round(z(x,y),4))
for t in [-8,-7.2,-6.5,-5.5,-4,1.75,3,3.8,4,4.5,4.9,5.6,6.6,7.6]:
 print(t,[round(z(11.9+(t+d)*.70710678,15.6+(d-t)*.70710678)-.45,3) for d in (-1,-.5,0,.5,1)])

