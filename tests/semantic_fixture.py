"""Five visible digits on one mesh. Only three have weighted deform bones."""

import bpy
import sys

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
data = bpy.data.armatures.new("Rig")
arm = bpy.data.objects.new("Rig", data)
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
palm = data.edit_bones.new("palm")
palm.head = (0, 0, 0)
palm.tail = (0, 1, 0)
vertices = []
faces = []
for i in range(5):
    bone = data.edit_bones.new(f"digit/{i}")
    bone.head = (i, 1, 0)
    bone.tail = (i, 3, 0)
    bone.parent = palm
    bone.use_deform = i != 3
    vertices.extend(
        [(i - 0.3, 1, 0), (i + 0.3, 1, 0), (i + 0.3, 3, 0), (i - 0.3, 3, 0)]
    )
    faces.append(tuple(range(i * 4, i * 4 + 4)))
bpy.ops.object.mode_set(mode="OBJECT")
vertices.extend([(-0.5, 0, 0), (4.5, 0, 0), (4.5, 1, 0), (-0.5, 1, 0)])
faces.append((20, 21, 22, 23))
mesh = bpy.data.meshes.new("Hand")
mesh.from_pydata(vertices, [], faces)
hand = bpy.data.objects.new("Hand", mesh)
scene.collection.objects.link(hand)
hand.modifiers.new("skin", "ARMATURE").object = arm
for i in range(5):
    group = hand.vertex_groups.new(name=f"digit/{i}")
    if i != 4:
        group.add(list(faces[i]), 1.0, "REPLACE")
hand.vertex_groups.new(name="palm").add(list(faces[-1]), 1, "REPLACE")
bpy.ops.mesh.primitive_cube_add()
prop = bpy.context.object
prop.name = "Sword"
prop.parent = arm
prop.parent_type = "BONE"
prop.parent_bone = "palm"
prop.keyframe_insert("location", frame=1)
prop.location.x = 1
prop.keyframe_insert("location", frame=10)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
