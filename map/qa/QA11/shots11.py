import bpy
from mathutils import Vector
from pathlib import Path
src=Path(bpy.data.filepath)
s=bpy.context.scene
for ob in bpy.data.objects:
 if ob.name.endswith('_Collision'):ob.hide_render=True
bpy.ops.object.camera_add()
cam=bpy.context.object
s.camera=cam
cam.data.lens=36
s.render.engine='BLENDER_WORKBENCH'
s.display.shading.light='STUDIO'
s.display.shading.color_type='TEXTURE'
s.display.shading.show_cavity=True
s.display.shading.cavity_type='WORLD'
s.display.render_aa='8'
s.render.resolution_percentage=100
s.render.resolution_x=1100
s.render.resolution_y=650
s.render.image_settings.file_format='PNG'
s.render.resolution_percentage=72
for name,pos,focus in [('volcano11',(22,5,2.1),(22.5,13,1.12)),('fan11',(8,19.5,2.4),(15,12.5,1.4)),('run11',(18,9.5,3.8),(9,18,1.4)),('side11',(20,16,4.2),(15,12.5,1.25)),('roller11',(20,8,2.1),(20.5,13,1)),('line11',(27,8,4),(20,13,1))]:
 cam.location=pos
 cam.rotation_euler=(Vector(focus)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
 s.render.filepath=str(src.parent/(name+'.png'))
 bpy.ops.render.render(write_still=True)

