import bpy,numpy as np,sys,json
from mathutils.bvhtree import BVHTree
from pathlib import Path
src=Path(bpy.data.filepath)
dg=bpy.context.evaluated_depsgraph_get()
objects=bpy.data.objects
checks={};trees=[]
for o in objects:
 if o.type!='MESH': continue
 m=o.data
 v=np.empty(len(m.vertices)*3,np.float32);m.vertices.foreach_get('co',v)
 a=np.empty(len(m.polygons),np.float32);m.polygons.foreach_get('area',a)
 checks[o.name]=[len(v)//3,len(a),int(sum(a<1e-10)),bool(np.isfinite(v).all()),str(o.get("sk8_object",{}).get("collision_mode",""))]
 if o.name.endswith('Ground') and o.name!='Out_Ground':trees.append((o.name,BVHTree.FromObject(o,dg)))
print('Meshes',len(checks),'zero',[(k,v[2]) for k,v in checks.items() if v[2]][:15],'finite',all(t[3] for t in checks.values()))
def z(x,y):
 h=[p.z for k,t in trees if (p:=t.ray_cast((x,y,5),(0,0,-1))[0]) is not None]
 return max(h) if h else -10.
for name,x0,x1,y0,y1 in [('corner',31,36.89,20,26.75),('street',16,37,-8.25,4),('park',.1,37,-8,26.4)]:
 d=.05 if name!='park' else .2
 xx=np.arange(x0+.001,x1,d);yy=np.arange(y0+.001,y1,d)
 h=np.array([[z(x,y) for x in xx] for y in yy])
 print(name,h.size,'holes',sum((h==-10).flat),'max',h.max())
 if name=='corner':
  for axis in (0,1):
   a=np.abs(np.diff(h,axis=axis));i,j=np.unravel_index(a.argmax(),a.shape)
   print('peak',axis,round(xx[j],2),round(yy[i],2),round(a.max(),3))
for x in [21,25,29,31]:
 print(x,[round(z(x,y),2) for y in [-3,-2,-1.5,-1,-.55,-.4,-.17,.02,.5,1.9]])
print('images',len(bpy.data.images),'objects',len(objects))
(src.parent/(src.stem+'.json')).write_text(json.dumps(checks,indent=1))