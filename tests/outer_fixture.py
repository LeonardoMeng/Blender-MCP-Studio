"""Independent look at a character with parts, or a small GLB made for the import test."""

import json
import sys

import bpy
from mathutils import Matrix, Vector

mode, target = sys.argv[sys.argv.index("--") + 1 :]
if mode == "glb":
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cone_add(radius1=1, depth=10, location=(0, 0, 5))
    bpy.ops.export_scene.gltf(filepath=target, export_format="GLB")
    raise SystemExit

scene = bpy.context.scene
if mode == "photo":  # A flat picture of the hair from the front, white around it
    import math

    body = next(o for o in scene.objects if o.get("studio_role") == "body")
    world = [body.matrix_world @ v.co for v in body.data.vertices]
    rig = bpy.data.objects["BodyRig"]
    joint, crown = rig.data.bones["head"].head_local.z, max(p.z for p in world)
    unit = (crown - joint) / 0.95
    chin = crown - unit
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    scene.collection.objects.link(camera)
    scene.camera, camera.data.type, camera.data.ortho_scale = camera, "ORTHO", 2 * unit
    camera.location, camera.rotation_euler = (0, -10, chin + 0.4 * unit), (math.pi / 2, 0, 0)
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = 600
    scene.view_settings.view_transform = "Standard"
    shading = scene.display.shading
    shading.light, shading.color_type = "FLAT", "MATERIAL"
    shading.background_type, shading.background_color = "VIEWPORT", (1, 1, 1)
    scene.render.filepath = target
    bpy.ops.render.render(write_still=True)
    row = lambda z: 300 - (z - camera.location.z) / unit * 300
    json.dump(dict(top=row(crown + 0.08 * unit), chin=row(chin)), open(target + ".json", "w"))
    raise SystemExit
rig = bpy.data.objects["BodyRig"]
parts = [o for o in scene.objects if o.get("studio_role") == "part"]


def center(obj):
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    return sum(points, Vector()) / len(points)


if rig.animation_data:
    rig.animation_data.action = None
for bone in rig.pose.bones:
    bone.matrix_basis = Matrix()
bpy.context.view_layer.update()
out = dict(rest={o.name: list(center(o)) for o in parts}, outward={}, followed={})
for obj in parts:
    # Volume is positive only when faces point outwards, also on the mirrored side.
    mesh = obj.data
    mesh.calc_loop_triangles()
    v = mesh.vertices
    out["outward"][obj.name] = sum(
        v[a].co.dot(v[b].co.cross(v[c].co)) for a, b, c in (t.vertices for t in mesh.loop_triangles)
    )
    bone = rig.pose.bones[obj.parent.parent_bone]
    before = bone.matrix.inverted() @ rig.matrix_world.inverted() @ center(obj)
    bone.matrix_basis = Matrix.Rotation(0.5, 4, "X")
    bpy.context.view_layer.update()
    moved = (center(obj) - Vector(out["rest"][obj.name])).length
    after = bone.matrix.inverted() @ rig.matrix_world.inverted() @ center(obj)
    out["followed"][obj.name] = [moved, (after - before).length]
    bone.matrix_basis = Matrix()
    bpy.context.view_layer.update()
out["mounts"] = {
    o["studio_mount"]: [o.parent_bone, *o.matrix_world.translation]
    for o in scene.objects
    if o.type == "EMPTY"
}
out["actions"] = [a.name for a in bpy.data.actions]
json.dump(out, open(target, "w", encoding="utf-8"))
