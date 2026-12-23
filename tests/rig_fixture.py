"""Disposable armatures, bindings and driver definitions for real Blender tests."""

import bpy
import runpy
import sys

worker, output = sys.argv[-2:]
scene = bpy.context.scene
scene.name = "绑定"


def rig(name, names):
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    last = None
    for i, label in enumerate(names):
        b = data.edit_bones.new(label)
        b.head = (0, 0, i)
        b.tail = (0, 0, i + 1)
        if label != "控制":
            b.parent = last
            b.use_connect = last is not None
        else:
            b.use_deform = False
            b.head = (1, 0, 2)
            b.tail = (1, 0, 3)
        last = b
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


body = rig("人体", ["髋", "腿", "控制"])
body.data.collections.new("控件").assign(body.data.bones["控制"])
body.pose.bones["控制"].location.x = 0.25
leg = body.pose.bones["腿"]
ik = leg.constraints.new("IK")
ik.target = body
ik.subtarget = "控制"
ik.chain_count = 1
ik.influence = 0.75
for kind in (
    "COPY_LOCATION",
    "COPY_ROTATION",
    "COPY_TRANSFORMS",
    "CHILD_OF",
    "TRACK_TO",
    "LIMIT_LOCATION",
    "LIMIT_ROTATION",
    "LIMIT_SCALE",
    "STRETCH_TO",
    "TRANSFORM",
):
    c = leg.constraints.new(kind)
    c.mute = True
    if hasattr(c, "target"):
        c.target = body
        c.subtarget = "控制"
    if kind == "COPY_LOCATION":
        c.owner_space = "LOCAL"
        c.target_space = "POSE"
body["开关"] = 0.5
curve = body.driver_add("scale", 0)
curve.mute = True
d = curve.driver
d.type = "SCRIPTED"
var = d.variables.new()
var.name = "factor"
var.type = "SINGLE_PROP"
var.targets[0].id = body
var.targets[0].data_path = '["开关"]'
d.expression = "1 + factor"


def attach(name):
    obj = rig(name, ["根", "末端"])
    obj.parent = body
    obj.parent_type = "BONE"
    obj.parent_bone = "髋"
    return obj


skirt = attach("裙骨")
attach("附加甲")
attach("附加乙")


def mesh(name, armatures):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    for arm in armatures:
        obj.modifiers.new(arm.name, "ARMATURE").object = arm
    obj.vertex_groups.new(name="髋").add([0, 1], 0.75, "REPLACE")
    obj.vertex_groups.new(name="末端").add([2], 1.0, "REPLACE")
    obj.vertex_groups.new(name="控制").add([1], 0.25, "REPLACE")


mesh("身体", [body])
mesh("裙装", [body, skirt])
bpy.context.view_layer.update()
if output:
    bpy.ops.wm.save_as_mainfile(filepath=output)
else:
    active = runpy.run_path(worker)["active"]
    for line in sys.stdin:
        print("DATA=" + active("fixture"), flush=True)
