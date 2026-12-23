# SPDX-License-Identifier: MIT
"""Fixed read-only collector for use inside Blender, without Studio imports."""

import hashlib
import json


def identity(item, owner=None):
    locator = [
        item.id_type,
        item.library.filepath if item.library else None,
        item.name,
        owner,
    ]
    return hashlib.sha256(json.dumps(locator).encode()).hexdigest()


def collect(scene):
    nodes = {}
    edges = []
    layers = []
    paths = []
    seen = {}
    root = scene.collection

    def edge(src, kind, dst, **fields):
        edges.append(dict(source=src, relation=kind, target=dst, **fields))

    def register(item):
        key = item.as_pointer()
        if key in seen:
            return seen[key]
        kind = item.id_type
        library = item.library
        owner = scene.name if item == root else None
        uid = identity(item, owner)
        if uid in nodes:
            raise ValueError("Ambiguous source locator")
        seen[key] = uid
        row = nodes[uid] = dict(kind=kind, name=item.name)
        if library:
            edge(uid, "library", register(library))
        if item.override_library and item.override_library.reference:
            edge(uid, "override", register(item.override_library.reference))
        if kind == "LIBRARY":
            row["path"] = item.filepath
        if kind == "OBJECT":
            row.update(
                objectType=item.type,
                localMatrix=[list(r) for r in item.matrix_local],
                viewportDisabled=item.hide_viewport,
                renderDisabled=item.hide_render,
            )
            if item.parent:
                edge(
                    uid,
                    "parent",
                    register(item.parent),
                    parentType=item.parent_type,
                    bone=item.parent_bone,
                )
            if item.data:
                edge(uid, "data", register(item.data))
            for i, slot in enumerate(item.material_slots):
                if slot.material:
                    edge(
                        uid, "material", register(slot.material), slot=i, link=slot.link
                    )
            if item.instance_type == "COLLECTION" and item.instance_collection:
                edge(uid, "instance", register(item.instance_collection))
            for mod in item.modifiers:
                group = getattr(mod, "node_group", None)
                if group:
                    edge(uid, "group", register(group))
        if kind == "COLLECTION":
            row.update(
                viewportDisabled=item.hide_viewport, renderDisabled=item.hide_render
            )
            for obj in item.objects:
                edge(uid, "member", register(obj))
            for child in item.children:
                edge(uid, "child", register(child))
        animation = getattr(item, "animation_data", None)
        if animation:
            if animation.action:
                edge(uid, "action", register(animation.action))
            for track in animation.nla_tracks:
                for strip in track.strips:
                    if strip.action:
                        edge(uid, "action", register(strip.action))
        tree = item if kind == "NODETREE" else getattr(item, "node_tree", None)
        if tree:
            for node in tree.nodes:
                for attr in ("image", "node_tree"):
                    ref = getattr(node, attr, None)
                    if ref:
                        edge(uid, attr, register(ref), node=node.name)
        return uid

    sid = register(scene)
    edge(sid, "root", register(root))
    for obj in scene.objects:
        edge(sid, "reachable", register(obj))
    for index, layer in enumerate(scene.view_layers):
        lid = f"{sid}/layer/{index}"
        nodes[lid] = dict(kind="VIEW_LAYER", name=layer.name, renderEnabled=layer.use)
        edge(sid, "layer", lid)
        layers.append(lid)
        members = {o.as_pointer() for o in layer.objects}
        for obj in scene.objects:
            present = obj.as_pointer() in members
            edge(
                lid,
                "visibility",
                register(obj),
                inLayer=present,
                hidden=obj.hide_get(view_layer=layer) if present else None,
                visible=obj.visible_get(view_layer=layer) if present else None,
            )

        def walk(branch, ancestors, excluded, hidden):
            collection = branch.collection
            path = ancestors + [register(collection)]
            excluded = excluded or branch.exclude
            hidden = hidden or branch.hide_viewport or collection.hide_viewport
            paths.append(
                dict(
                    layer=lid,
                    path=path,
                    exclude=branch.exclude,
                    excluded=excluded,
                    hidden=hidden,
                )
            )
            for child in branch.children:
                walk(child, path, excluded, hidden)

        walk(layer.layer_collection, [], False, False)
    return dict(sceneId=sid, nodes=nodes, edges=edges, layers=layers, paths=paths)


def active(session_id):
    """For a trusted host exposing a fixed, no-argument get_scene_structure tool."""
    import bpy

    scene = bpy.context.scene
    return json.dumps(
        dict(
            scene=scene.name,
            sessionId=session_id,
            saveState=(
                "unsaved"
                if not bpy.data.is_saved
                else "dirty" if bpy.data.is_dirty else "saved"
            ),
            projectPath=bpy.data.filepath or None,
            fps=scene.render.fps / scene.render.fps_base,
            unitScale=scene.unit_settings.scale_length,
            frame=scene.frame_current,
            subframe=scene.frame_subframe,
            version=bpy.app.version_string,
            viewLayer=bpy.context.view_layer.name,
            objectCount=len(scene.objects),
            graph=collect(scene),
        ),
        allow_nan=False,
    )
