"""Measure finished motions from the bones alone, without using the code that adjusts them."""

import json
import math
import sys

import bpy

scene, rig = bpy.context.scene, next(o for o in bpy.data.objects if o.type == "ARMATURE")
at = lambda name: rig.matrix_world @ rig.pose.bones[name].head  # noqa: E731
turn = lambda name: rig.pose.bones[name].matrix.to_quaternion()  # noqa: E731
still = lambda name: rig.data.bones[name].matrix_local.to_quaternion()  # noqa: E731
REST = still("leftHand").rotation_difference(still("leftIndexIntermediate"))
out = {}
for name in sys.argv[sys.argv.index("--") + 2 :]:
    action = bpy.data.actions[name]
    rig.animation_data.action = action
    rig.animation_data.action_slot = action.slots[0]
    start, end = (int(v) for v in action.frame_range)
    rows = {k: [] for k in ("lean", "ahead", "out", "elbow", "finger", "knee", "hips", "step")}
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        spine, arm = at("neck") - at("hips"), at("leftHand") - at("leftUpperArm")
        rows["lean"].append(math.degrees(math.atan2(-spine.y, spine.z)))
        rows["ahead"].append(math.degrees(math.atan2(-arm.y, -arm.z)))
        rows["out"].append(math.degrees(math.atan2(arm.x, -arm.z)))
        rows["elbow"].append(math.degrees((at("leftLowerArm") - at("leftUpperArm")).angle(at("leftHand") - at("leftLowerArm"))))
        rows["knee"].append(math.degrees((at("leftLowerLeg") - at("leftUpperLeg")).angle(at("leftFoot") - at("leftLowerLeg"))))
        bent = REST.rotation_difference(turn("leftHand").rotation_difference(turn("leftIndexIntermediate")))
        rows["finger"].append(math.degrees(min(bent.angle, 2 * math.pi - bent.angle)))
        rows["hips"].append(at("hips").z)
        rows["step"].append(at("leftFoot").y)
    out[name] = {k: dict(mean=sum(v) / len(v), low=min(v), high=max(v), range=max(v) - min(v)) for k, v in rows.items()}
    out[name]["frames"] = end - start
json.dump(out, open(sys.argv[sys.argv.index("--") + 1], "w"))
