# SPDX-License-Identifier: MIT
"""Fixed worker: place a generated base body in a new file, or measure an existing one."""

import json
import math
import sys

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree


# What touches the floor on an animal
PAWS = {
    "leftFront": ("leftHand", "leftFingers"), "rightFront": ("rightHand", "rightFingers"),
    "leftHind": ("leftFoot", "leftToes"), "rightHind": ("rightFoot", "rightToes"),
}  # fmt: skip


def activate(obj):
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)


def one(items, what):
    items = list(items)
    if len(items) != 1:
        raise RuntimeError(f"Expected one {what}, found {len(items)}")
    return items[0]


def character():
    """Rig and body mesh of the open character file."""
    scene = bpy.context.scene
    body = one((o for o in scene.objects if o.get("studio_role") == "body"), "studio body")
    rig = one((m.object for m in body.modifiers if m.type == "ARMATURE" and m.object), "body rig")
    return rig, body


def linear(text):
    """Hex color as Blender's scene linear RGBA."""
    out = []
    for i in (1, 3, 5):
        v = int(text[i : i + 2], 16) / 255
        out.append(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return (*out, 1)


def kind_of(standard):
    """male, female, chibi, cat or dog, from the standard the body was made with."""
    standard = standard or ""
    return "chibi" if standard.startswith("studio-chibi") else standard.split("/")[-1].split("@")[0]


def is_animal(body):
    return kind_of(body.get("studio_standard")) in ("cat", "dog")


def crown(rig, points):
    """Height of the top of the skull. The tail of an animal may be higher."""
    return rig.get("studio_crown") or max(p.z for p in points)


def head_size(rig, points):
    """Head height from chin to crown. The head joint of a person sits 5% of it above the chin."""
    if rig.get("studio_head"):
        return rig["studio_head"]
    joint = (rig.matrix_world @ rig.data.bones["head"].head_local).z
    return (max(p.z for p in points) - joint) / 0.95


def assign(owner, action):
    """Play an action on an object or on shape keys."""
    data = owner.animation_data or owner.animation_data_create()
    data.action = action
    if action and not data.action_slot and action.slots:
        data.action_slot = action.slots[0]


def curves(action):
    return [c for layer in action.layers for s in layer.strips for bag in s.channelbags for c in bag.fcurves]


def repeat(action):
    """Keep a loop going after its last frame, so loops of different length can run together."""
    for curve in curves(action):
        if not any(m.type == "CYCLES" for m in curve.modifiers):
            curve.modifiers.new("CYCLES")


def mount(rig, collection, name, bone, location, normal, size):
    """An empty that follows one bone. Expects the rest pose."""
    empty = bpy.data.objects.new("MOUNT_" + name, None)
    empty.empty_display_type = "ARROWS"
    empty.empty_display_size = size
    collection.objects.link(empty)
    empty.parent, empty.parent_type, empty.parent_bone = rig, "BONE", bone
    # Local Z leaves the surface and local Y stays as close to up as possible.
    turn = Vector(normal).to_track_quat("Z", "Y").to_matrix().to_4x4()
    bpy.context.view_layer.update()
    empty.matrix_world = Matrix.Translation(location) @ turn
    empty["studio_mount"] = name


def place(data):
    """Create armature, skinned mesh and mounts from plain generated data."""
    collection = bpy.data.collections.new("StudioBody")
    bpy.context.scene.collection.children.link(collection)
    armature = bpy.data.armatures.new("BodyRig")
    rig = bpy.data.objects.new("BodyRig", armature)
    collection.objects.link(rig)
    activate(rig)
    bpy.ops.object.mode_set(mode="EDIT")
    for spec in data["bones"]:
        bone = armature.edit_bones.new(spec["name"])
        bone.head, bone.tail = spec["head"], spec["tail"]
        bone.use_deform = spec["deform"]
        # Arms and hands keep Z up, the rest keeps Z forward, so both sides match.
        flat = abs(bone.vector.normalized().x) > 0.5
        bone.align_roll(Vector((0, 0, 1)) if flat else Vector((0, -1, 0.001)))
        if spec["parent"]:
            bone.parent = armature.edit_bones[spec["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")

    mesh = bpy.data.meshes.new("Body")
    mesh.from_pydata(data["points"], [], data["faces"])
    layer = mesh.uv_layers.new(name="UVMap")
    for face, corners in zip(mesh.polygons, data["uv"]):
        for index, uv in zip(face.loop_indices, corners):
            layer.data[index].uv = uv
    for name, text in zip(data["materials"], data["colors"].values()):
        color = linear(text)
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material.diffuse_color = color
        shader = next(
            n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"
        )
        shader.inputs["Base Color"].default_value = color
        shader.inputs["Roughness"].default_value = 0.7
        mesh.materials.append(material)
    for face, index in zip(mesh.polygons, data["material"]):
        face.material_index, face.use_smooth = index, True
    if mesh.validate(verbose=False):
        raise RuntimeError("Generated mesh is invalid")
    body = bpy.data.objects.new("Body", mesh)
    collection.objects.link(body)
    groups = {
        b["name"]: body.vertex_groups.new(name=b["name"])
        for b in data["bones"]
        if b["deform"]
    }
    for index, row in enumerate(data["weights"]):
        for name, value in row.items():
            groups[name].add([index], value, "REPLACE")
    body.parent = rig
    modifier = body.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    for name, spec in data["mounts"].items():
        size = 0.04 * data["parameters"]["height"]
        mount(rig, collection, name, spec["bone"], spec["location"], spec["normal"], size)
    body["studio_role"] = "body"
    body["studio_standard"] = data["standard"]
    body["studio_parameters"] = json.dumps(data["parameters"])
    if not data.get("visible", True):
        hide(body)
    bpy.context.view_layer.update()
    return rig, body


def shape(obj, graph):
    """Evaluated world positions and polygons, with the object's own modifiers."""
    result = obj.evaluated_get(graph)
    mesh = result.to_mesh()
    points = [result.matrix_world @ v.co for v in mesh.vertices]
    faces = [tuple(f.vertices) for f in mesh.polygons]
    result.to_mesh_clear()
    return points, faces


def area(points, face):
    total = Vector()
    a = points[face[0]]
    for b, c in zip(face[1:], face[2:]):
        total += (points[b] - a).cross(points[c] - a)
    return total.length / 2


def volume(points, faces):
    return sum(
        points[f[0]].dot(points[b].cross(points[c])) / 6
        for f in faces
        for b, c in zip(f[1:], f[2:])
    )


def crossings(points, faces):
    tree = BVHTree.FromPolygons(points, faces)
    found = set()
    for a, b in tree.overlap(tree):
        if a < b and not set(faces[a]) & set(faces[b]):
            found.add((a, b))
    return found


def turned(rig, moves):
    """Turn bones about armature-space axes of the rest pose, carried by parents."""
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix()
    done = []
    for name, axis, degrees in moves:
        bone = rig.pose.bones.get(name)
        if not bone:
            continue
        rest = bone.bone.matrix_local.to_3x3()
        spin = Matrix.Rotation(math.radians(degrees), 3, axis)
        bone.matrix_basis = (rest.transposed() @ spin @ rest).to_4x4()
        done.append(name)
    bpy.context.view_layer.update()
    return done


def hide(body):
    """Keep a base body only for motions, contacts and weights. It stays in the scene, but not in pictures."""
    body.hide_render, body.display_type, body["studio_hidden"] = True, "WIRE", True


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def measure(request):
    scene = bpy.context.scene
    bodies = [
        o
        for o in scene.objects
        if o.type == "MESH"
        and (o.name == request["body"] if request["body"] else o.get("studio_role") == "body")
    ]  # fmt: skip
    if len(bodies) != 1:
        return dict(bodies=[o.name for o in bodies])
    body = bodies[0]
    rigs = [m.object for m in body.modifiers if m.type == "ARMATURE" and m.object]
    out = dict(
        bodies=[body.name],
        rigs=[r.name for r in rigs],
        standard=body.get("studio_standard"),
    )
    if len(rigs) == 1:
        rig = rigs[0]
        world = rig.matrix_world
        out["scales"] = [list(o.matrix_world.to_scale()) for o in (rig, body)]
        out["bones"] = [
            dict(
                name=b.name,
                parent=b.parent.name if b.parent else None,
                head=list(world @ b.head_local),
                tail=list(world @ b.tail_local),
                deform=b.use_deform,
            )
            for b in rig.data.bones
        ]
    mesh = body.data
    edges = {}
    for face in mesh.polygons:
        loop = list(face.vertices)
        for a, b in zip(loop, loop[1:] + loop[:1]):
            edges.setdefault((min(a, b), max(a, b)), []).append(a < b)
    used = {v for f in mesh.polygons for v in f.vertices}
    out["mesh"] = dict(
        vertices=len(mesh.vertices),
        faces=len(mesh.polygons),
        nonQuads=sum(len(f.vertices) != 4 for f in mesh.polygons),
        openEdges=sum(len(s) == 1 for s in edges.values()),
        badEdges=sum(len(s) > 2 or len(s) == 2 and s[0] == s[1] for s in edges.values()),
        loose=len(mesh.vertices) - len(used),
        loops=[list(f.vertices) for f in mesh.polygons] if request["loops"] else None,
    )  # fmt: skip
    if mesh.uv_layers.active:
        uv = [tuple(x.uv) for x in mesh.uv_layers.active.data]
        flat = 0
        for f in mesh.polygons:
            p = [uv[i] for i in f.loop_indices]
            flat += abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))) < 1e-12
        out["uv"] = dict(
            low=min(min(x) for x in uv), high=max(max(x) for x in uv), flat=flat
        )
    if len(rigs) != 1:
        return out

    deform = {b.name for b in rig.data.bones if b.use_deform}
    label = {g.index: g.name for g in body.vertex_groups}
    empty = wrong = crowded = cross = 0
    size = max(body.dimensions) or 1
    totals = []
    for v in mesh.vertices:
        row = [(label[g.group], g.weight) for g in v.groups if g.weight > 1e-4]
        row = [(n, w) for n, w in row if n in deform]
        total = sum(w for _, w in row)
        totals.append(total)
        empty += not row
        wrong += bool(row) and abs(total - 1) > 0.01
        crowded += len(row) > request["maxInfluences"]
        x = (body.matrix_world @ v.co).x / size
        side = "right" if x > 0.02 else "left" if x < -0.02 else None
        cross += bool(side) and any(n.startswith(side) and w > 0.02 for n, w in row)
    out["weights"] = dict(
        unweighted=empty, notNormalized=wrong, crowded=crowded, wrongSide=cross
    )

    # Rest first: every pose is compared with the same evaluated surface.
    rig.data.pose_position = "POSE"
    if rig.animation_data:
        rig.animation_data.action = None
    turned(rig, [])
    rest, faces = shape(body, bpy.context.evaluated_depsgraph_get())
    out["size"] = dict(
        low=[min(p[i] for p in rest) for i in range(3)],
        high=[max(p[i] for p in rest) for i in range(3)],
    )
    mirror = BVHTree.FromPolygons(rest, faces)
    gaps = [mirror.find_nearest(Vector((-p.x, p.y, p.z)))[3] or 0 for p in rest]
    out["meshAsymmetry"] = max(gaps)
    out["mounts"] = [
        dict(
            name=o.get("studio_mount") or o.name[6:],
            bone=o.parent_bone if o.parent == rig and o.parent_type == "BONE" else None,
            location=list(o.matrix_world.translation),
            gap=mirror.find_nearest(o.matrix_world.translation)[3],
        )
        for o in scene.objects
        if o.type == "EMPTY" and o.name.startswith("MOUNT_")
    ]
    pairs = {(min(a, b), max(a, b)) for f in faces for a, b in zip(f, f[1:] + f[:1])}
    pairs = [(a, b, (rest[a] - rest[b]).length) for a, b in pairs]
    pairs = [x for x in pairs if x[2] > 1e-7]
    areas = [area(rest, f) for f in faces]
    before, base = crossings(rest, faces), volume(rest, faces)
    out["poses"] = {}
    for name, moves in request["poses"].items():
        done = turned(rig, moves)
        points, _ = shape(body, bpy.context.evaluated_depsgraph_get())
        stretch = [(points[a] - points[b]).length / d for a, b, d in pairs]
        moved = sum((p - q).length > 1e-4 * size for p, q in zip(points, rest))
        new = crossings(points, faces) - before
        out["poses"][name] = dict(
            missingBones=sorted({m[0] for m in moves} - set(done)),
            movedVertices=moved,
            stretchP99=pct(stretch, 0.99),
            stretchMax=max(stretch),
            collapsedFaces=sum(area(points, f) < 0.1 * a for f, a in zip(faces, areas) if a) / len(faces),
            volume=volume(points, faces) / base if base else 0,
            crossingFaces=len({f for p in new for f in p}) / len(faces),
        )  # fmt: skip
    turned(rig, [])
    return out


def main():
    mode, source, target = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    if mode == "build":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.render.fps = 30
        rig, body = place(request)
        bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    else:
        with open(target, "w", encoding="utf-8") as stream:
            json.dump(measure(request), stream, allow_nan=False)


if __name__ == "__main__":
    main()
