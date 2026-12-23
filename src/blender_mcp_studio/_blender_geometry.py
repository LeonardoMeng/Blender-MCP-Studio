# SPDX-License-Identifier: MIT
"""One mesh observation in Blender's current context. Never change the live scene."""

import json


def bounds(mesh, matrix=None):
    if not mesh.vertices:
        return None
    low = [float("inf")] * 3
    high = [-float("inf")] * 3
    for vertex in mesh.vertices:
        co = vertex.co if matrix is None else matrix @ vertex.co
        for axis, value in enumerate(co):
            low[axis] = min(low[axis], value)
            high[axis] = max(high[axis], value)
    return dict(min=low, max=high, size=[b - a for a, b in zip(low, high)])


def measure(mesh):
    return dict(
        vertices=len(mesh.vertices),
        edges=len(mesh.edges),
        faces=len(mesh.polygons),
        triangles=len(mesh.loop_triangles),
        localBounds=bounds(mesh),
        uvLayers=[uv.name for uv in mesh.uv_layers],
        colors=[
            dict(name=c.name, domain=c.domain, type=c.data_type)
            for c in mesh.color_attributes
        ],
    )


def regions(obj):
    """Faces per material slot, split into connected islands. Names carry no meaning here."""
    mesh = obj.data
    result = []
    for slot, item in enumerate(obj.material_slots):
        faces = [p for p in mesh.polygons if p.material_index == slot]
        parent = {v: v for p in faces for v in p.vertices}

        def find(v):
            while parent[v] != v:
                parent[v] = parent[parent[v]]
                v = parent[v]
            return v

        for p in faces:
            first = find(p.vertices[0])
            for v in p.vertices:
                parent[find(v)] = first
        islands = {}
        for p in faces:
            row = islands.setdefault(find(p.vertices[0]), [0, set()])
            row[0] += 1
            row[1].update(p.vertices)
        items = []
        for count, members in islands.values():
            points = [mesh.vertices[v].co for v in members]
            low = [min(c[a] for c in points) for a in range(3)]
            high = [max(c[a] for c in points) for a in range(3)]
            size = [b - a for a, b in zip(low, high)]
            items.append(dict(faces=count, bounds=dict(min=low, max=high, size=size)))
        items.sort(key=lambda i: (-i["faces"], i["bounds"]["min"]))
        result.append(
            dict(
                slot=slot,
                material=item.material.name if item.material else None,
                faces=len(faces),
                islandCount=len(items),
                islands=items[:64],
            )
        )
    return result


def rows(matrix):
    return [list(row) for row in matrix]


def collect(object_name, graph):
    import bpy

    ctx = bpy.context
    scene = ctx.scene
    layer = ctx.view_layer
    objects = [obj for obj in scene.objects if obj.name == object_name]
    if len(objects) != 1 or objects[0].type != "MESH":
        raise ValueError("Expected one scene mesh")
    obj = objects[0]
    if obj.mode != "OBJECT" or obj.data.is_editmode:
        raise ValueError("Mesh is being edited")
    if not any(o == obj for o in layer.objects):
        raise ValueError("Mesh excluded from layer")
    deps = ctx.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(deps)
    if not evaluated.is_evaluated or deps.mode != "VIEWPORT":
        raise ValueError("Viewport evaluation unavailable")
    uid = next(
        e["target"]
        for e in graph["edges"]
        if e["relation"] == "reachable"
        and graph["nodes"][e["target"]]["name"] == object_name
    )
    mesh_id = next(
        e["target"]
        for e in graph["edges"]
        if e["source"] == uid and e["relation"] == "data"
    )
    keys = obj.data.shape_keys
    source = measure(obj.data)
    source.update(
        meshId=mesh_id,
        basis=rows(obj.matrix_basis),
        parentInverse=rows(obj.matrix_parent_inverse),
        localMatrix=rows(
            obj.matrix_parent_inverse @ obj.matrix_basis
            if obj.parent
            else obj.matrix_basis
        ),
        vertexGroups=[g.name for g in obj.vertex_groups],
        shapeKeys=[k.name for k in keys.key_blocks] if keys else [],
        regions=regions(obj),
    )
    modifiers = [
        dict(
            index=i,
            name=m.name,
            type=m.type,
            viewport=m.show_viewport,
            render=m.show_render,
        )
        for i, m in enumerate(evaluated.modifiers)
    ]
    constraints = []
    for c in evaluated.constraints:
        target = getattr(c, "target", None)
        constraints.append(
            dict(
                name=c.name,
                type=c.type,
                muted=c.mute,
                influence=c.influence,
                target=(
                    dict(
                        name=target.name,
                        library=target.library.filepath if target.library else None,
                    )
                    if target
                    else None
                ),
            )
        )
    mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=deps)
    try:
        if mesh is None:
            raise ValueError("No evaluated mesh")
        result = measure(mesh)
        result.update(
            worldMatrix=rows(evaluated.matrix_world),
            worldBounds=bounds(mesh, evaluated.matrix_world),
        )
    finally:
        evaluated.to_mesh_clear()
    units = scene.unit_settings
    return dict(
        objectId=uid,
        source=source,
        evaluated=result,
        modifiers=modifiers,
        constraints=constraints,
        mode=deps.mode,
        unitSystem=units.system,
        metersPerUnit=units.scale_length if units.system != "NONE" else None,
        coordinates="Blender XYZ, Z up",
        vertexCorrespondence="unknown",
    )


def active(session_id, object_name):
    import os
    import runpy

    worker = runpy.run_path(
        os.path.join(os.path.dirname(__file__), "_blender_structure.py")
    )
    data = json.loads(worker["active"](session_id))
    data["geometry"] = collect(object_name, data["graph"])
    return json.dumps(data, allow_nan=False)
