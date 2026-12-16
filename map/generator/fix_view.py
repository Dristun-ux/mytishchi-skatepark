"""Run in Blender 5.3.1 on a fresh copy of the 71c0efa map. Never overwrites the source.
blender -b --disable-autoexec map/Mytishchi.blend --python-exit-code 1 -P map/generator/fix_view.py -- output.blend
"""
import sys
from pathlib import Path
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bridge_fair import fair_bridge
src=Path(bpy.data.filepath).resolve()
out=Path(sys.argv[sys.argv.index('--')+1]).resolve() if '--' in sys.argv else src.with_name('Mytishchi_QA5.blend')
if out.exists() or out.suffix.lower()!='.blend': raise ValueError('Choose a new blend file')
scene=bpy.context.scene
objects=bpy.data.objects
me=objects['W_Deck_Ground'].data
assert len(me.vertices)==2129 and len(me.polygons)==3234 and not scene.get('QA5')
v=np.array([p.co[:] for p in me.vertices])
f=np.array([p.vertices[:] for p in me.polygons])
before=v.copy()
fair_bridge(v,f)
dz=v[:,2]-before[:,2]
assert np.sum(abs(dz)>1e-6) in range(30,36) and np.max(abs(dz))<.12
assert np.array_equal(v[:,:2],before[:,:2])
for i in np.flatnonzero(dz):me.vertices[int(i)].co.z=v[i,2]
me.update()
print('Z correction',dz.min(),dz.max())
# Limit smooth shading to ground. Exclude ledges, walls, breaklines, and rail ends.
for ob in objects:
    if ob.name in {'W_Deck_Ground','U_Bowl_Ground','L_Deck_Ground','NE_Deck_Ground','P2_Bank_Ground'}:
        mesh=ob.data
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=np.deg2rad(22))
        for p in mesh.polygons:
            if p.normal.z<.02:p.use_smooth=False
        mesh.update()
    if ob.name.endswith('_Collision') or ob.get('sk8_guide') or ob.type in {'CAMERA','LIGHT','EMPTY'}:
        ob.hide_set(True)
# Presentation only. Retain all object flags and ReSkate collision metadata.
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.overlay.show_overlays=False
            space.shading.type='SOLID'
            space.shading.color_type='TEXTURE'
            space.shading.show_cavity=False
            space.clip_start=.03
            space.clip_end=500
            from mathutils import Vector
            r=space.region_3d
            r.view_location=(18,11,1)
            r.view_rotation=Vector((-32,-14,-24)).to_track_quat('-Z','Y')
            r.view_distance=46
            r.view_perspective='PERSP'
for mat in bpy.data.materials:
    if mat.node_tree:
        nodes=mat.node_tree.nodes
        for node in nodes:
            if node.type=='TEX_IMAGE' and node.image and node.image.colorspace_settings.name=='sRGB':
                nodes.active=node
                break
for im in bpy.data.images:
    if im.source!='FILE' or im.packed_file:continue
    p=Path(bpy.path.abspath(im.filepath))
    if not p.is_file():p=src.parent/p.name
    if not p.is_file():raise FileNotFoundError(p)
    im.filepath=str(p)
    im.reload()
    if not im.size[0]:raise ValueError(im.name)
    im.pack()
    im.filepath_raw='//textures/'+p.name
scene['QA5']='71c0efa / bounded bridge correction, ground normals, uncluttered viewport'
bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True,copy=True,relative_remap=False)
print('Saved',out)
