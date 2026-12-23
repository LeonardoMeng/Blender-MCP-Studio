"""Make a character without needing a pack: simple motions with known faults, written by hand."""

import math
import sys

import bpy
from mathutils import Quaternion, Vector

source, target = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.wm.open_mainfile(filepath=source)
rig = bpy.data.objects["BodyRig"]
rig.animation_data_create()
END = 24
for bone in rig.pose.bones:
    bone.rotation_mode = "QUATERNION"


def motion(name, pose):
    """pose(frame) gives world moves of the hips and world turns of bones."""
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    rig.animation_data.action = action
    for frame in range(END + 1):
        shift, turns = pose(frame)
        for bone in rig.pose.bones:
            rest = bone.bone.matrix_local.to_quaternion()
            turn = turns.get(bone.name, Quaternion())
            bone.rotation_quaternion = rest.inverted() @ turn @ rest
            bone.keyframe_insert("rotation_quaternion", frame=frame)
        hips = rig.pose.bones["hips"]
        hips.location = hips.bone.matrix_local.to_3x3().inverted() @ shift
        hips.keyframe_insert("location", frame=frame)


def along(x=0.0, y=0.0, z=0.0):
    return Vector((x, y, z))


motion("still", lambda f: (along(), {}))
# Both feet stay down and move backwards evenly: a floor that moves along, not a slide.
motion("glide", lambda f: (along(y=0.01 * f), {}))
# Stands for a while, then slips 0.1 sideways within 5 frames.
motion("slip", lambda f: (along(x=0.1 * min(1, max(0, (f - 10) / 5))), {}))
motion("float", lambda f: (along(z=0.05), {}))
# The left arm swings down through the body in the middle of the motion.
motion(
    "clip",
    lambda f: (along(), {"leftUpperArm": Quaternion((0, 1, 0), math.radians(130 * math.sin(math.pi * f / END)))}),
)
rig.animation_data.action = bpy.data.actions["still"]
bpy.ops.wm.save_as_mainfile(filepath=target)
