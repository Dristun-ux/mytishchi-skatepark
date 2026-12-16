"""Blender 5.3.1. Run on QA6 only, keep previous versions."""
import bpy,math,bmesh
from pathlib import Path
src=Path(bpy.data.filepath)
out=src.parent/('QA7_flat_external.blend' if 'external' in src.name else 'Mytishchi_QA7_flat.blend')
assert bpy.context.scene.get('QA6') and not bpy.context.scene.get('QA7')
O=bpy.data.objects
for name in ['W2_Wall','W3_Wall']:
 if name in O:
  ob=O[name];mesh=ob.data
  bpy.data.objects.remove(ob,do_unlink=True)
  if not mesh.users:bpy.data.meshes.remove(mesh)
def smooth(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def weight(y):return smooth((y-13.25)/1.62)
def corner(x,y):
 if x<31.45 or y<20.7:return 0
 a=max(0,min(math.pi/2,math.atan2((y-22.9)/3.81,(x-32.9)/3.92)))
 if x<32.9 and y<22.9:return 0
 d=math.hypot(x-32.9-3.92*math.cos(a),y-22.9-3.81*math.sin(a))
 if x>=32.9 and y>=22.9 and ((x-32.9)/3.92)**2+((y-22.9)/3.81)**2>1:d=0
 return .60*smooth(1-(d-.30)/1.35)*smooth((x-31.45)/.87)
for name in ['L_Deck_Ground','NE_Deck_Ground','U_Bowl_Ground','P2_Bank_Ground']:
 ob=O[name];bm=bmesh.new();bm.from_mesh(ob.data)
 for p in bm.verts:
  x,y,z=p.co
  if y<13.25 or x<22.5:continue
  if name=='NE_Deck_Ground':
   if x>32.6:continue
   if x>30.901 and y<20.7:
    p.co.z=1.05
    continue
   p.co.z=z+(1.05+corner(x,y)-z)*weight(y)
  elif name=='P2_Bank_Ground' and x>30.6:
   if x>32.6 or y<26.79:continue
   p.co.z=.45+(.60+corner(x,y))*max(0,min(1,(27.2-y)/.4))
  else:
   if name=='U_Bowl_Ground' and y<16 and x<26.5:continue
   if name=='L_Deck_Ground' and y<14.9 and x>=30.899 and z<=1.0501:continue
   p.co.z=z-max(0,z-.45)*(.50/1.10)*weight(y)
 bmesh.ops.remove_doubles(bm,verts=[v for v in bm.verts if v.co.x>30.5 and v.co.y>14.86],dist=.00001)
 bm.normal_update();bm.to_mesh(ob.data);bm.free();ob.data.update()
for name in ['R2_Grind','R2_Lower_Grind','R2_Posts','M3M4_Ledge','M3M4_Edge_Steel','L_Coping_Grind','L3_Edge_Steel']:
 ob=O[name]
 for p in ob.data.vertices:
  x,y,z=p.co
  p.co.z-=.50*(weight(y) if name in ('L_Coping_Grind','L3_Edge_Steel') else max(0,min(1,(x-22.65)/2.15)))
 ob.data.update()
bpy.context.scene['QA7']='W2 W3 removed. Common +1.05 deck across bank tops, including R2.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)