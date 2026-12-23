# SPDX-License-Identifier: MIT
"""Fixed, scene-scoped rig observations. No expression execution or mode changes."""

import json
import os
import runpy

structure = runpy.run_path(
    os.path.join(os.path.dirname(__file__), "_blender_structure.py")
)
identity = structure["identity"]


def matrix(value):
    return [list(row) for row in value]


def reference(item):
    if not item:
        return None
    return dict(
        id=identity(item),
        name=item.name,
        kind=item.id_type,
        library=item.library.filepath if item.library else None,
    )


def drivers(item):
    anim = getattr(item, "animation_data", None)
    if not anim:
        return
    for curve in anim.drivers:
        driver = curve.driver
        variables = []
        for var in driver.variables:
            targets = []
            for t in var.targets:
                targets.append(
                    dict(
                        source=reference(t.id),
                        path=t.data_path,
                        bone=t.bone_target,
                        transform=t.transform_type,
                        space=t.transform_space,
                        context=getattr(t, "context_property", None),
                    )
                )
            variables.append(dict(name=var.name, type=var.type, targets=targets))
        yield dict(
            owner=reference(item),
            path=curve.data_path,
            index=curve.array_index,
            muted=curve.mute,
            type=driver.type,
            variables=variables,
            expression=driver.expression if driver.type == "SCRIPTED" else None,
            verification="unverified",
        )


def collect(scene):
    import bpy

    objects = list(scene.objects)
    members = {o.as_pointer() for o in bpy.context.view_layer.objects}
    bones = {}
    constraints = []
    attachments = []
    skins = []
    definitions = {}
    groups = {}
    armatures = {}
    for obj in objects:
        if obj.type != "ARMATURE":
            continue
        if obj.mode == "EDIT":
            raise ValueError("Armature in edit mode")
        owner = identity(obj)
        armatures[owner] = dict(
            data=identity(obj.data),
            position=obj.data.pose_position,
            collections=[c.name for c in obj.data.collections_all],
        )
        for bone in obj.data.bones:
            key = owner + "/" + bone.name
            pb = obj.pose.bones[bone.name]
            bones[key] = dict(
                owner=owner,
                name=bone.name,
                parent=owner + "/" + bone.parent.name if bone.parent else None,
                connected=bone.use_connect,
                deform=bone.use_deform,
                collections=[c.name for c in bone.collections],
                rest=matrix(bone.matrix_local),
                pose=matrix(pb.matrix) if obj.as_pointer() in members else None,
                customShape=reference(pb.custom_shape),
                controllerEvidence=["customShape"] if pb.custom_shape else [],
            )

    def target(obj, name="", role=None):
        key = identity(obj) + "/" + name if obj and name else None
        if key not in bones:
            key = None
        if key and role and role not in bones[key]["controllerEvidence"]:
            bones[key]["controllerEvidence"].append(role)
        return dict(object=reference(obj), subtarget=name, bone=key)

    def stack(owner, items):
        for index, c in enumerate(items):
            targets = []
            if hasattr(c, "target"):
                targets.append(
                    target(
                        c.target,
                        getattr(c, "subtarget", ""),
                        "ikTarget" if c.type == "IK" else None,
                    )
                )
            if c.type == "IK":
                targets.append(target(c.pole_target, c.pole_subtarget, "ikPole"))
            constraints.append(
                dict(
                    owner=owner,
                    index=index,
                    name=c.name,
                    type=c.type,
                    targets=targets,
                    ownerSpace=c.owner_space,
                    targetSpace=c.target_space,
                    influence=c.influence,
                    muted=c.mute,
                    enabled=c.enabled,
                    chainLength=getattr(c, "chain_count", None),
                )
            )

    for obj in objects:
        oid = identity(obj)
        stack(oid, obj.constraints)
        if oid in armatures:
            for pb in obj.pose.bones:
                stack(oid + "/" + pb.name, pb.constraints)
        if obj.parent:
            attachments.append(
                dict(
                    child=oid,
                    type=obj.parent_type,
                    parent=target(
                        obj.parent, obj.parent_bone if obj.parent_type == "BONE" else ""
                    ),
                )
            )
        for item in (obj, obj.data, getattr(obj.data, "shape_keys", None)):
            if item and item.as_pointer() not in definitions:
                definitions[item.as_pointer()] = list(drivers(item))
        if obj.type != "MESH":
            continue
        mods = [(i, m) for i, m in enumerate(obj.modifiers) if m.type == "ARMATURE"]
        if not mods:
            continue
        if obj.data.is_editmode:
            raise ValueError("Bound mesh in edit mode")
        weights = {g.name: [] for g in obj.vertex_groups}
        for v in obj.data.vertices:
            for group in v.groups:
                if group.weight > 0:
                    weights[obj.vertex_groups[group.group].name].append(
                        [v.index, group.weight]
                    )
        groups[oid] = dict(vertexCount=len(obj.data.vertices), weights=weights)
        for i, m in mods:
            rig = identity(m.object) if m.object else None
            mapping = {}
            if rig in armatures and m.use_vertex_groups:
                for name in weights:
                    key = rig + "/" + name
                    if key in bones and bones[key]["deform"]:
                        mapping[name] = key
            skins.append(
                dict(
                    mesh=oid,
                    index=i,
                    name=m.name,
                    armature=reference(m.object),
                    viewport=m.show_viewport,
                    render=m.show_render,
                    mask=m.vertex_group,
                    invertMask=m.invert_vertex_group,
                    vertexGroups=m.use_vertex_groups,
                    envelopes=m.use_bone_envelopes,
                    mapping=mapping,
                )
            )
    return dict(
        armatures=armatures,
        bones=bones,
        constraints=constraints,
        attachments=attachments,
        groups=groups,
        skins=skins,
        drivers=[d for values in definitions.values() for d in values],
        poseVerification="unverified",
        matrixSpace="ARMATURE",
    )


def active(session_id):
    import bpy

    data = json.loads(structure["active"](session_id))
    data["rig"] = collect(bpy.context.scene)
    return json.dumps(data, allow_nan=False)
