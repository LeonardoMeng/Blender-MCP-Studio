"""Damage a copy of the base body in one specific way."""

import sys

import bpy

kind, target = sys.argv[-2:]
rig, body = bpy.data.objects["BodyRig"], bpy.data.objects["Body"]
groups = body.vertex_groups


def edit(change):
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    change(rig.data.edit_bones)
    bpy.ops.object.mode_set(mode="OBJECT")


def drop(bones):
    bones.remove(bones["leftToes"])


def reparent(bones):
    bones["leftUpperLeg"].parent = bones["spine"]


def droop(bones):
    for side in ("left", "right"):
        bones[side + "LowerArm"].tail.z -= 0.05


def shift(bones):
    bones["leftLowerLeg"].head.x += 0.02


def rigid():
    # Hard elbows: the whole forearm region follows the hand's neighbour only.
    for v in body.data.vertices:
        for g in list(v.groups):
            name = groups[g.group].name
            if name.endswith("LowerArm") and v.index % 2:
                groups[name.replace("Lower", "Upper")].add([v.index], g.weight, "ADD")
                groups[name].remove([v.index])


if kind == "bones":
    edit(drop)
elif kind == "hierarchy":
    edit(reparent)
elif kind == "restPose":
    edit(droop)
elif kind == "symmetry":
    edit(shift)
elif kind == "weights":
    for i in range(10):
        for group in groups:
            group.remove([i])
elif kind == "wrongSide":
    left = [v.index for v in body.data.vertices if v.co.x > 0.1 and v.co.z < 0.1]
    left = left or [max(body.data.vertices, key=lambda v: v.co.x).index]
    groups["rightHand"].add(left, 0.5, "ADD")
elif kind == "deformation":
    rigid()
elif kind == "mounts":
    bpy.data.objects.remove(bpy.data.objects["MOUNT_tail"])
elif kind == "mesh":
    body.data.vertices[0].co.x += 0.05
elif kind == "uv":
    body.data.uv_layers.remove(body.data.uv_layers[0])
elif kind == "topology":
    bpy.context.view_layer.objects.active = body
    body.modifiers.new("Extra", "SUBSURF")
    with bpy.context.temp_override(object=body):
        bpy.ops.object.modifier_move_to_index(modifier="Extra", index=0)
        bpy.ops.object.modifier_apply(modifier="Extra")
elif kind == "proportions":
    edit(lambda bones: setattr(bones["head"], "head", (0, 0, 0.85)))
bpy.ops.wm.save_as_mainfile(filepath=target)
