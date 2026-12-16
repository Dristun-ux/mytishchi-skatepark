import bpy,numpy as np,bmesh,json,collections
from pathlib import Path
from mathutils.bvhtree import BVHTree
src=Path(bpy.data.filepath)
dg=bpy.context.evaluated_depsgraph_get()
report={};edges=collections.defaultdict(list);trees=[]
for o in bpy.data.objects:
 if o.type!='MESH':continue
 m=o.data
 v=np.empty(len(m.vertices)*3,np.float32);m.vertices.foreach_get('co',v)
 a=np.empty(len(m.polygons),np.float32);m.polygons.foreach_get('area',a)
 uv=all(all(np.isfinite(p.uv)) for p in []) 
 bad=0
 for layer in m.uv_layers:
  coords=np.empty(len(layer.data)*2,np.float32);layer.data.foreach_get('uv',coords)
  bad+=int(np.sum(~np.isfinite(coords)))
 stats=dict(verts=len(v)//3,faces=len(a),bad_area=int(sum(a<1e-10)),nonfinite=int(sum(~np.isfinite(v))),bad_uv=bad)
 report[o.name]=stats
 if not o.name.endswith('_Ground'):continue
 trees.append((o.name,BVHTree.FromObject(o,dg)))
 b=bmesh.new();b.from_mesh(m);b.normal_update()
 stats['excess_faces']=sum(len(e.link_faces)>2 for e in b.edges)
 stats['flipped_pairs']=sum(e.is_manifold and not e.is_contiguous for e in b.edges)
 stats['loose']=sum(not e.link_faces for e in b.edges)
 stats['down']=sum(f.normal.z<-.01 for f in b.faces)
 stats['severe']=[]
 for e in b.edges:
  if e.is_boundary:
   k=tuple(sorted(tuple(round(a,4) for a in v.co) for v in e.verts));edges[k].append(o.name)
  if e.is_contiguous and min(f.normal.z for f in e.link_faces)>.55 and e.calc_face_angle()>.65:
   stats['severe'].append([round(float(e.calc_face_angle()*57.2958),1)]+[round(x,3) for x in e.verts[0].co])
 print(o.name,'degenerate/nm/flip/down/crease',*[stats[k] for k in ['bad_area','excess_faces','flipped_pairs','down']],len(stats['severe']),sorted(stats['severe'],reverse=True)[:2])
 b.free()
print('bad geometry or UV',[(k,v['bad_area'],v['nonfinite'],v['bad_uv']) for k,v in report.items() if v['bad_area']+v['nonfinite']+v['bad_uv']])
open_e=[(k,v[0]) for k,v in edges.items() if len(v)==1 and v[0]!='Out_Ground']
print('open',collections.Counter(n for k,n in open_e))
print('example',[(k,n) for k,n in open_e if n=='L_Deck_Ground'][:3])
def z(x,y):
 return max([p.z for k,t in trees if (p:=t.ray_cast((x,y,4),(0,0,-1))[0])] or [-100])
for name,x0,x1,y0,y1 in [('flatN',24.81,31.2,22.72,26.35),('flatE',32.65,36.3,13.4,20.8),('L1',24.8,32.85,15,22.8)]:
 h=np.array([[z(x,y) for x in np.arange(x0,x1,.05)] for y in np.arange(y0,y1,.05)])
 print(name,h.size,h.min(),h.max(),max(np.max(abs(np.diff(h,axis=i))) for i in [0,1]))
for o in bpy.data.objects:
 if 'Coping_Grind' not in o.name:continue
 v=np.array([p.co[:] for p in o.data.vertices])
 if (len(v)-2)%16:continue
 c=v[:-2].reshape(-1,16,3).mean(1)
 d=[min((t.find_nearest(p)[-1] for n,t in trees)) for p in c]
 print(o.name,'centres mm',np.round(np.percentile(d,[0,50,100])*1000,1),c[np.argmax(d)].round(3))
(src.parent/(src.stem+'_qa.json')).write_text(json.dumps(dict(meshes=report,open_edges=open_e),indent=1))

