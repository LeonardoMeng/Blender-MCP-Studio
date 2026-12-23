# SPDX-License-Identifier: MIT
"""Read existing stack, node and cache definitions. No evaluation or bake operators."""

import json
import os
import runpy

structure = runpy.run_path(
    os.path.join(os.path.dirname(__file__), "_blender_structure.py")
)
identity = structure["identity"]


def value(v):
    if v is None or isinstance(v, (str, float, int, bool)):
        return v
    if hasattr(v, "id_type"):
        return dict(id=identity(v), kind=v.id_type, name=v.name)
    if isinstance(v, set):
        return sorted(v)
    try:
        return [value(x) for x in v]
    except TypeError:
        return {"unavailable": True}


def fields(item, names):
    return {k: value(getattr(item, k)) for k in names.split() if hasattr(item, k)}


def socket(s):
    return fields(s, "identifier name type bl_idname default_value enabled hide_value")


def group(tree, groups, *, owner=None, shader=False):
    uid = owner or identity(tree)
    if uid in groups:
        return uid
    row = groups[uid] = dict(
        name=tree.name, type=tree.bl_idname, nodes={}, links=[], interface=[]
    )
    for entry in tree.interface.items_tree if tree.interface else ():
        if entry.item_type == "SOCKET":
            row["interface"].append(
                fields(
                    entry,
                    "identifier name in_out socket_type default_value min_value max_value",
                )
            )
    for n in tree.nodes:
        node = fields(n, "bl_idname label mute operation data_type mode")
        node["inputs"] = [socket(s) for s in n.inputs]
        node["outputs"] = [socket(s) for s in n.outputs]
        if shader:
            node.update(
                fields(
                    n,
                    "uv_map attribute_name interpolation projection extension is_active_output target image space vector_type blend_type",
                )
            )
        if getattr(n, "node_tree", None):
            node["group"] = group(n.node_tree, groups, shader=shader)
        row["nodes"][n.name] = node
    if shader:
        anim = tree.animation_data
        row["driverHints"] = (
            [
                dict(path=f.data_path, index=f.array_index, muted=f.mute)
                for f in anim.drivers
            ]
            if anim
            else []
        )
    for link in tree.links:
        row["links"].append(
            dict(
                source=[link.from_node.name, link.from_socket.identifier],
                target=[link.to_node.name, link.to_socket.identifier],
                muted=link.is_muted,
                valid=link.is_valid,
            )
        )
    return uid


def node_inputs(mod, interface):
    result = {}
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        inputs = mod.properties.inputs
        for entry in interface:
            if entry["in_out"] == "INPUT":
                key = entry["identifier"]
                result[key] = fields(
                    getattr(inputs, key, None), "value type attribute_name"
                )
        return result
    keys = set(mod.keys())
    for entry in interface:
        key = entry["identifier"]
        if entry["in_out"] != "INPUT":
            continue
        result[key] = {
            suffix or "value": value(mod[key + suffix])
            for suffix in ("", "_use_attribute", "_attribute_name")
            if key + suffix in keys
        }
    return result


def parameters(mod):
    # Read RNA properties only, never arbitrary object custom properties.
    result = {}
    for prop in mod.bl_rna.properties:
        key = prop.identifier
        if key in {
            "rna_type",
            "name",
            "type",
            "show_viewport",
            "show_render",
            "execution_time",
            "persistent_uid",
        }:
            continue
        if prop.type in {"BOOLEAN", "STRING", "INT", "FLOAT", "ENUM"}:
            if not prop.is_readonly:
                result[key] = value(getattr(mod, key))
        elif prop.type == "POINTER":
            ref = getattr(mod, key)
            if ref is None or hasattr(ref, "id_type"):
                result[key] = value(ref)
    return result


def cloth(obj, mod, colliders):
    settings = mod.settings
    collision = mod.collision_settings
    scope = collision.collection
    ids = {identity(o) for o in scope.all_objects} if scope else set(colliders)
    pin = settings.vertex_group_mass
    vg = obj.vertex_groups.get(pin) if pin else None
    count = None
    if vg and obj.type == "MESH" and not obj.data.is_editmode:
        count = sum(
            1
            for v in obj.data.vertices
            if any(g.group == vg.index and g.weight > 0 for g in v.groups)
        )
    return dict(
        pin=dict(name=pin, index=vg.index if vg else None, positiveVertices=count),
        settings=fields(
            settings,
            "quality mass air_damping time_scale tension_stiffness compression_stiffness shear_stiffness bending_stiffness pin_stiffness use_sewing_springs",
        ),
        collision=fields(
            collision,
            "collection use_collision use_self_collision distance_min self_distance_min collision_quality friction self_friction",
        ),
        colliderCandidates=sorted((ids & set(colliders)) - {identity(obj)}),
        cache=fields(
            mod.point_cache,
            "name frame_start frame_end frame_step is_baked is_baking is_outdated use_disk_cache use_external filepath",
        ),
    )


def collect(scene):
    groups = {}
    stacks = {}
    colliders = {
        identity(o): fields(
            o.collision, "use thickness_outer thickness_inner damping cloth_friction"
        )
        for o in scene.objects
        if any(m.type == "COLLISION" for m in o.modifiers)
    }
    for obj in scene.objects:
        stack = stacks[identity(obj)] = []
        for i, m in enumerate(obj.modifiers):
            row = dict(
                index=i,
                name=m.name,
                type=m.type,
                viewport=m.show_viewport,
                render=m.show_render,
                parameters=parameters(m),
            )
            if m.type in ("SURFACE_DEFORM", "MESH_DEFORM"):
                row["bound"] = m.is_bound
            if m.type == "NODES" and m.node_group:
                uid = group(m.node_group, groups)
                row.update(group=uid, inputs=node_inputs(m, groups[uid]["interface"]))
            if m.type == "CLOTH":
                row["cloth"] = cloth(obj, m, colliders)
            stack.append(row)
    return dict(stacks=stacks, groups=groups, colliders=colliders)


def active(session_id):
    import bpy

    data = json.loads(structure["active"](session_id))
    data["modifiers"] = collect(bpy.context.scene)
    return json.dumps(data, allow_nan=False)
