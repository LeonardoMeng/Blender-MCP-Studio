"""Executed by test Blender only."""

import bpy
import json
import runpy
import sys

worker, output = sys.argv[-2:]
active = runpy.run_path(worker)["active"]
a = bpy.context.scene
a.name = "甲"
b = bpy.data.scenes.new("乙")
cube = bpy.data.objects["Cube"]
b.collection.objects.link(cube)
other = bpy.data.objects.new("独有", None)
b.collection.objects.link(other)
mat = bpy.data.materials.new("布料")
if not mat.node_tree:
    mat.use_nodes = True
tree = mat.node_tree
tree.nodes.new("ShaderNodeTexImage").image = bpy.data.images.new("图", 1, 1)
tree.nodes.new("ShaderNodeGroup").node_tree = bpy.data.node_groups.new(
    "组", "ShaderNodeTree"
)
cube.data.materials.clear()
cube.data.materials.append(mat)
clone = bpy.data.objects.new("副本", cube.data)
clone.parent = cube
clone.location.x = 4
clone.hide_render = True
extra = bpy.data.collections.new("附加")
a.collection.children.link(extra)
extra.objects.link(cube)
extra.objects.link(clone)
arm = bpy.data.objects.new("骨架", bpy.data.armatures.new("骨骼"))
a.collection.objects.link(arm)
arm.animation_data_create().action = bpy.data.actions.new("动作")
instance = bpy.data.objects.new("引用", None)
instance.instance_type = "COLLECTION"
instance.instance_collection = extra
a.collection.objects.link(instance)
second = a.view_layers.new("排除")
second.layer_collection.children["附加"].exclude = True
clone.hide_set(True, view_layer=a.view_layers[0])
for layer in a.view_layers:
    layer.update()
if output:
    bpy.ops.wm.save_as_mainfile(filepath=output)
else:
    for line in sys.stdin:
        name = line.strip()
        if name:
            bpy.context.window.scene = bpy.data.scenes[name]
        print("DATA=" + active("fixture"), flush=True)
