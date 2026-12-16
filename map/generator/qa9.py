"""Blender 5.3.1. Apply once to QA6 (preserve the raised L1 lip)."""
import bpy,bmesh,numpy as np,math
from pathlib import Path
src=Path(bpy.data.filepath)
out=src.parent/('QA9_external.blend' if 'external' in src.name else 'Mytishchi_QA9.blend')
assert bpy.context.scene.get('QA6') and not bpy.context.scene.get('QA7') and not bpy.context.scene.get('QA9')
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
 t=max(0,min(1,(r-.50)/1.30))
 w=smooth((x-24.8)/.57)
 return w*(1-smooth(t))**2.25+(1-w)*(1-smooth((y-21.30)/1.30))
for name in ['L_Deck_Ground','NE_Deck_Ground','U_Bowl_Ground','P2_Bank_Ground']:
 ob=O[name];bm=bmesh.new();bm.from_mesh(ob.data)
 if name=='L_Deck_Ground':
  edges=[e for e in bm.edges if not e.is_boundary and all(14.899<v.co.y<23.4 and v.co.z>1.54 for v in e.verts)]
  bmesh.ops.subdivide_edges(bm,edges=edges,cuts=3,use_grid_fill=True)
  bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if len(f.verts)>3])
 for p in bm.verts:
  x,y,z=p.co
  if y<14.82 or x<22.5:continue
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

# Shared changes in metres. Apply to both sides of each material seam.
def park(x,y,z):
 if z<=.450001:return 0.
 if x>31.5 and y>20.7:return .18*smooth((z-1.05)/.60)
 if x>26.6 and y>8 or x>=22.5 and y>=16:
  if y<14.82:
   if x>=30.899 and z<=1.05001:return 0.
   if x>=30.39 and y<11.25 and z<=1.05 and x>30.395:return .32*smooth((y-9.1)/4.1)*smooth((30.90-x)/.50)
   if x>30.901:return 0.
   return .32*smooth((y-9.1)/4.1)*max(0,min(1,(z-.45)/max(.34,1.10-.76*max(0,min(1,(13.2-y)/4.1)))))
  if x>=24.801:return .32*max(0,min(1,(z-1.05)/.50))
  return .32*(1-smooth((y-21.30)/1.30))*max(0,min(1,(z-.45)/(1.1-.50*smooth((y-21.30)/1.30))))
 if 20<x<26.6 and 9<y<16:return .20*(z-.45)/.70
 if x>21 and y>16:return 0.
 return .18*smooth((z-.45)/.90)
def line(x,y,z):
 t=(x-y+3.7)*.70710678;u=(x+y-27.5)*.70710678
 if abs(u)>1.94:return z
 w=smooth((1.94-abs(u))/.89)
 if -8<t<-3.5:
  target=.45+1.28*smooth((-3.99-t)/3.29)
  return z+w*(target-z)*smooth((t+8)/.85)
 if 1.65<t<7.7:
  target=.45+1.08*smooth((7.54-t)/2.555)
  if t<3.75:target=.45+1.08*(1-math.sqrt(1-(.964*max(0,(t-1.75)/2.0))**2))/(1-math.sqrt(1-.964**2))
  return z+w*(target-z)
 return z
for ob in O:
 n=ob.name
 if n.endswith('_Ground') and not n.startswith(('Out','E4')):
  for p in ob.data.vertices:
   x,y,z=p.co
   if n=='H_Street_Ground':continue
   if n=='W_Deck_Ground' and y<5.4 and x>14.1:
    p.co.z+=.18*smooth((z-1.05)/.60);continue
   if n=='U_Bowl_Ground' and 24.801<x<30.61 and 14.82<=y<21.301:dz=.32*(z-.45)/1.1
   elif n=='U_Bowl_Ground' and 26.6<x and 9.09<y<14.82:dz=.32*smooth((y-9.1)/4.1)*smooth((30.90-x)/.50)*min(1,(z-.45)/max(.34,1.10-.76*max(0,min(1,(13.2-y)/4.1))))
   elif n=='L_Deck_Ground' and y<14.82 and x>30.8 and abs(z-1.05)<.00001:dz=0
   else:dz=park(x,y,z)
   p.co.z=line(x,y,z+dz) if n in ('U_Bowl_Ground','W_Deck_Ground') else z+dz
 elif n.startswith(('F1_Fence','D1_Bench','SCALE_Bench','SCALE_Spawn','Q1_Coping','Q2_Coping','Q3_Coping','S1_Coping','S2_Coping','F3_Fence')):
  if n.startswith('Q2'):
   rings=np.array([p.co[:] for p in ob.data.vertices])[:-2].reshape(-1,16,3).mean(1)
   for p in ob.data.vertices:
    idx=p.index//16 if p.index<len(rings)*16 else (0 if p.index==len(rings)*16 else -1)
    x,y,z=rings[idx]
    p.co.z+=line(x,y,z-.009+.18)-(z-.009)
  else:
   for p in ob.data.vertices:p.co.z+=.18
 elif n in ('L_Coping_Grind','L3_Edge_Steel'):
  for p in ob.data.vertices:p.co.z+=.32*smooth((p.co.y-9.1)/4.1)
 else:continue
 ob.data.update()
for name,boxes in [('NE_Deck_Ground',[(31.54,32.13,25.75,26.42)]),('H_Street_Ground',[(33.5,34.2,-8.32,-8.01)]),('W_Deck_Ground',[(15.93,16.54,3.54,4.0)])]:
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
 if max(abs(delta))<1e-8:b.free();continue
 delta*=min(1,.035/max(abs(delta)))
 print(name,len(ids),min(delta),max(delta))
 for v,dz in zip(ids,delta):v.co.z+=dz
 b.normal_update();b.to_mesh(ob.data);b.free();ob.data.update()

# Realign the tube by translating complete cross sections to the new lip.
from mathutils.bvhtree import BVHTree
bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
ts=[BVHTree.FromObject(O[k],dg) for k in ('U_Bowl_Ground','W_Deck_Ground')]
ob=O['Q2_Coping_Grind']
rings=np.array([p.co[:] for p in ob.data.vertices])[:-2].reshape(-1,16,3).mean(1)
offset=[]
for x,y,z in rings:
 h=[p.z for tree in ts if (p:=tree.ray_cast((x,y,4),(0,0,-1))[0])]
 offset.append(max(h)+.009-z if h else 0.)
for p in ob.data.vertices:
 idx=p.index//16 if p.index<len(rings)*16 else (0 if p.index==len(rings)*16 else -1)
 p.co.z+=offset[idx]
ob.data.update()
def texture(stem,color):
 path=src.parent/(stem+'.png')
 if not path.exists():path=src.parent/'textures'/path.name
 im=bpy.data.images.load(str(path));im.colorspace_settings.name=color
 if 'external' not in src.name:im.pack()
 im.filepath_raw='//textures/'+path.name
 return im
for suffix in ['','_n','_r']:
 old=bpy.data.images['tiles'+suffix+'.png']
 new=texture('pavers9'+suffix,'Non-Color' if suffix else 'sRGB')
 old.user_remap(new);bpy.data.images.remove(old)
m=O['Out_Ground'].data
border=m.materials[1].copy();border.name='path_border'
for n in border.node_tree.nodes:
 if n.type=='TEX_IMAGE' and n.image.name=='pavers9.png':n.image=texture('pavers9_edge','sRGB')
m.materials.append(border)
for f in m.polygons:
 if f.material_index!=1:continue
 x,y,z=f.center
 if (0<x<33 and (26.49<y<26.91 or 27.94<y<28.36)) or (-8<y<23 and (37.18<x<37.51 or 38.64<x<38.96)):f.material_index=2
m.update()
bpy.context.scene['QA9']='Estimated park heights. Bank tops +1.05. Raised L1 +1.87. Pavers 2m repeat.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)