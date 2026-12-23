"""A head whose two ears are separate face islands on its own mesh."""

import sys

import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
vertices, faces = [], []
for x, width in ((-1, 2), (-3, 1), (2, 1)):
    n = len(vertices)
    vertices.extend([(x, 0, 0), (x + width, 0, 0), (x + width, 0, 2), (x, 0, 2)])
    faces.append((n, n + 1, n + 2, n + 3))
mesh = bpy.data.meshes.new("Head")
mesh.from_pydata(vertices, [], faces)
for name in ("Skin", "EarBlue"):
    mesh.materials.append(bpy.data.materials.new(name))
for face in mesh.polygons[1:]:
    face.material_index = 1
bpy.context.scene.collection.objects.link(bpy.data.objects.new("Head", mesh))
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
