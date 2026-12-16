"""Blender 5.3, QA10 -> QA11. Keep local deck elevations, replace depressed strips."""
import bpy,math,numpy as np
from pathlib import Path
src=Path(bpy.data.filepath)
assert bpy.context.scene.get('QA10') and not bpy.context.scene.get('QA11')
out=src.parent/('QA11_external.blend' if 'external' in src.name else 'Mytishchi_QA11.blend')
O=bpy.data.objects
def s(t):
 t=max(0,min(1,t));return t*t*(3-2*t)
def mix(a,b,w):return a+(b-a)*w
q=np.vstack([np.array([p.co[:] for p in O[n+'_Coping_Grind'].data.vertices])[:-2].reshape(-1,16,3).mean(1) for n in ('Q2','S1')])
tt=(q[:,0]-q[:,1]+3.7)*.7071067812
uu=(q[:,0]+q[:,1]-27.5)*.7071067812
i=np.argmax(tt);j=np.argmin(uu)
order=np.argsort(uu[j:])
def surf(x,y,z):
 t=(x-y+3.7)*.7071067812;u=(x+y-27.5)*.7071067812
 if -8.63<t<-3.30 and -3.4<u<3.5:
  top=.45+1.28*s((-3.99-t)/3.29)
  w=s((t+8.63)/1.08)*s((-3.30-t)/.69)
  if u<0:
   a=s((u+3.35)/2.52)
   z=mix(z,mix(z,top,a),w)
  else:
   z=mix(z,top,w*s((3.45-u)/2.40))
 if .4<t<7.75 and -3.3<u<2.91:
  # Constant height centre and radiused shoulders to the existing bowl.
  L=2.98;H=1.48;R=(L*L+H*H)/(2*H)
  lip=np.interp(u,uu[j:][order],tt[j:][order])
  d=max(0,min(L,t-lip+L))
  top=.45+R-math.sqrt(R*R-d*d) if t<lip else .45+H*s((7.54-t)/2.555)
  w=s((u+3.30)/.95)*s((2.91-u)/.55)*s((t-.4)/.6)*s((7.75-t)/.6)
  # Broaden the landing transition beyond the end of the metal edge.
  w=mix(w,s((u+3.30)/1.90)*s((2.91-u)/1.64)*s((7.75-t)/.6),s((t-4)/.98))
  z=mix(z,top,w)
 if 17.1<x<23 and 10.5<y<16.5:
  # Continuous crest with tangent side returns.
  dy=y-(12.35+(.24+.08*s((22-x)/3))*(23.55-x))
  a=.38*max(0,1-(dy/1.84)**2)**2
  b=max(0,z-.45)
  z=mix(z,.45+mix((b**3+a**3)**(1/3),a,s((x-18.55)/.50)),s((x-17.1)/.65)*s((22.45-x)/1.25))
 return z
for n in ('U_Bowl_Ground','W_Deck_Ground'):
 m=O[n].data
 for p in m.vertices:p.co.z=surf(*p.co)
 m.update()
for n in ('Q2','S1','S2','Q1'):
 m=O[n+'_Coping_Grind'].data
 rings=np.array([p.co[:] for p in m.vertices])[:-2].reshape(-1,16,3).mean(1)
 for p in m.vertices:
  idx=p.index//16 if p.index<len(rings)*16 else (0 if p.index==len(rings)*16 else -1)
  x,y,z=rings[idx]
  p.co.z+=surf(x,y,z-.009)-(z-.009)
 m.update()
bpy.context.scene['QA11']='Level lips, continuous roller. Estimated elevations.'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
