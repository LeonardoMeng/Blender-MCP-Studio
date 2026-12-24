"""Compare a finished character with the source clips, without using the retargeting code."""

import json
import math
import sys

import bpy


source, target = sys.argv[sys.argv.index("--") + 1 :]
clips = json.load(open(source, encoding="utf-8"))
scene = bpy.context.scene
rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
rig = rigs[0]
CHAIN = [
    side + name
    for side in ("left", "right")
    for name in ("UpperArm", "LowerArm", "UpperLeg", "LowerLeg")
]
NEXT = {"UpperArm": "LowerArm", "LowerArm": "Hand", "UpperLeg": "LowerLeg", "LowerLeg": "Foot"}


def follow(name):
    return next(name.replace(a, b) for a, b in NEXT.items() if a in name)


def play(obj, action):
    obj.animation_data_create()
    obj.animation_data.action = action
    obj.animation_data.action_slot = action.slots[0]


def turned(obj, a, b):
    """Joint-to-joint direction, relative to the same line at rest."""
    pose, rest = obj.pose.bones, obj.data.bones
    now = (obj.matrix_world.to_3x3() @ (pose[b].head - pose[a].head)).normalized()
    then = (obj.matrix_world.to_3x3() @ (rest[b].head_local - rest[a].head_local)).normalized()
    return now, then


out = dict(
    fps=scene.render.fps,
    actions=[a.name for a in bpy.data.actions],
    armatures=len(rigs),
    unpacked=[i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file],
    angles={},
    wrists={},
    hang={},
)

# Fingers without source keys must return to rest after a motion that bends them.
out["fingers"] = {}
for name in ("idle", "wave"):
    play(rig, bpy.data.actions[name])
    scene.frame_set(5)
    out["fingers"][name] = max(
        math.degrees(b.matrix_basis.to_quaternion().angle) % 360
        for b in rig.pose.bones
        if "Middle" in b.name
    )

for name, clip in clips.items():
    before, known = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=clip["file"])
    other = next(o for o in set(bpy.data.objects) - before if o.type == "ARMATURE")
    action = next(
        a for a in set(bpy.data.actions) - known if a.name.split(".")[0] == clip["clip"]
    )
    old = {n: o for o, n in clip["bones"].items()}
    play(other, action)
    play(rig, bpy.data.actions[name])
    worst, wrist, hang = dict.fromkeys(CHAIN, 0), 0, []
    end = round(bpy.data.actions[name].frame_range[1])
    # Whole frames and the halves between them, so interpolation is compared as well.
    for index in range(0, 2 * end, 7):
        index /= 2
        time = action.frame_range[0] + (action.frame_range[1] - action.frame_range[0]) * index / end
        ours, theirs = {}, {}
        scene.frame_set(math.floor(index), subframe=index % 1)
        for bone in CHAIN:
            ours[bone] = turned(rig, bone, follow(bone))
        for side, x in (("left", 1), ("right", -1)):
            arm, hand = (rig.pose.bones[side + n] for n in ("LowerArm", "Hand"))
            wrist = max(wrist, math.degrees((arm.tail - arm.head).angle(hand.tail - hand.head)))
            way = hand.head - rig.pose.bones[side + "UpperArm"].head
            hang.append(math.degrees(math.atan2(-way.z, way.x * x)))
        scene.frame_set(math.floor(time), subframe=time % 1)
        for bone in CHAIN:
            theirs[bone] = turned(other, old[bone], old[follow(bone)])
        for bone in CHAIN:
            (now, then), (goal, base) = ours[bone], theirs[bone]
            # Rest directions of the packs differ by a few degrees. That offset is kept.
            allowance = math.degrees(then.angle(base))
            worst[bone] = max(worst[bone], math.degrees(now.angle(goal)) - allowance)
    out["angles"][name] = worst
    out["wrists"][name], out["hang"][name] = wrist, sum(hang) / len(hang)
    for obj in set(bpy.data.objects) - before:
        bpy.data.objects.remove(obj)

brows = next((o for o in bpy.data.objects if o.name == "Eyebrows"), None)
if brows:
    shader = next(n for n in brows.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    mix = shader.inputs["Base Color"].links[0].from_node
    out["brows"] = max(next(i for i in mix.inputs if i.type == "RGBA" and not i.is_linked).default_value[:3])
json.dump(out, open(target, "w", encoding="utf-8"))
