"""Blender 5.3.1. Apply once to QA6 (preserve the raised L1 lip)."""
import bpy,bmesh,numpy as np,math
from pathlib import Path
src=Path(bpy.data.filepath)
out=src.parent/('QA8_external.blend' if 'external' in src.name else 'Mytishchi_QA8.blend')
assert bpy.context.scene.get('QA6') and not bpy.context.scene.get('QA7') and not bpy.context.scene.get('QA8')
O=bpy.data.objects
for name in ['W2_Wall','W3_Wall']:
 if name in O:
  ob=O[name];mesh=ob.data
  bpy.data.objects.remove(ob,do_unlink=True)
  if not mesh.users:bpy.data.meshes.remove(mesh)
def smooth(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def corner(x,y):
 if x<31.45 or y<20.7:return 0
 a=max(0,min(math.pi/2,math.atan2((y-22.9)/3.81,(x-32.9)/3.92)))
 if x<32.9 and y<22.9:return 0
 d=math.hypot(x-32.9-3.92*math.cos(a),y-22.9-3.81*math.sin(a))
 if x>=32.9 and y>=22.9 and ((x-32.9)/3.92)**2+((y-22.9)/3.81)**2>1:d=0
 return .60*smooth(1-(d-.30)/1.35)*smooth((x-31.45)/.87)
# Centre line of the actual 16-sided coping, starting AFTER the short return.
v=np.array([p.co[:] for p in O['L_Coping_Grind'].data.vertices])
axis=v[:-2].reshape(-1,16,3).mean(1)
axis=axis[(axis[:,1]<20.801)&(axis[:,1]>13),:2]
a=axis[:-1];d=axis[1:]-a;dd=np.maximum(1e-12,(d*d).sum(1))
def shoulder(x,y):
 if x<24.801:return 1-smooth((y-21.30)/1.30)
 if y>22.65 or x>32.52:return 0.
 q=[x,y]-a
 t=np.clip((q*d).sum(1)/dd,0,1)
 r=np.linalg.norm(q-t[:,None]*d,axis=1).min()
 return 1-smooth((r-.50)/1.30)
for name in ['L_Deck_Ground','NE_Deck_Ground','U_Bowl_Ground','P2_Bank_Ground']:
 ob=O[name];bm=bmesh.new();bm.from_mesh(ob.data)
 if name=='L_Deck_Ground':
  edges=[e for e in bm.edges if not e.is_boundary and all(14.899<v.co.y<23.4 and v.co.z>1.54 for v in e.verts)]
  bmesh.ops.subdivide_edges(bm,edges=edges,cuts=3,use_grid_fill=True)
  bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
 for p in bm.verts:
  x,y,z=p.co
  if y<14.89 or x<22.5:continue
  if name=='NE_Deck_Ground':
   if x>32.6 or z<1.05001:continue
   p.co.z=1.05+corner(x,y) if y>23 else min(z,1.05+max(corner(x,y),.50*shoulder(x,y)))
  elif name=='P2_Bank_Ground' and x>30.6:
   if x>32.6 or y<26.79:continue
   p.co.z=.45+(.60+corner(x,y))*max(0,min(1,(27.2-y)/.4))
  elif name=='U_Bowl_Ground':
   if y>=21.299:p.co.z=z-max(0,z-.45)*(.50/1.10)*smooth((y-21.30)/1.30)
  elif name=='L_Deck_Ground':
   p.co.z=z-max(0,z-.45)*(.50/1.10)*(1-shoulder(x,y))
  else:p.co.z=z-max(0,z-.45)*(.50/1.10)
 if name in ('NE_Deck_Ground','L_Deck_Ground'):
  for p in bm.verts:
   x,y,z=p.co
   if abs(x-30.60315)<.001 and abs(y-26.8)<.001:p.co.z=1.05
  bmesh.ops.remove_doubles(bm,verts=[v for v in bm.verts if v.co.x>30.45 and v.co.y>14.86],dist=.00001)
 bm.normal_update();bm.to_mesh(ob.data);bm.free();ob.data.update()
 if name=='L_Deck_Ground':
  ob.data.shade_smooth();ob.data.set_sharp_from_angle(angle=math.radians(24))
for name in ['R2_Grind','R2_Lower_Grind','R2_Posts','M3M4_Ledge','M3M4_Edge_Steel']:
 ob=O[name]
 for p in ob.data.vertices:
  p.co.z-=.50*max(0,min(1,(p.co.x-22.65)/2.15))
 ob.data.update()
# Complete the height conversion on the west return missed by QA6.
ob=O['H_Street_Ground']
bm=bmesh.new();bm.from_mesh(ob.data)
for p in bm.verts:
 x,y,z=p.co
 if 14<x<15.90 and 1<y<4.4 and z>0:p.co.z*=1.05/1.65
# Synchronise split positions across the bank/platform seam (QA6 plane cuts).
for e in list(bm.edges):
 if not e.is_boundary:continue
 a0,a1=sorted(e.verts,key=lambda p:p.co.x)
 if abs(a0.co.x-19.3818)<.0001 and abs(a1.co.x-19.5545)<.0001 and abs(a0.co.z-1.05)<.001:
  for target in (-.105,-.135):
   _,mid=bmesh.utils.edge_split(e,a0,(target-a0.co.y)/(a1.co.y-a0.co.y))
   a0=mid;e=bm.edges.get((mid,a1))
bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
bm.normal_update();bm.to_mesh(ob.data);bm.free();ob.data.update()
# Match split edges on the path side as well.
ob=O['Out_Ground'];bm=bmesh.new();bm.from_mesh(ob.data)
for e in list(bm.edges):
 if not e.is_boundary:continue
 a0,a1=e.verts
 if max(abs(a0.co.x-37.2),abs(a1.co.x-37.2))>.0001:continue
 for target in (-.105,-.135):
  if min(a0.co.y,a1.co.y)<target<max(a0.co.y,a1.co.y):
   bmesh.utils.edge_split(e,a0,(target-a0.co.y)/(a1.co.y-a0.co.y))
bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
bm.to_mesh(ob.data);bm.free();ob.data.update()
# Local gradient fairing. Keep all seams, lips, steep sides and flat vertices locked.
for name,boxes in [('H_Street_Ground',[(15.36,16.02,3.04,3.37)]),('NE_Deck_Ground',[(31.40,32.28,14.95,15.25)]),('U_Bowl_Ground',[(24.50,24.78,20.56,20.85)])]:
 ob=O[name];b=bmesh.new();b.from_mesh(ob.data);b.normal_update()
 ids=[v for v in b.verts if not v.is_boundary and any(x0<v.co.x<x1 and y0<v.co.y<y1 for x0,x1,y0,y1 in boxes) and min(f.normal.z for f in v.link_faces)>.28 and abs(v.co.z-1.05)>.0001]
 if not ids:b.free();continue
 lookup={v:j for j,v in enumerate(ids)}
 M=[];r=[]
 for e in {e for v in ids for f in v.link_faces for e in f.edges}:
  if not e.is_contiguous or min(f.normal.z for f in e.link_faces)<.28:continue
  D=np.zeros((2,len(ids)));g=np.zeros(2)
  for sign,f in zip((1,-1),e.link_faces):
   p=np.array([v.co[:] for v in f.verts]);G=sign*np.linalg.inv(np.column_stack([p[:,:2],np.ones(3)]))[:2]
   g+=G@p[:,2]
   for i,v in enumerate(f.verts):
    if v in lookup:D[:,lookup[v]]+=G[:,i]
  w=math.sqrt(e.calc_length());M.extend(w*D);r.extend(-w*g)
 delta=np.linalg.lstsq(np.vstack([M,2*np.eye(len(ids))]),np.r_[r,np.zeros(len(ids))],rcond=None)[0]
 delta*=min(1,(.025 if name=="H_Street_Ground" else .018)/max(abs(delta)))
 print(name,len(ids),min(delta),max(delta))
 for v,dz in zip(ids,delta):v.co.z+=dz
 b.normal_update();b.to_mesh(ob.data);b.free();ob.data.update()
bpy.context.scene['QA8']='Common +1.05 banks, local raised L1 +1.55, no W2/W3.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)