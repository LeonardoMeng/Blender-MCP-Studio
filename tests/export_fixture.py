"""Change a character file in ways that an export has to notice."""

import sys

import bpy

_, target = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.mesh.primitive_cube_add()
bpy.context.object.name = "Loose cube"
tree = bpy.data.materials["Outfit_top"].node_tree
shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
noise = tree.nodes.new("ShaderNodeTexNoise")
tree.links.new(noise.outputs[1], shader.inputs["Base Color"])
bpy.ops.wm.save_as_mainfile(filepath=target)
