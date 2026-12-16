"""Run in Blender 5.3 on QA9. Heights in metres, reconstructed from FK18/19."""
import bpy,bmesh,numpy as np,math
from pathlib import Path
src=Path(bpy.data.filepath)
out=src.parent/('QA10_external.blend' if 'external' in src.name else 'Mytishchi_QA10.blend')
assert bpy.context.scene.get('QA9') and not bpy.context.scene.get('QA10')
O=bpy.data.objects
def smooth(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def axis(x,y):
 return (x-y+3.7)*.7071067812,abs(x+y-27.5)*.7071067812
def local(p):
 x,y,z=p
 t,u=axis(x,y)
 return (u<1.9 and (-7.6<t<-3.7 or 1<t<7.8)) or (18.6<x<22.95 and 10.9<y<15)
L,H,lip=2.45,1.08,3.74766594
R=(L*L+H*H)/(2*H)
def profile(x,y,z):
 t,u=axis(x,y)
 w=smooth((1.94-u)/.89)
 if w and -7.65<t<-3.5:
  target=.45+1.28*smooth((-3.99-t)/3.29)
  return z*smooth((u-1.0)/.32)+(1-smooth((u-1.0)/.32))*(z+(target-z)*smooth((t+7.65)/.4))
 if w and 1<t<7.8:
  d=min(L,max(0,t-lip+L))
  target=.45+R-math.sqrt(R*R-d*d) if t<=lip else .45+H*smooth((7.54-t)/2.555)
  old=.45+1.08*(1-math.sqrt(1-(.964*max(0,(t-1.75)/2.0))**2))/(1-math.sqrt(1-.964**2)) if t<3.75 else target
  return target+(z-old)*smooth((u-1.0)/.35)+(old-target)*(1-w)
 if 18.75<x<23:
  cross=(y-12.35-.24*(23.55-x))/1.36
  h=.38*smooth((x-18.75)/1.60)*max(0,1-cross**2)**2
  if h>0:
   base=max(0,z-.45)
   return z+((base**4+h**4)**.25-base)*smooth((23-x)/.45)
 return z
for name in ['U_Bowl_Ground','W_Deck_Ground']:
 ob=O[name];bm=bmesh.new();bm.from_mesh(ob.data)
 edges=[e for e in bm.edges if e.is_manifold and e.calc_length()>.10 and local((e.verts[0].co+e.verts[1].co)*.5)]
 bmesh.ops.subdivide_edges(bm,edges=edges,cuts=2,use_grid_fill=True)
 bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
 for p in bm.verts:p.co.z=profile(*p.co)
 bm.normal_update();bm.to_mesh(ob.data);bm.free();ob.data.update()
from mathutils.bvhtree import BVHTree
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
trees=[BVHTree.FromObject(O[n],dg) for n in ('U_Bowl_Ground','W_Deck_Ground')]
m=O['Q2_Coping_Grind'].data
rings=np.array([p.co[:] for p in m.vertices])[:-2].reshape(-1,16,3).mean(1)
for p in m.vertices:
 idx=p.index//16 if p.index<len(rings)*16 else (0 if p.index==len(rings)*16 else -1)
 x,y,z=rings[idx]
 if axis(x,y)[0]>3.5 and axis(x,y)[1]<2:
  p.co.z+=max(hit.z for tree in trees if (hit:=tree.ray_cast((x,y,4),(0,0,-1))[0]))+.009-z
m.update()
bpy.context.scene['QA10']='Fanbox arc, run-in, volcano shoulder. Estimated dimensions.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
