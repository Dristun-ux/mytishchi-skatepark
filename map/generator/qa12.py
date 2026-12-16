"""Blender 5.3. Apply once to QA11. Dimensions are visual estimates."""
import bpy,bmesh,math
from pathlib import Path
src=Path(bpy.data.filepath)
assert bpy.context.scene.get('QA11') and not bpy.context.scene.get('QA12')
out=src.parent/('QA12_external.blend' if 'external' in src.name else 'Mytishchi_QA12.blend')
O=bpy.data.objects
def s(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def patch(x,y,z):
 t=(x-y+3.7)*.7071067812;u=(x+y-27.5)*.7071067812
 if 14<x<18.4 and 18<y<22.5:
  # Raised return at the closed end of the spine, feather into both transitions.
  r=((x-16.11)/1.81)**2+((y-19.91)/1.83)**2
  h=.51*max(0,1-r)**2
  if h>0:
   a=max(0,z-.45)
   z+=((a**3+h**3)**(1/3)-a)*s((1.55-a)/.76)
 if -7.65<t<-2.4 and -4.31<u<-.48:
  # Round inside corner with tangent returns on the two straight runs.
  w=s((t+7.65)/.49)*s((-2.4-t)/1.35)*s((u+4.31)/.62)*s((-.48-u)/.86)
  k=max(0,(-u-.60)/3.71)**2
  a=s((-3.99+2.35*k-t)/(3.29-1.10*k))
  z+=w*(.45+1.28*a-z)
 if 15.5<x<18.45 and 12<y<15.25:
  # Fill the small trough inside the landing and retain the outside edge.
  w=s((x-15.5)/.62)*s((18.45-x)/1.09)*s((y-12)/1.12)*s((15.25-y)/1.44)
  h=.45+1.48*s((7.54-t-.55*s((u-1.1)/1.85))/2.555)
  z+=w*max(0,h-z)
  # Maintain the common plane right up to the coping return.
  z+=s((y-12.65)/.94)*s((14.98-y)/.54)*s((17.21-x)/.45)*s((x-15.5)/.5)*max(0,1.93-z)
 return z
for n in ('U_Bowl_Ground','W_Deck_Ground'):
 m=O[n].data
 bm=bmesh.new();bm.from_mesh(m)
 if n=='U_Bowl_Ground':
  edges=[]
  for e in bm.edges:
   if not e.is_manifold or e.calc_length()<.14:continue
   x,y,z=(e.verts[0].co+e.verts[1].co)*.5
   if 14<x<18.3 and 18.2<y<22.1 and z<.92 and abs(e.verts[0].co.y-e.verts[1].co.y)+abs(e.verts[0].co.x-e.verts[1].co.x)>.12:edges.append(e)
  bmesh.ops.subdivide_edges(bm,edges=edges,cuts=2,use_grid_fill=True)
  bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
 for p in bm.verts:p.co.z=patch(*p.co)
 for f in bm.faces:
  c=f.calc_center_median()
  if abs(c.y-19.45)<.0001 and abs(c.x-16.1)<1.9 and abs(f.normal.y)>.999:
   f.material_index=0
   uv=bm.loops.layers.uv.active
   if uv:
    for l in f.loops:l[uv].uv=(l.vert.co.x*.5,l.vert.co.z*.5)
 bm.normal_update();bm.to_mesh(m);bm.free();m.update()
bpy.context.scene['QA12']='Spine end roller, rounded run-in and landing. Estimated dimensions.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
