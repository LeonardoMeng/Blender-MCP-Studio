# SPDX-License-Identifier: MIT
"""Fixed worker: export a character, then load the file again and compare it with the original."""

import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.geometry import intersect_point_line
from mathutils.kdtree import KDTree

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_face  # noqa: E402
import _blender_sway  # noqa: E402
import swing  # noqa: E402
import vrm  # noqa: E402
from _blender_body import assign, character, curves, head_size, is_animal  # noqa: E402
from _blender_outer import OUTLINE  # noqa: E402

FRAMES = 5  # Moments compared in each motion
POINTS = 1200  # Points compared on each object
ABOVE = ("head", "chest", "spine", "leftUpperArm", "rightUpperArm")
BELOW = ("leftUpperLeg", "rightUpperLeg", "leftLowerLeg", "rightLowerLeg")
WAYS = dict(hair=ABOVE, tails=ABOVE, part=ABOVE + BELOW, tail=BELOW, skirt=BELOW)


def clips():
    """Actions of the skeleton and of the face. Others belong to neither."""
    body, face, other = [], [], []
    for action in bpy.data.actions:
        paths = [c.data_path for c in curves(action)]
        rows = body if any("pose.bones" in p for p in paths) else face if any("key_blocks" in p for p in paths) else other
        rows.append(action)
    return body, face, [a.name for a in other]


def still(rig, keys):
    """Rest pose and neutral face, without a motion."""
    for owner in (rig, keys):
        if owner and owner.animation_data:
            owner.animation_data.action = None
            while owner.animation_data.nla_tracks:
                owner.animation_data.nla_tracks.remove(owner.animation_data.nla_tracks[0])
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    for key in keys.key_blocks[1:] if keys else []:
        key.value = 0


def drawn(objects):
    """Turn outlines into faces of their own. Exporters take no modifiers besides the skeleton."""
    for obj in objects:
        shell = obj.modifiers.get(OUTLINE)
        if not shell:
            continue
        others = [m for m in obj.modifiers if m != shell and m.show_viewport]
        for item in others:
            item.show_viewport = False
        graph = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(graph), preserve_all_data_layers=True, depsgraph=graph)
        for item in others:
            item.show_viewport = True
        obj.modifiers.remove(shell)
        obj.data = mesh
    bpy.context.view_layer.update()


def points(objects):
    graph, out = bpy.context.evaluated_depsgraph_get(), {}
    for obj in objects:
        seen = obj.evaluated_get(graph)
        mesh = seen.to_mesh()
        used = sorted({v for p in mesh.polygons for v in p.vertices})
        out[obj.name] = [seen.matrix_world @ mesh.vertices[v].co for v in used]
        seen.to_mesh_clear()
    return out


def moments(rig, keys, moves, objects):
    """Points of every object at rest, in each expression and along each motion."""
    scene = bpy.context.scene
    still(rig, keys)
    scene.frame_set(0)
    yield "rest", points(objects)
    for key in keys.key_blocks[1:] if keys else []:
        key.value = 1
        bpy.context.view_layer.update()
        yield f"expression {key.name}", points(objects)
        key.value = 0
    for name, plays, frames in moves:
        action = bpy.data.actions.get(name)
        owner = rig if plays == "body" else keys
        if not action or not owner:
            yield f"motion {name}", None
            continue
        still(rig, keys)
        data = owner.animation_data or owner.animation_data_create()
        data.action = action
        kind = "OBJECT" if plays == "body" else "KEY"
        slots = [s for s in action.slots if s.target_id_type == kind]
        if slots:
            data.action_slot = slots[0]
        for frame in frames:
            scene.frame_set(frame)
            yield f"motion {name}", points(objects)
    still(rig, keys)


def distance(want, have):
    """The farthest that a point of the original is from the loaded file."""
    tree = KDTree(len(have))
    for i, p in enumerate(have):
        tree.insert(p, i)
    tree.balance()
    return max(tree.find(p)[2] for p in want[:: max(1, len(want) // POINTS)])


def look(material):
    """What has to survive of a material: plain values, and which inputs come from a picture."""
    shader = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not shader:
        return None
    out = {}
    for name in ("Base Color", "Metallic", "Roughness", "Alpha"):
        socket = shader.inputs[name]
        if not socket.is_linked:
            value = socket.default_value
            out[name] = [round(v, 3) for v in value[:3]] if name == "Base Color" else round(value, 3)
            continue
        waiting, seen = [socket.links[0].from_node], set()
        while waiting:
            node = waiting.pop()
            if node.name not in seen:
                seen.add(node.name)
                waiting += [link.from_node for i in node.inputs for link in i.links]
        nodes = shader.id_data.nodes
        out[name] = "image" if any(nodes[n].type == "TEX_IMAGE" for n in seen) else "nodes"
    return out


def looks(objects):
    found = {m.name: m for o in objects for m in o.data.materials if m}
    return {name: look(m) for name, m in sorted(found.items())}


def springs(rig, body):
    """Swinging chains with the colliders of the body around them. None of them touch at rest."""
    data = _blender_sway.stored(body)
    if not data:
        return []
    bones, place = rig.data.bones, rig.matrix_world
    points = [body.matrix_world @ v.co for v in body.data.vertices]
    unit = head_size(rig, points)
    names, mine = {g.index: g.name for g in body.vertex_groups}, {}
    for vertex, p in zip(body.data.vertices, points):
        if vertex.groups:
            top = max(vertex.groups, key=lambda g: g.weight)
            mine.setdefault(names[top.group], []).append(p)
    shapes = {}
    for name in ABOVE + BELOW:
        if name not in bones or name not in mine:
            continue
        a, b = (place @ getattr(bones[name], end) for end in ("head_local", "tail_local"))
        if name == "head":
            low, high = (Vector(f(p[i] for p in mine[name]) for i in range(3)) for f in (min, max))
            a = b = (low + high) / 2
            size = min(high - low) / 2
        else:
            size = sorted(away(p, a, b) for p in mine[name])[len(mine[name]) * 2 // 5]
        shapes[name] = (a, b, size)
    hit, out, parts = 0.02 * unit, [], {}
    for chain in data["chains"]:
        parts.setdefault(chain["part"], []).append(chain)
    for part, chains in parts.items():
        free = [place @ bones[b].tail_local for c in chains for b in c["bones"]]
        colliders = []
        for name in WAYS[chains[0]["kind"]]:
            if name not in shapes:
                continue
            a, b, size = shapes[name]
            size = min(size, min(away(p, a, b) for p in free) - hit)
            if size < 0.03 * unit:
                continue
            back = (place @ bones[name].matrix_local).inverted()
            row = {"bone": name, "from": list(back @ a), "radius": size}
            colliders.append(row if name == "head" else row | {"to": list(back @ b)})
        for chain in chains:
            kind = swing.KINDS[chain["kind"]]
            stiffer = swing.AMOUNT[data["options"]["amount"]][0]
            out.append(
                dict(
                    part=part, bones=chain["bones"], lengths=[bones[b].length for b in chain["bones"]],
                    stiff=[v * stiffer for v in kind["stiff"]], drag=kind["drag"], hit=hit, colliders=colliders,
                )
            )  # fmt: skip
    return out


def away(p, a, b):
    if (b - a).length < 1e-9:
        return (p - a).length
    spot, t = intersect_point_line(p, a, b)
    return (p - (a if t < 0 else b if t > 1 else spot)).length


def write(path, rig, keys, body, face, moving):
    """Every action goes on a track of its own: the exporter only finds actions that something plays."""
    for owner, actions in ((rig, body), (keys, face)):
        for action in actions if owner and moving else []:
            data = owner.animation_data or owner.animation_data_create()
            track = data.nla_tracks.new()
            track.name = action.name
            strip = track.strips.new(action.name, 0, action)
            if not strip.action_slot and action.slots:
                strip.action_slot = action.slots[0]
            track.mute = True
    for obj in bpy.context.view_layer.objects:
        obj.select_set(False)
    for obj in (rig, *(o for o in rig.children_recursive if not (o.type == "MESH" and o.hide_render))):
        obj.hide_set(False)
        obj.hide_viewport = obj.hide_select = False
        obj.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", use_selection=True, export_yup=True,
        export_animations=moving, export_animation_mode="ACTIONS", export_all_vertex_colors=False,
        export_cameras=False, export_lights=False, export_extras=False, export_apply=False,
    )  # fmt: skip


def export(request, target):
    rig, body = character()
    if request["format"] == "vrm" and is_animal(body):
        return dict(problem="VRM is for avatars with a human body. Export an animal as glb")
    scene, face = bpy.context.scene, _blender_face.find()
    keys = face.data.shape_keys if face else None
    moving = request["format"] == "glb"
    moves, faces, other = clips()
    fps = scene.render.fps / scene.render.fps_base
    rows = []
    for plays, actions in (("body", moves), ("face", faces)):
        for action in actions:
            first, last = (round(v) for v in action.frame_range)
            rows.append(
                dict(name=action.name, plays=plays, first=first, last=last, seconds=(last - first) / fps,
                     loop=action.use_cyclic)
            )  # fmt: skip
    checked = [
        (r["name"], r["plays"], [round(r["first"] + (r["last"] - r["first"]) * i / (FRAMES - 1)) for i in range(FRAMES)])
        for r in rows
    ] if moving else []  # fmt: skip
    objects = [o for o in rig.children_recursive if o.type == "MESH" and o.data.polygons and not o.hide_render]
    left = [o.name for o in scene.objects if o.type == "MESH" and o not in objects and o != body]
    if not any(m.type == "ARMATURE" for o in objects for m in o.modifiers):
        return dict(problem="Nothing visible bends with the skeleton, so there is nothing to animate")
    drawn(objects)
    # Meshes are named after their objects, which also tells them apart after loading.
    own = [o for o in objects if o.data.users == 1]
    for obj in own:
        obj.data.name = "studio export"
    for obj in own:
        obj.data.name = obj.name
    still(rig, keys)
    skin = points([body])[body.name]
    before = list(moments(rig, keys, checked, objects))
    materials = looks(objects)
    chains = springs(rig, body) if not moving else []
    sources = vrm.credits(
        request["packs"], body.get("studio_standard"),
        [dict(name=o["studio_part"], sources=json.loads(o.get("studio_source", "[]")))
         for o in objects if o.get("studio_role") == "part"],
        {a.name: json.loads(a["studio_source"]) for a in moves if a.get("studio_source")} if moving else {},
    )  # fmt: skip
    height = max(p.z for p in skin) - min(p.z for p in skin)
    made = Path(target).with_suffix(".glb")
    write(made, rig, keys, moves, faces, moving)
    tree, rest = vrm.unpack(made.read_bytes())
    vrm.label(tree, request["name"], sources)
    avatar = None if moving else vrm.convert(tree, request["name"], request["author"], sources, chains)
    made.write_bytes(vrm.pack(tree, rest))
    Path(target).write_bytes(made.read_bytes())
    counts = dict(
        triangles=sum(
            tree["accessors"][p["indices"]]["count"] // 3
            for n in tree["nodes"] if "mesh" in n for p in tree["meshes"][n["mesh"]]["primitives"]
        ),
        joints=max(len(s["joints"]) for s in tree["skins"]),
        images=len(tree.get("images", [])),
    )  # fmt: skip

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps, bpy.context.scene.render.fps_base = scene_rate(fps)
    bpy.ops.import_scene.gltf(filepath=str(made), disable_bone_shape=True)
    rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    # Blender may add a number to the object when it loads a mesh with expressions.
    known = {}
    for obj in bpy.context.scene.objects:
        name = next((n for n in (obj.name, obj.data.name) if n in before[0][1]), None) if obj.type == "MESH" else None
        if name:
            known[name] = obj
    keys = next((o.data.shape_keys for o in known.values() if o.data.shape_keys), None)
    after = moments(rig, keys, checked, list(known.values()))
    worst, lost = {}, sorted(set(before[0][1]) - set(known))
    found = {}
    for label, shown in after:
        found.setdefault(label, []).append(shown and {n: shown[o.name] for n, o in known.items()})
    for label, want in before:
        shown = found[label].pop(0) if found.get(label) else None
        if not shown:
            lost.append(label)
            continue
        for name in known:
            size = distance(want[name], shown[name]) / height
            if size >= worst.get(label, dict(size=-1))["size"]:
                worst[label] = dict(size=size, object=name)
    again = looks(known.values())
    return dict(
        motions=rows if moving else [], stays=[] if moving else [r["name"] for r in rows],
        expressions=[k.name for k in keys.key_blocks[1:]] if keys else [], sources=sources,
        height=height, lost=list(dict.fromkeys(lost)), worst=worst, leftOut=left, otherActions=other, avatar=avatar,
        materials=[dict(name=n, before=m, after=again.get(n)) for n, m in materials.items()], **counts,
    )  # fmt: skip


def scene_rate(fps):
    whole = max(1, round(fps))
    return whole, whole / fps


def main():
    _, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = export(request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
