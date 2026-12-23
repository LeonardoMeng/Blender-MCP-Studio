# SPDX-License-Identifier: MIT
"""Fixed worker: turn one downloaded asset into a .blend that keeps its source, or draw a model."""

import json
from pathlib import Path
import sys

import bpy

sys.path.append(str(Path(__file__).resolve().parent))
from _blender_motion import load  # noqa: E402
from _blender_outer import VIEWS, Studio, bounds, store  # noqa: E402

import numpy  # noqa: E402


def mark(item, request):
    """Blender's own asset fields, so the asset browser shows author and license."""
    source = request["source"]
    item.name = request["name"]
    item.asset_mark()
    data = item.asset_data
    data.author, data.license = source["author"], source["license"]
    data.copyright = f"{source['provider']}, {source['url']}"
    data.description = request["description"]
    for tag in request["tags"]:
        data.tags.new(tag, skip_if_exists=True)
    item["studio_source"] = json.dumps(source, ensure_ascii=False)


def model(request):
    added = load(request["file"])
    if not any(o.type == "MESH" and o.data.polygons for o in added):
        raise RuntimeError("The file has no mesh")
    collection = bpy.data.collections.new(request["name"])
    bpy.context.scene.collection.children.link(collection)
    for obj in added:
        for old in list(obj.users_collection):
            old.objects.unlink(obj)
        collection.objects.link(obj)
    mark(collection, request)
    bpy.context.view_layer.update()
    low, high = bounds()
    return dict(
        measuredMeters=[round(v, 3) for v in high - low],
        lowestPoint=[round(v, 3) for v in low],
        objects=sum(o.type == "MESH" for o in added),
        use="attach_parts with a model shape and file set to glb, or append the collection from blend",
    )


def texture(request):
    added = load(request["file"])
    material = next(m for o in added if o.type == "MESH" for m in o.data.materials if m)
    meshes = {o.data for o in added if o.type == "MESH"}
    for obj in added:
        bpy.data.objects.remove(obj)
    for mesh in meshes:
        bpy.data.meshes.remove(mesh)
    # A plane of the size that one repeat of the texture covers in reality.
    wide, deep = (request["size"] or (1, 1))[:2]
    mesh = bpy.data.meshes.new("Sample")
    x, y = wide / 2, deep / 2
    mesh.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
    layer = mesh.uv_layers.new(name="UVMap")
    for loop, spot in zip(layer.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = spot
    mesh.materials.append(material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Sample", mesh))
    mark(material, request)
    return dict(material=material.name, use="append the material from blend. One repeat covers sizeMeters")


def hdri(request):
    world = bpy.data.worlds.new(request["name"])
    world.use_nodes = True
    tree = world.node_tree
    background = next((n for n in tree.nodes if n.type == "BACKGROUND"), None)
    if not background:
        background = tree.nodes.new("ShaderNodeBackground")
        out = next((n for n in tree.nodes if n.type == "OUTPUT_WORLD"), None)
        out = out or tree.nodes.new("ShaderNodeOutputWorld")
        tree.links.new(background.outputs[0], out.inputs["Surface"])
    image = tree.nodes.new("ShaderNodeTexEnvironment")
    image.image = bpy.data.images.load(request["file"])
    image.image.name = request["name"]
    tree.links.new(image.outputs["Color"], background.inputs["Color"])
    bpy.context.scene.world = world
    mark(world, request)
    return dict(world=world.name, use="append the world from blend and set it on the scene")


def make(request, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    made = dict(model=model, texture=texture, hdri=hdri)[request["kind"]](request)
    bpy.ops.file.pack_all()
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    return made


def look(request, target):
    """Front, front left, left and back, as for characters."""
    low, high = bounds()
    size = high - low
    reach = size.length
    studio = Studio(target, 10 * reach)
    # Small props would otherwise fall in front of the near clipping distance.
    studio.data.clip_start = reach / 100
    views = [studio.shoot(studio.around((low + high) / 2, d), (360, 360), 1.05 * reach) for d in VIEWS]
    store(numpy.concatenate(views, axis=1), target)
    return dict(views=len(views))


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = (make if mode == "make" else look)(request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
