"""Generate a disposable Blender scene with analytically known bounds."""

import bpy
import runpy
import sys

worker, output = sys.argv[-2:]
scene = bpy.context.scene
scene.name = "测量"
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.01
scene.view_layers.new("第二层")
mesh = bpy.data.meshes.new("四边形")
mesh.from_pydata([(1, 0, 0), (3, 0, 0), (3, 2, 0), (1, 2, 0)], [], [(0, 1, 2, 3)])
mesh.update()
obj = bpy.data.objects.new("样本", mesh)
scene.collection.objects.link(obj)
mesh.uv_layers.new(name="纹理")
mesh.color_attributes.new(name="颜色", type="BYTE_COLOR", domain="CORNER")
obj.vertex_groups.new(name="固定")
obj.shape_key_add(name="Basis")
obj.shape_key_add(name="微调")
mirror = obj.modifiers.new("镜像", "MIRROR")
mirror.use_mirror_merge = False
sub = obj.modifiers.new("细分", "SUBSURF")
sub.subdivision_type = "SIMPLE"
sub.levels = 1
disabled = obj.modifiers.new("禁用", "SOLIDIFY")
disabled.show_viewport = False
parent = bpy.data.objects.new("父级", None)
target = bpy.data.objects.new("目标", None)
for item in (parent, target):
    scene.collection.objects.link(item)
parent.location.x = 10
obj.parent = parent
obj.location = (2, 3, 1)
obj.scale.x = 2
target.location.y = 5
target.keyframe_insert(data_path="location", frame=1)
target.location.y = 9
target.keyframe_insert(data_path="location", frame=12)
constraint = obj.constraints.new("COPY_LOCATION")
constraint.target = target
constraint.use_x = constraint.use_z = False
scene.frame_set(1)
if output:
    bpy.context.window.scene = bpy.data.scenes.new("其他场景")
    bpy.ops.wm.save_as_mainfile(filepath=output)
else:
    active = runpy.run_path(worker)["active"]
    for line in sys.stdin:
        print("DATA=" + active("fixture", line.strip()), flush=True)
