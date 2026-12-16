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
for name,pos,focus in [('path9',(20,27.7,1.8),(15,27.4,.4)),('fan9',(8,19.5,2.4),(15,12.5,1.4)),('run9',(18,9.5,3.8),(9,18,1.4)),('bowl9',(30,8,4.1),(18,14,1.1)),('corner9',(41,31,5),(34.5,24.5,1.3)),('deck9',(35,24,3.8),(28,19,1)),('rail9',(18,19,3.8),(26,23,1)),('bank9',(35,10,2.1),(32,19,1.35)),('reverse9',(23,26,2.8),(29,19,1))]:
 cam.location=pos
 cam.rotation_euler=(Vector(focus)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
 s.render.filepath=str(src.parent/(name+'.png'))
 bpy.ops.render.render(write_still=True)

