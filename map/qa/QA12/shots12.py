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
s.render.resolution_percentage=150
s.render.image_settings.file_format='JPEG'
s.render.image_settings.quality=93
for name,pos,focus in [["line",[27,8,4],[20,13,1]],["spine",[22.8,15.2,6.1],[16.1,19.7,1.1]],["end",[16.12,23.28,1.94],[16.1,19.4,1.19]],["rail",[11,23,3.3],[16,20.2,0.95]],["top",[16.1,20.4,10],[16.1,20.5,0]],["run",[18,9.5,3.8],[9,18,1.4]],["curve",[11.7,14,1.8],[6.35,18.1,1.13]],["bench",[4.8,22,2.4],[0.59,24.9,1.76]],["seat",[1.9,22.3,1.69],[0.64,24,1.71]],["fan",[8,19.5,2.4],[15,12.5,1.4]],["side",[20,16,4.2],[15,12.5,1.25]],["joint",[20.1,12.7,2.9],[16.5,14,1.42]],["volcano",[22,5,2.1],[22.5,13,1.12]],["overview",[52,46,43],[18,13,0]],["bowl",[6,5,6],[17,15,1]],["deck",[32,25,4],[19,19,1]],["reverse",[11,21,6],[19,14,1]],["path",[20,27.7,1.8],[15,27.4,0.4]]]:
 name=name+'12'
 cam.location=pos
 cam.rotation_euler=(Vector(focus)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
 s.render.filepath=str(src.parent/(name+'.jpg'))
 bpy.ops.render.render(write_still=True)

