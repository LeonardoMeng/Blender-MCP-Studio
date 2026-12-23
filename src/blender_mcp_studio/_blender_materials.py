# SPDX-License-Identifier: MIT
"""Material and file reference definitions only. Never open referenced paths."""

import hashlib
import json
import os
import runpy

shared = runpy.run_path(
    os.path.join(os.path.dirname(__file__), "_blender_modifiers.py")
)
identity = shared["identity"]
fields = shared["fields"]


def resource(item, kind, path, *, owner=None, packed=None, pattern=False):
    library = item.parent if kind == "library" else getattr(item, "library", None)
    return dict(
        kind=kind,
        id=owner or identity(item),
        name=item.name,
        raw=path,
        library=identity(library) if library else None,
        pattern=pattern,
        packed=packed is not None,
        packedSha256=(
            hashlib.sha256(packed.data).hexdigest()
            if packed is not None and packed.size <= 32 * 1024 * 1024
            else None
        ),
    )


def inventory():
    import bpy

    # File-wide, independent of reachability in the selected scene.
    for kind, items in (
        ("library", bpy.data.libraries),
        ("image", bpy.data.images),
        ("font", bpy.data.fonts),
        ("sound", bpy.data.sounds),
        ("vdb", bpy.data.volumes),
        ("cache", bpy.data.cache_files),
    ):
        for item in items:
            path = item.filepath
            if kind == "image" and item.source == "VIEWER":
                continue
            if kind == "font" and path == "<builtin>":
                continue
            packed = getattr(item, "packed_file", None)
            label = (
                "alembic" if kind == "cache" and path.lower().endswith(".abc") else kind
            )
            pattern = getattr(item, "is_sequence", False) or getattr(
                item, "source", ""
            ) in ("TILED", "SEQUENCE")
            yield resource(item, label, path, packed=packed, pattern=pattern)
    for obj in bpy.data.objects:
        for i, mod in enumerate(obj.modifiers):
            cache = getattr(mod, "point_cache", None)
            if cache and (cache.use_disk_cache or cache.use_external or cache.filepath):
                yield resource(
                    obj,
                    "pointCache",
                    cache.filepath,
                    owner=identity(obj) + "/cache/" + str(i),
                    pattern=True,
                )
            if mod.type == "MESH_CACHE":
                yield resource(
                    obj,
                    "meshCache",
                    mod.filepath,
                    owner=identity(obj) + "/meshCache/" + str(i),
                )


def collect(scene):
    mats = {}
    trees = {}
    objects = {}
    for obj in scene.objects:
        layers = getattr(obj.data, "uv_layers", ())
        row = objects[identity(obj)] = dict(
            slots=[],
            uvLayers=[dict(name=uv.name, render=uv.active_render) for uv in layers],
        )
        for index, slot in enumerate(obj.material_slots):
            mat = slot.material
            uid = identity(mat) if mat else None
            row["slots"].append(dict(index=index, link=slot.link, material=uid))
            if not mat or uid in mats:
                continue
            info = mats[uid] = fields(
                mat,
                "name diffuse_color metallic roughness surface_render_method use_backface_culling",
            )
            info["tree"] = None
            info["outputs"] = []
            anim = mat.animation_data
            info["driverHints"] = (
                [
                    dict(path=f.data_path, index=f.array_index, muted=f.mute)
                    for f in anim.drivers
                ]
                if anim
                else []
            )
            if mat.node_tree:
                info["tree"] = shared["group"](
                    mat.node_tree, trees, owner=uid, shader=True
                )
                info["outputs"] = [
                    n.name for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL"
                ]
    return dict(
        objects=objects,
        materials=mats,
        trees=trees,
        resources=list(inventory()),
        scope="file",
    )


def active(session_id):
    import bpy

    data = json.loads(shared["structure"]["active"](session_id))
    data["materials"] = collect(bpy.context.scene)
    return json.dumps(data, allow_nan=False)
