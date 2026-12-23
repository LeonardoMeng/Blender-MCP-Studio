"""Disposable D12 and D14 samples, never bake."""

import bpy
import math
import runpy
import sys

worker, output = sys.argv[-2:]
scene = bpy.context.scene
scene.name = "制作"


def mesh(name, collection=None):
    obj = bpy.data.objects.new(name, bpy.data.objects["Cube"].data.copy())
    (collection or scene.collection).objects.link(obj)
    return obj


scope = bpy.data.collections.new("碰撞范围")
scene.collection.children.link(scope)
body = mesh("碰撞代理", scope)
body.modifiers.new("碰撞", "COLLISION")
mesh("范围外").modifiers.new("碰撞", "COLLISION")


def skirt_mesh(name, offset):
    data = bpy.data.meshes.new(name)
    points = []
    faces = []
    for ring in range(3):
        radius = 1.2 + ring * 0.4 + offset
        for i in range(8):
            angle = math.tau * i / 8
            points.append(
                (radius * math.cos(angle), radius * math.sin(angle), 1 - ring)
            )
            if ring:
                a = 8 * ring + i
                b = 8 * ring + (i + 1) % 8
                faces.append((a, b, b - 8, a - 8))
    data.from_pydata(points, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


proxy = skirt_mesh("模拟裙", 0)
proxy.vertex_groups.new(name="腰部").add(list(range(8)), 1, "REPLACE")
cloth = proxy.modifiers.new("布料", "CLOTH")
cloth.settings.vertex_group_mass = "腰部"
cloth.settings.quality = 7
cloth.settings.mass = 0.4
cloth.collision_settings.collection = scope
cloth.collision_settings.use_self_collision = True
cloth.point_cache.frame_end = 81
skirt = skirt_mesh("外裙", 0.05)
surface = skirt.modifiers.new("跟随", "SURFACE_DEFORM")
surface.target = proxy
bpy.context.view_layer.objects.active = skirt
bpy.context.view_layer.update()
bpy.ops.object.surfacedeform_bind(modifier=surface.name)
assert surface.is_bound
for kind in [
    "MIRROR",
    "ARRAY",
    "SOLIDIFY",
    "SUBSURF",
    "BEVEL",
    "ARMATURE",
    "LATTICE",
    "CURVE",
    "SHRINKWRAP",
    "BOOLEAN",
]:
    m = skirt.modifiers.new(kind, kind)
    m.show_viewport = False
    if kind == "ARRAY":
        m.count = 4
    if kind == "BOOLEAN":
        m.object = body


def tree(name):
    t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for direction in ("INPUT", "OUTPUT"):
        t.interface.new_socket(
            name="几何", in_out=direction, socket_type="NodeSocketGeometry"
        )
    scale = t.interface.new_socket(
        name="尺寸", in_out="INPUT", socket_type="NodeSocketFloat"
    )
    scale.default_value = 1.5
    t.nodes.new("NodeGroupInput").name = "输入"
    t.nodes.new("NodeGroupOutput").name = "输出"
    return t, scale.identifier


inner, _ = tree("内层")
node = inner.nodes.new("GeometryNodeTransform")
inner.links.new(inner.nodes["输入"].outputs[0], node.inputs[0])
inner.links.new(inner.nodes["输入"].outputs[1], node.inputs["Scale"])
inner.links.new(node.outputs[0], inner.nodes["输出"].inputs[0])
outer, key = tree("生成器")
sub = outer.nodes.new("GeometryNodeGroup")
sub.node_tree = inner
outer.links.new(outer.nodes["输入"].outputs[0], sub.inputs[0])
outer.links.new(outer.nodes["输入"].outputs[1], sub.inputs[1])
outer.links.new(sub.outputs[0], outer.nodes["输出"].inputs[0])
for name, amount in [("甲", 2.0), ("乙", 0.0)]:
    mod = mesh(name).modifiers.new("参数化", "NODES")
    mod.node_group = outer
    if hasattr(mod, "properties"):
        getattr(mod.properties.inputs, key).value = amount
    else:
        mod[key] = amount
bpy.context.view_layer.update()
if output:
    bpy.ops.wm.save_as_mainfile(filepath=output)
else:
    active = runpy.run_path(worker)["active"]
    for line in sys.stdin:
        before = (
            cloth.point_cache.is_baked,
            cloth.point_cache.is_baking,
            scene.frame_current,
        )
        result = active("fixture")
        assert before == (
            cloth.point_cache.is_baked,
            cloth.point_cache.is_baking,
            scene.frame_current,
        )
        print("DATA=" + result, flush=True)
