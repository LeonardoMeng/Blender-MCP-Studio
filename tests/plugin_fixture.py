"""Look at a character with a face without using the plugin code, or damage it on purpose."""

import json
import sys

import bpy
from mathutils import Matrix

mode, target = sys.argv[sys.argv.index("--") + 1 :]
scene = bpy.context.scene
faces = [o for o in scene.objects if o.name.startswith("Face")]
rig = bpy.data.objects["BodyRig"]

if mode == "break":
    faces[0].shape_key_remove(faces[0].data.shape_keys.key_blocks["blink"])
    for point in faces[0].data.shape_keys.key_blocks["happy"].data:
        point.co.y += 0.1
elif mode == "sink":
    for point in faces[0].data.shape_keys.key_blocks["happy"].data:
        point.co.y += 0.1
elif mode == "remove":
    bpy.data.objects.remove(faces[0])
elif mode == "strip":
    bpy.data.objects.remove(bpy.data.objects["Outfit_top"])
elif mode == "unbind":
    bpy.data.objects["Outfit_shoes"].modifiers.clear()
elif mode == "shrink":  # Pull the sweater under the skin
    top = bpy.data.objects["Outfit_top"].data
    for point in top.vertices:
        point.co -= point.normal * 0.03
elif mode == "clothes":
    garments = {}
    for obj in scene.objects:
        if obj.name.startswith("Outfit_"):
            sets = {g.index: g.name for g in obj.vertex_groups}
            sums = [sum(g.weight for g in v.groups) for v in obj.data.vertices]
            garments[obj.name[7:]] = dict(
                bones=sorted(set(sets.values())), weights=[min(sums), max(sums)],
                color=list(obj.data.materials[0].diffuse_color),
            )  # fmt: skip
    skin = {m.name: list(m.diffuse_color) for m in bpy.data.objects["Body"].data.materials}
    mounts = {o["studio_mount"]: list(o.matrix_world.translation) for o in scene.objects if o.get("studio_mount")}
    json.dump(dict(garments=garments, skin=skin, mounts=mounts), open(target, "w", encoding="utf-8"))
    raise SystemExit
if mode != "read":
    bpy.ops.wm.save_as_mainfile(filepath=target)
    raise SystemExit

keys = faces[0].data.shape_keys
face, body = keys.animation_data, rig.animation_data
out = dict(
    faces=len(faces),
    colors={m.name: list(m.diffuse_color) for m in faces[0].data.materials},
    body=body.action.name if body and body.action else None,
    face=face.action.name if face and face.action else None,
    actions=sorted(a.name for a in bpy.data.actions),
    end=scene.frame_end,
    frames=[],
)
head = rig.pose.bones["head"]


def seen():
    result = faces[0].evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = result.to_mesh()
    # In head space, only the expression may move the face.
    space = (rig.matrix_world @ head.matrix).inverted() @ result.matrix_world
    points = [space @ v.co for v in mesh.vertices]
    result.to_mesh_clear()
    return points


for frame in range(scene.frame_end + 2):
    scene.frame_set(frame)
    evaluated = keys.evaluated_get(bpy.context.evaluated_depsgraph_get())
    turn = head.matrix.to_quaternion().rotation_difference(head.bone.matrix_local.to_quaternion())
    points = seen()
    first = points if not frame else first
    out["frames"].append(
        dict(
            values={k.name: round(k.value, 4) for k in evaluated.key_blocks[1:]},
            hand=list(rig.pose.bones["rightHand"].head),
            turn=turn.angle,
            slide=max((a - b).length for a, b in zip(points, first)),
        )
    )
for bone in rig.pose.bones:
    bone.matrix_basis = Matrix()
json.dump(out, open(target, "w", encoding="utf-8"))
