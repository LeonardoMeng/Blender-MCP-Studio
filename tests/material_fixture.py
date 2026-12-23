"""Create two independent shader instances and disposable file references."""

import bpy
from pathlib import Path
import runpy
import sys

worker, output = sys.argv[-2:]
scene = bpy.context.scene
scene.name = "材质"
cube = bpy.data.objects["Cube"]
cube.data.materials.clear()
cube.data.uv_layers.active.name = "布纹"
tree = bpy.data.node_groups.new("共享织物", "ShaderNodeTree")
tree.interface.new_socket(name="颜色", in_out="OUTPUT", socket_type="NodeSocketColor")
factor = tree.interface.new_socket(
    name="系数", in_out="INPUT", socket_type="NodeSocketFloat"
)
factor.default_value = 0.5
start = tree.nodes.new("NodeGroupInput")
end = tree.nodes.new("NodeGroupOutput")
uv = tree.nodes.new("ShaderNodeUVMap")
uv.uv_map = "布纹"
tex = tree.nodes.new("ShaderNodeTexImage")
img = bpy.data.images.new("内嵌", 4, 4)
import base64

png = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
img.source = "FILE"
img.pack(data=png, data_len=len(png))
tex.image = img
mix = tree.nodes.new("ShaderNodeMixRGB")
tree.links.new(uv.outputs[0], tex.inputs[0])
tree.links.new(tex.outputs[0], mix.inputs[1])
tree.links.new(start.outputs[0], mix.inputs[0])
tree.links.new(mix.outputs[0], end.inputs[0])
for name, weight in (("红", 0.25), ("蓝", 0.75)):
    mat = bpy.data.materials.new(name)
    if not mat.node_tree:
        mat.use_nodes = True
    cube.data.materials.append(mat)
    t = mat.node_tree
    instance = t.nodes.new("ShaderNodeGroup")
    instance.node_tree = tree
    instance.inputs[0].default_value = weight
    bsdf = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    t.links.new(instance.outputs[0], bsdf.inputs["Base Color"])
    f = bsdf.inputs["Roughness"].driver_add("default_value")
    f.mute = True
    f.driver.expression = "0.4"
bpy.context.view_layer.update()
if output:
    base = Path(output).parent
    for name in ("保留", "删除", "拒绝", "错误"):
        file = base / (name + ".png")
        bpy.data.images.new("临时" + name, 4, 4).save_render(str(file))
        external = bpy.data.images.load(str(file))
        external.filepath = "//" + file.name
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = external
    lib = base / "链接.blend"
    asset = bpy.data.objects.new("库对象", None)
    bpy.data.libraries.write(str(lib), {asset})
    with bpy.data.libraries.load(str(lib), link=True) as (src, dst):
        dst.objects = ["库对象"]
    scene.collection.objects.link(dst.objects[0])
    bpy.ops.wm.save_as_mainfile(filepath=output, relative_remap=False)
else:
    active = runpy.run_path(worker)["active"]
    for line in sys.stdin:
        print("DATA=" + active("fixture"), flush=True)
