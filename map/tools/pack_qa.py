import bpy, hashlib, numpy as np, json, re
from pathlib import Path
src=Path(bpy.data.filepath)
version=re.fullmatch(r'Mytishchi_(QA\d+)\.blend',src.name)[1]
assert bpy.context.scene.get(version)
def digest():
 h=hashlib.sha256()
 for o in sorted(bpy.data.objects,key=lambda o:o.name):
  if o.type!='MESH':continue
  v=np.empty(len(o.data.vertices)*3,np.float32)
  o.data.vertices.foreach_get('co',v)
  h.update(v.tobytes())
 return h.hexdigest()
def images():return [i for i in bpy.data.images if i.source=='FILE']
for im in images():
 if im.packed_file:continue
 p=src.parent/'textures'/im.filepath.replace(chr(92),'/').split('/')[-1]
 assert p.is_file(),str(p)
 im.filepath='//textures/'+p.name
 im.reload()
 im.pack()
out=src.parent.parent/'download'/'Mytishchi_Blender.blend'
out.parent.mkdir(exist_ok=True)
h=digest()
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
bpy.ops.wm.open_mainfile(filepath=str(out),load_ui=False,use_scripts=False)
assert h==digest() and all(i.packed_file for i in images())
data=dict(version=version,source=src.name,meshes=sum(o.type=='MESH' for o in bpy.data.objects),packed=len(images()),vertices_sha256=h,sha256=hashlib.sha256(out.read_bytes()).hexdigest(),bytes=out.stat().st_size)
(out.parent/'VERSION.txt').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
