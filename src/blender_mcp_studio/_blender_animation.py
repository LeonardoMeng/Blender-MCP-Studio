# SPDX-License-Identifier: MIT
"""Observe authored controls at the current frame, without playback or baking."""
import json
import os
import runpy

rig = runpy.run_path(os.path.join(os.path.dirname(__file__), "_blender_rig.py"))
identity = rig["identity"]


def curve(f):
    return dict(
        path=f.data_path,
        index=f.array_index,
        muted=f.mute,
        extrapolation=f.extrapolation,
        keys=[
            dict(
                frame=k.co[0],
                value=k.co[1],
                interpolation=k.interpolation,
                left=list(k.handle_left),
                right=list(k.handle_right),
            )
            for k in f.keyframe_points
        ],
        samples=[list(k.co) for k in f.sampled_points],
        modifiers=[m.type for m in f.modifiers],
    )


def action(a):
    result = dict(name=a.name, frames=list(a.frame_range), slots=[], channels=[])
    if hasattr(a, "layers") and not getattr(a, "is_action_legacy", False):
        result["layout"] = "layered"
        result["slots"] = [
            dict(handle=s.handle, identifier=s.identifier, target=s.target_id_type)
            for s in a.slots
        ]
        for i, layer in enumerate(a.layers):
            for j, strip in enumerate(layer.strips):
                for bag in getattr(strip, "channelbags", ()):
                    result["channels"].append(
                        dict(
                            layer=i,
                            layerName=layer.name,
                            strip=j,
                            slot=bag.slot_handle,
                            curves=[curve(f) for f in bag.fcurves],
                        )
                    )
    else:
        result["layout"] = "legacy"
        result["channels"].append(dict(slot=None, curves=[curve(f) for f in a.fcurves]))
    return result


def collect(scene):
    render = scene.render
    timeline = dict(
        start=scene.frame_start,
        end=scene.frame_end,
        current=scene.frame_current,
        subframe=scene.frame_subframe,
        fps=render.fps,
        fpsBase=render.fps_base,
        effectiveFps=render.fps / render.fps_base,
        markers=[dict(name=m.name, frame=m.frame) for m in scene.timeline_markers],
    )
    actions = {}
    owners = {}
    shapes = {}
    objects = {}
    seen = set()

    def binding(holder):
        a = holder.action
        if not a:
            return None
        aid = identity(a)
        if aid not in actions:
            actions[aid] = action(a)
        slot = getattr(holder, "action_slot", None)
        return dict(
            action=aid,
            slot=slot.handle if slot else None,
            slotState=(
                "bound"
                if slot
                else ("legacy" if actions[aid]["layout"] == "legacy" else "unresolved")
            ),
        )

    def strips(items, prefix):
        rows = []
        for i, s in enumerate(items):
            uid = f"{prefix}/{i}"
            rows.append(
                dict(
                    id=uid,
                    name=s.name,
                    type=s.type,
                    binding=binding(s),
                    start=s.frame_start,
                    end=s.frame_end,
                    sourceStart=s.action_frame_start,
                    sourceEnd=s.action_frame_end,
                    scale=s.scale,
                    repeat=s.repeat,
                    reverse=s.use_reverse,
                    blend=s.blend_type,
                    influence=s.influence,
                    blendIn=s.blend_in,
                    blendOut=s.blend_out,
                    extrapolation=s.extrapolation,
                    muted=s.mute,
                    animatedTime=s.use_animated_time,
                    stripTime=s.strip_time,
                    animatedInfluence=s.use_animated_influence,
                    curves=[curve(f) for f in s.fcurves],
                    children=strips(s.strips, uid) if s.type == "META" else [],
                )
            )
        return rows

    def observe(item, key=None):
        if not item:
            return None
        uid = key or identity(item)
        if item.as_pointer() in seen:
            return uid
        seen.add(item.as_pointer())
        anim = getattr(item, "animation_data", None)
        if anim:
            drivers = list(rig["drivers"](item))
            for d in drivers:
                d["owner"]["id"] = uid
            info = owners[uid] = dict(
                kind=item.id_type,
                name=item.name,
                active=binding(anim),
                useNla=anim.use_nla,
                activeBlend=anim.action_blend_type,
                activeInfluence=anim.action_influence,
                tracks=[],
                drivers=drivers,
            )
            for i, t in enumerate(anim.nla_tracks):
                tid = f"{uid}/track/{i}"
                info["tracks"].append(
                    dict(
                        id=tid,
                        name=t.name,
                        muted=t.mute,
                        solo=t.is_solo,
                        strips=strips(t.strips, tid),
                    )
                )
        if item.id_type == "NODETREE":
            for n in item.nodes:
                if getattr(n, "node_tree", None):
                    observe(n.node_tree)
        return uid

    observe(scene)
    for obj in scene.objects:
        oid = observe(obj)
        observe(obj.data)
        row = objects[oid] = dict(shapeKeys=None, bones=[], uvLayers=[], materials=[])
        if obj.type == "ARMATURE":
            row["bones"] = [
                dict(
                    id=oid + "/" + pb.name,
                    name=pb.name,
                    path=pb.path_from_id(),
                    customProperties=list(pb.keys()),
                    constraints=[
                        dict(
                            type=c.type,
                            name=c.name,
                            target=rig["reference"](getattr(c, "target", None)),
                            bone=getattr(c, "subtarget", ""),
                        )
                        for c in pb.constraints
                    ],
                )
                for pb in obj.pose.bones
            ]
        if obj.type == "MESH":
            row["uvLayers"] = [uv.name for uv in obj.data.uv_layers]
        keys = getattr(obj.data, "shape_keys", None)
        if keys:
            kid = observe(keys)
            row["shapeKeys"] = kid
            if kid not in shapes:
                shapes[kid] = dict(
                    relative=keys.use_relative,
                    basis=keys.reference_key.name if keys.reference_key else None,
                    evalTime=keys.eval_time,
                    blocks=[
                        dict(
                            name=k.name,
                            path=k.path_from_id("value"),
                            relativeTo=k.relative_key.name if k.relative_key else None,
                            minimum=k.slider_min,
                            maximum=k.slider_max,
                            value=k.value,
                            frame=k.frame,
                            muted=k.mute,
                            vertexGroup=k.vertex_group,
                        )
                        for k in keys.key_blocks
                    ],
                )
        for i, slot in enumerate(obj.material_slots):
            mat = slot.material
            if mat:
                mid = observe(mat)
                tree = observe(mat.node_tree, mid + "/tree")
                row["materials"].append(dict(slot=i, material=mid, tree=tree))
    return dict(
        timeline=timeline,
        objects=objects,
        actions=actions,
        owners=owners,
        shapeKeys=shapes,
        verification="definitions_only",
    )


def active(session_id):
    import bpy

    data = json.loads(rig["structure"]["active"](session_id))
    data["animation"] = collect(bpy.context.scene)
    return json.dumps(data, allow_nan=False)
