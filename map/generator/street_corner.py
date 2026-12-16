"""Blender 5.3.1, input QA5 only. All dimensions in metres."""
import bpy,bmesh,numpy as np,math,sys
from pathlib import Path
src=Path(bpy.data.filepath)
O=bpy.data.objects
assert bpy.context.scene.get('QA5') and not bpy.context.scene.get('QA6')
H=1.05 # provisional Q4 lip above street flat. Q3 rise remains 1.20
def smooth(t):
 t=max(0.,min(1.,t))
 return t*t*(3-2*t)
def bmget(o):
 b=bmesh.new();b.from_mesh(o.data);return b
def done(o,b,smooth_angle=0):
 bmesh.ops.triangulate(b,faces=[f for f in b.faces if len(f.verts)>3])
 b.normal_update();b.to_mesh(o.data);b.free();o.data.update()
 if smooth_angle:
  o.data.shade_smooth()
  o.data.set_sharp_from_angle(angle=math.radians(smooth_angle))
  for p in o.data.polygons:
   if p.normal.z<.02:p.use_smooth=False
# Use actual F3 stations. Quarter ellipse with a rounded runout at each end.
fence=O['F3_Fence_Render']
assert len(fence.data.vertices)==2888
pts=np.array([p.co[:] for p in fence.data.vertices[:2376]]).reshape(33,72,3)[:,:8,:2].mean(1)
def rise(x,y):
 a=np.clip(np.arctan2((y-22.9)/3.81,(x-32.9)/3.92),0,np.pi/2)
 if x<32.9 and y<22.9:return 0
 d=math.hypot(x-32.9-3.92*math.cos(a),y-22.9-3.81*math.sin(a))
 if x>=32.9 and y>=22.9 and ((x-32.9)/3.92)**2+((y-22.9)/3.81)**2>1:d=0
 return .60*smooth(1-(d-.30)/1.35)
def upper(x,y):
 return 1.05+.50*smooth((32.44-x)/1.54)+rise(x,y)*smooth((x-31.45)/.87)
# Project interior bank vertices between the actual two rings.
def bank_segments():
 b=bmget(O['P2_Bank_Ground'])
 lines=[[],[]]
 for e in b.edges:
  if not e.is_boundary: continue
  a,c=[v.co[:] for v in e.verts]
  if max(a[0],c[0])<30 or max(a[1],c[1])<19:continue
  if min(a[2],c[2])>1.04:lines[1].append([a[:2],c[:2]])
  if max(a[2],c[2])<.46:lines[0].append([a[:2],c[:2]])
 b.free()
 return [np.array(q) for q in lines]
rings=bank_segments()
def dist(q,r):
 a=r[:,0];d=r[:,1]-a
 t=np.clip(((q-a)*d).sum(1)/np.maximum((d*d).sum(1),1e-14),0,1)
 return np.linalg.norm(q-a-d*t[:,None],axis=1).min()
for key in ('NE_Deck_Ground','C1_Platform_Ground','P2_Bank_Ground'):
 o=O[key];b=bmget(o)
 for p in b.verts:
  x,y,z=p.co
  if x<31.2 or y<20.7 or z<.46:continue
  fac=smooth((x-31.2)/.4)*smooth((y-20.7)/.5)
  if x<32.6:fac*=smooth((y-24)/1.0)
  new=upper(x,y)
  if key=='P2_Bank_Ground':
   d0,d1=[dist([x,y],r) for r in rings]
   new=.45+(new-.45)*d0/max(1e-8,d0+d1)
  p.co.z=z+(new-z)*fac
 # Collapse obsolete overlapping wall vertices at both runouts.
 bmesh.ops.remove_doubles(b,verts=[v for v in b.verts if v.co.x>31 and v.co.y>20.7 and v.co.z>.99],dist=.00001)
 done(o,b,24)
# Preserve collision arc. Five bays with slender intermediate bars.
b=bmget(fence);b.verts.ensure_lookup_table();remove=[]
for i in range(33):
 if i in (0,6,13,19,26,32):continue
 for j in range(72):
  p=b.verts[i*72+j]
  if j>=8:remove.append(p);continue
  p.co.x=pts[i,0]+(p.co.x-pts[i,0])*.32
  p.co.y=pts[i,1]+(p.co.y-pts[i,1])*.32
  p.co.z=1.75 if j<4 else 2.82
bmesh.ops.delete(b,geom=remove,context='VERTS')
done(fence,b)
# Cut a narrow concrete step behind Q4. Leave Q3, F1 and all other park lips intact.
def side(x,y):return min(y+.105,x+y-20.24) if x>15.9 else 100
for name in ['W_Deck_Ground','H_Street_Ground']:
 o=O[name];b=bmget(o)
 if name=='W_Deck_Ground':
  for co,no in [((0,-.105,0),(0,1,0)),((0,-.135,0),(0,1,0)),((20.24,0,0),(1,1,0)),((20.21,0,0),(1,1,0))]:
   faces=[f for f in b.faces if f.calc_center_median().x>15.6 and f.calc_center_median().y<4.6 and (no[0]==0 or f.calc_center_median().y>-.5)]
   geom=set(faces)
   for f in faces:geom.update(f.edges);geom.update(f.verts)
   bmesh.ops.bisect_plane(b,geom=list(geom),plane_co=co,plane_no=no,dist=.000001)
 for v in b.verts:
  x,y,z=v.co
  if x<15.9 or y>4.1 or z<.00001:continue
  t=smooth(-side(x,y)/.03)
  if t==0:continue
  if name=='W_Deck_Ground' and x>37.19 and z<.46:continue
  v.co.z=z*(1-t*(1-H/1.65))
 done(o,b,22)
for name in ['Q4_Coping_Grind','F2_Fence_Render','F2_Fence_Collision']:
 o=O[name]
 for p in o.data.vertices:
  p.co.z-=1.65-H
  if name.startswith('F2'):p.co.y=p.co.y*(8.10/8.30)-.20
 o.data.update()
# Bring outer supports to pipe ends. Follow actual bank angle on R2.
for k in ('R1','R2','R4','R5'):
 ob=O[k+'_Posts']
 verts=ob.data.vertices
 n={'R1':3,'R2':4,'R4':4,'R5':4}[k]
 for i,dx in [(0,-.145),(n-1,.145)]:
  for p in verts[i*18:(i+1)*18]:
   p.co.x+=dx
   if k=='R2' and i==0:p.co.z+=dx*1.10/2.15
 if k=='R4':
  # Keep the brace, seat its head in the tube and anchor the foot.
  for j,p in enumerate(verts[72:90]):
   if 8<=j<16 or j==17:
    p.co.z+=.040
    p.co.x-=.04
 ob.data.update()
bpy.context.scene['QA6']='C1 rounded ends, F3 posts, Q4 street estimate %.2f m'%H
out=src.parent/('Mytishchi_QA6.blend' if 'external' not in src.name else 'QA6_external.blend')
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
