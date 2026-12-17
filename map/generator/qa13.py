"""Blender 5.3, start with QA12. Width and bench transition are estimates."""
import bpy,bmesh,numpy as np,math
from pathlib import Path
src=Path(bpy.data.filepath)
assert bpy.context.scene.get('QA12') and not bpy.context.scene.get('QA13')
out=src.parent/'Mytishchi_QA13.blend'
O=bpy.data.objects
def begin(n):
 m=O[n].data;b=bmesh.new();b.from_mesh(m);b.normal_update()
 return m,b,b.loops.layers.uv.active
def finish():
 bmesh.ops.triangulate(b,faces=[f for f in b.faces if len(f.verts)>3])
 b.normal_update();b.to_mesh(m);b.free();m.update()
for name in ('Out_Ground','P2_Bank_Ground'):
 for p in O[name].data.vertices:
  x,y,z=p.co
  if 31<x<41 and 21<y<31 and z<.45001:p.co.z=.45
 O[name].data.update()
m,b,uv=begin('Out_Ground')
def paved(f):return f.material_index in (1,2)
def interior(e):return len(e.link_faces)==2 and all(paved(f) for f in e.link_faces)
def bend(p):
 x,y,z=p
 return x<-9.5 or 18.6<x<22.8 or (x>31.5 and y>21.3)
edges=[e for e in b.edges if interior(e) and e.calc_length()>.19 and bend((e.verts[0].co+e.verts[1].co)*.5)]
bmesh.ops.subdivide_edges(b,edges=edges,cuts=3,use_grid_fill=True)
bmesh.ops.triangulate(b,faces=[f for f in b.faces if len(f.verts)>3])
bounds=[[],[]]
for e in b.edges:
 if interior(e) or not any(paved(f) for f in e.link_faces):continue
 a,c=e.verts;x,y,_=(a.co+c.co)*.5
 if abs(y+13.5)<.0001 or (x<-11.7 and abs(y-24)<.0001):continue
 if x<-10.45:outer=x< -12.64 if y<25 else y>26.5+1.385*(x+10.5)+1.2 if x<-11.38 else y>27.5
 elif x>32.4 and y>22.3:outer=math.hypot(x-32.4,y-22.3)>5.45
 elif x>32.4:outer=x>38
 else:outer=y>27.55
 bounds[int(outer)].append((a.co[:2],c.co[:2]))
verts=list({v for f in b.faces if paved(f) for v in f.verts})
P=np.array([v.co[:2] for v in verts])
def distances(edges):
 a,c=np.array(edges).transpose(1,0,2);d=c-a
 def batch(p):
  q=p[:,None,:]-a
  r=q-d*np.clip((q*d).sum(2)/np.maximum(1e-14,(d*d).sum(1)),0,1)[:,:,None]
  return np.sqrt((r*r).sum(2).min(1))
 return np.concatenate([batch(P[i:i+100]) for i in range(0,len(P),100)])
di,do=map(distances,bounds)
D=dict(zip(verts,1.75*di/(di+do)))
for level in (.375,1.375):
 for e in list(b.edges):
  if not interior(e):continue
  a,c=e.verts;r=D[a]-level;t=D[c]-level
  if r*t>=0 or min(abs(r),abs(t))<.00002:continue
  _,v=bmesh.utils.edge_split(e,a,float(r/(r-t)));D[v]=level
 for f in list(b.faces):
  if not paved(f):continue
  cut=[v for v in f.verts if abs(D[v]-level)<.00002]
  if len(cut)==2 and not b.edges.get(tuple(cut)):bmesh.utils.face_split(f,*cut)
def along(x,y):
 if x>32.4:
  if y>22.3:return 32.4+5.45*math.atan2(x-32.4,y-22.3)
  return 32.4+5.45*math.pi/2+22.3-y
 return x
for f in b.faces:
 if not paved(f):continue
 d=sum(D[v] for v in f.verts)/len(f.verts)
 f.material_index=2 if d<.375 or d>1.375 else 1
 for l in f.loops:
  x,y,_=l.vert.co
  if x<31.6:
   v=y-26.50+.05*max(0,min(1,(x-20.15)/1.15))
   l[uv].uv=(x/2,v/2)
  else:l[uv].uv=(along(x,y)/2,(D[l.vert]+.75)/2)
finish()
m,b,uv=begin('W_Deck_Ground')
for axis,val in [(1,26.45),(1,23.35),(0,.25),(0,.95)]:
 fs=[f for f in b.faces if f.normal.z>.5 and -.5<f.calc_center_median().x<1.6 and f.calc_center_median().y>21.4 and f.calc_center_median().z>1.35 and min(v.co[axis] for v in f.verts)<val<max(v.co[axis] for v in f.verts)]
 es={e for f in fs for e in f.edges if not e.is_boundary and (axis==1 or max(v.co.y for v in e.verts)<26.451)}
 bmesh.ops.bisect_plane(b,geom=fs+list(es)+list({v for e in es for v in e.verts}),plane_co=(0,val,0) if axis else (val,0,0),plane_no=(0,1,0) if axis else (1,0,0),dist=.00001)
 b.normal_update()
def footprint(v):
 x,y,z=v.co
 return .24998<=x<=.95002 and 22.04998<=y<=26.45002 and z>1.4
fs=[f for f in b.faces if all(footprint(v) for v in f.verts)]
assert abs(sum(f.calc_area()*f.normal.z for f in fs)-3.08)<.001
res=bmesh.ops.extrude_face_region(b,geom=fs+list({e for f in fs for e in f.edges})+list({v for f in fs for v in f.verts}))
raised=[v for v in res['geom'] if isinstance(v,bmesh.types.BMVert)]
for v in raised:
 x,y,z=v.co;k=min(1,max(0,(y-22.05)/1.30))
 v.co.z=1.73+.15*k*k*(3-2*k)
bmesh.ops.remove_doubles(b,verts=[v for v in b.verts if footprint(v)],dist=.00002)
b.normal_update()
for f in b.faces:
 if all(footprint(v) for v in f.verts):
  f.material_index=0
  if abs(f.normal.z)<.2:
   f.smooth=False
   for l in f.loops:
    x,y,z=l.vert.co;l[uv].uv=((y if abs(f.normal.x)>.5 else x)/2,z/2)
finish()
ob=O['D1_Bench_Base'];old=ob.data
bpy.data.objects.remove(ob,do_unlink=True)
if not old.users:bpy.data.meshes.remove(old)
bpy.context.scene['QA13']='Continuous light paver bands and deck-integrated D1 plinth'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
