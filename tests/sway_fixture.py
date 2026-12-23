"""Look at a character that sways without using the plugin code, damage it, or export it."""

import json
import sys

import bpy

mode, target = sys.argv[sys.argv.index("--") + 1 :]
scene = bpy.context.scene
rig = bpy.data.objects["BodyRig"]
if mode == "glb":
    bpy.ops.export_scene.gltf(filepath=target, export_format="GLB")
    raise SystemExit
if mode == "unbind":
    obj = next(o for o in scene.objects if o.get("studio_hair") == "tails")
    obj.modifiers.clear()
    bpy.ops.wm.save_as_mainfile(filepath=target)
    raise SystemExit
if mode == "freeze":
    bag = rig.animation_data.action.layers[0].strips[0].channelbags[0]
    for curve in [c for c in bag.fcurves if "sway_" in c.data_path]:
        bag.fcurves.remove(curve)
    bpy.ops.wm.save_as_mainfile(filepath=target)
    raise SystemExit

things = [o for o in scene.objects if o.get("studio_role") in ("part", "garment")]
action, out = rig.animation_data.action, {}


def lowest(obj):
    """The lowest point relative to the bone that carries the thing."""
    bone = "head" if "hair" in obj.name else "hips"
    result = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = result.to_mesh()
    points = [result.matrix_world @ v.co for v in mesh.vertices]
    result.to_mesh_clear()
    place = (rig.matrix_world @ rig.pose.bones[bone].matrix).inverted()
    return [list(place @ p) for p in points[:: max(1, len(points) // 200)]]


first, last = (round(v) for v in action.frame_range)
frames = []
for frame in range(first, last + 1, 3):
    scene.frame_set(frame)
    frames.append({o.name: lowest(o) for o in things})
for obj in things:
    base = frames[0][obj.name]
    out[obj.name] = max(
        sum((a - b) ** 2 for a, b in zip(p, q)) ** 0.5 for row in frames for p, q in zip(row[obj.name], base)
    )
scene.frame_set(first)
ends = [{o.name: lowest(o) for o in things}]
scene.frame_set(last)
ends.append({o.name: lowest(o) for o in things})
seam = max(
    sum((a - b) ** 2 for a, b in zip(p, q)) ** 0.5 for n in ends[0] for p, q in zip(ends[0][n], ends[1][n])
)
json.dump(
    dict(
        action=action.name, moved=out, seam=seam, bones=[b.name for b in rig.data.bones if b.name.startswith("sway_")],
        curves=sum("sway_" in c.data_path for a in bpy.data.actions for c in a.layers[0].strips[0].channelbags[0].fcurves),
    ),
    open(target, "w", encoding="utf-8"),
)  # fmt: skip
