"""Blender Python, deterministic periodic paver material. One UV unit = 2 metres."""
import bpy,numpy as np
from pathlib import Path
out=Path(__file__).parent
N=1024
rng=np.random.default_rng(591)
y,x=np.indices((N,N),dtype=float)/N
def field(k):
 v=rng.normal(size=(k,k))
 i,j=(x*k).astype(int),(y*k).astype(int)
 a,b=x*k-i,y*k-j
 return sum(v[(j+l)%k,(i+h)%k]*(b if l else 1-b)*(a if h else 1-a) for l in (0,1) for h in (0,1))
def curve(a):
 t=np.clip(a,0,1);return t*t*(3-2*t)
Y=16*y;row=Y.astype(int);X=8*x+(row%2)*.5
cell=(row,X.astype(int)%8)
def per():return rng.normal(size=(16,8))[cell]
dx=125-250*abs(X%1-.5);dy=62.5-125*abs(Y%1-.5)
D=5-np.hypot(np.maximum(5-dx,0),np.maximum(5-dy,0))
grain=rng.normal(size=x.shape);mid=field(126);cloud=field(6)
D+=.32*grain+.5*mid
joint=curve((D-1.0)/4.2)
height=joint*(2.1+.23*per())+.09*grain+.12*mid
normal=np.stack([(np.roll(height,1,k)-np.roll(height,-1,k))/(4000/N) for k in (1,0)]+[np.ones_like(x)],2)
normal/=np.linalg.norm(normal,axis=2,keepdims=True)
tone=8*per()+4*mid+6*grain+4*cloud+2*field(32)+7*np.exp(-((D-4)/1.4)**2)-31*(1-joint)
warm=per()+.4*cloud
rgb=np.stack([tone+115+3*warm,tone+106+warm,tone+102-2*warm],2)/255
rough=.77+.04*mid+.03*grain+.10*(1-joint)+.025*per()
for name,arr in [('pavers9',rgb),('pavers9_edge',rgb+.205),('pavers9_n',.5+.5*normal),('pavers9_r',np.repeat(rough[:,:,None],3,2))]:
 im=bpy.data.images.new(name,N,N,alpha=False)
 im.colorspace_settings.name='Non-Color'
 im.pixels.foreach_set(np.dstack((np.clip(arr,0,1),np.ones_like(x))).astype('f').ravel())
 im.filepath_raw=str(out/(name+'.png'));im.file_format='PNG';im.save();bpy.data.images.remove(im)
