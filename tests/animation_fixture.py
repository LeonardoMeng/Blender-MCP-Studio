"""Build a small authored performance and export a separate sampled GLB."""

import bpy
from pathlib import Path
import runpy
import sys

worker, output = sys.argv[-2:]
scene = bpy.context.scene
scene.name = "表演"
scene.render.fps = 30
scene.render.fps_base = 1.001
scene.frame_start = 1
scene.frame_end = 60
scene.timeline_markers.new("微笑", frame=12)
obj = bpy.data.objects["Cube"]
obj.name = "脸"
obj["smile"] = 0.4
basis = obj.shape_key_add(name="基准")
left = obj.shape_key_add(name="嘴角")
right = obj.shape_key_add(name="修正")
right.relative_key = left
for i, k in enumerate((left, right)):
    k.data[i].co.z += 0.3
    k.slider_min = -0.5
    k.slider_max = 1.5
    f = k.driver_add("value")
    d = f.driver
    d.type = "SCRIPTED"
    v = d.variables.new()
    v.name = "amount"
    v.type = "SINGLE_PROP"
    v.targets[0].id = obj
    v.targets[0].data_path = '["smile"]'
    d.expression = "amount" if i == 0 else "amount * 0.5"
    f.mute = True
obj.data.uv_layers.active.name = "脸UV"
mat = obj.data.materials[0]
mat.name = "皮肤"
node = mat.node_tree.nodes.new("ShaderNodeMapping")
node.inputs["Location"].keyframe_insert(data_path="default_value", index=0, frame=1)
bpy.ops.object.armature_add()
arm = bpy.context.object
arm.name = "面部骨架"
pb = arm.pose.bones[0]
pb.name = "下颌"
pb["jaw"] = 0.1
pb.keyframe_insert(data_path="location", index=2, frame=1)
pb.location.z = 0.2
pb.keyframe_insert(data_path="location", index=2, frame=11)
anim = obj.animation_data_create()


def motion(label, index):
    obj.location[index] = 0
    obj.keyframe_insert(data_path="location", index=index, frame=1)
    obj.location[index] = 2
    obj.keyframe_insert(data_path="location", index=index, frame=11)
    action = anim.action
    action.name = label
    curves = (
        action.layers[0].strips[0].channelbags[0].fcurves
        if hasattr(action, "layers")
        else action.fcurves
    )
    curves[0].keyframe_points[0].interpolation = "LINEAR"
    anim.action = None
    return action


first = motion("平移", 0)
second = motion("叠加", 1)
if hasattr(first, "slots"):
    spare = first.slots.new(id_type="OBJECT", name="备用")
    bag = first.layers[0].strips[0].channelbags.new(spare)
    bag.fcurves.new(data_path="scale", index=0).keyframe_points.insert(1, 1)
base = anim.nla_tracks.new()
base.name = "主轨"
s = base.strips.new("第一次", 1, first)
s.scale = 1.5
s.repeat = 2
base.strips.new("再次", 40, first)
overlay = anim.nla_tracks.new(prev=base)
overlay.name = "混合轨"
extra = overlay.strips.new("混合", 5, second)
extra.blend_type = "ADD"
extra.blend_in = 2
extra.blend_out = 2
extra.use_reverse = True
silent = anim.nla_tracks.new(prev=overlay)
silent.name = "静音"
silent.mute = True
silent.strips.new("静音片段", 20, second).mute = True
scene.frame_set(12)
if output:
    bpy.ops.wm.save_as_mainfile(filepath=output)
    bpy.ops.export_scene.gltf(
        filepath=str(Path(output).with_suffix(".glb")),
        export_format="GLB",
        export_animation_mode="SCENE",
        export_bake_animation=True,
        export_frame_range=True,
        export_force_sampling=True,
    )
else:
    active = runpy.run_path(worker)["active"]
    for line in sys.stdin:
        print("DATA=" + active("fixture"), flush=True)
