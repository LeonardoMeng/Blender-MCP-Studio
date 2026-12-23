import bpy
import sys
from pathlib import Path

base = Path(sys.argv[-1]).parent
obj = bpy.data.objects["Cube"]
image = bpy.data.images.new("画布", 4, 4)
tex = base / "map.png"
image.save_render(str(tex))
node = obj.data.materials[0].node_tree.nodes.new("ShaderNodeTexImage")
node.image = bpy.data.images.load(str(tex))
node.image.filepath = "//map.png"
cache = obj.modifiers.new("缓存", "MESH_CACHE")
cache.show_viewport = False
cache.show_render = False
cache.filepath = "//sample.mdd"
(base / "sample.mdd").write_bytes(b"cache-v1")
asset = bpy.data.objects.new("链接", None)
for name in ("source.blend", "replacement.blend"):
    asset.location.x += 1
    bpy.data.libraries.write(str(base / name), {asset})
with bpy.data.libraries.load(str(base / "source.blend"), link=True) as (src, dst):
    dst.objects = ["链接"]
scene = bpy.context.scene
scene.collection.objects.link(dst.objects[0])
bpy.data.libraries[0].filepath = "//source.blend"
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1], relative_remap=False)
