# SPDX-License-Identifier: MIT
"""Outfit plugin inside Blender: sew garments from body faces, and check that they bend with it."""

import json
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from _blender_body import head_size, linear, shape, turned

RIM = 0.002  # Hems are closed towards the skin, this far above it
SOLE = 0.006  # How far a shoe may reach below the bare foot
APART = 0.001  # Left and right shoe or trouser leg stay on their own side
REACH = 0.3  # Cloth farther away than this does not cover the skin
STEPS, FLARE, PLEAT = 6, 0.13, 0.03
HEM = 0.55  # Skirt length as a share of the thigh
POSES = {
    "arms_down": [("leftUpperArm", "Y", 65), ("rightUpperArm", "Y", -65)],
    "elbows_bent": [("leftLowerArm", "Z", -100), ("rightLowerArm", "Z", 100)],
    "squat": [
        (side + bone, "X", angle)
        for side in ("left", "right")
        for bone, angle in (("UpperLeg", -80), ("LowerLeg", 100), ("Foot", -20))
    ],
    "bow": [("spine", "X", 25), ("chest", "X", 20)],
}


def find():
    return [o for o in bpy.context.scene.objects if o.get("studio_role") == "garment"]


def bound(obj):
    return any(m.type == "ARMATURE" and m.object for m in obj.modifiers)


def works(_):
    """Whether every garment of the installation is still there and follows the skeleton."""
    found = {o["studio_garment"]: o for o in find()}
    wanted = {n for o in found.values() for n in json.loads(o["studio_outfit"])}
    return bool(found) and wanted == set(found) and all(bound(o) for o in found.values())


def weights(body):
    label = {g.index: g.name for g in body.vertex_groups}
    return [{label[g.group]: g.weight for g in v.groups if g.weight > 0} for v in body.data.vertices]


def sew(data, points, normals, skin, unit):
    """Offset shell with closed hems. Returns points, faces, weights and the skin vertex under each."""
    place, out, under = {}, [], []
    for key, away in data["away"].items():
        index = int(key)
        spot = points[index] + normals[index] * away * unit
        if any(n.endswith(("Leg", "Foot", "Toes")) and w > 0.5 for n, w in skin[index].items()):
            side = 1 if points[index].x > 0 else -1
            spot.x = side * max(side * spot.x, APART * unit)
        spot.z = max(spot.z, -SOLE * unit)
        place[index] = len(out)
        out.append(spot)
        under.append(index)
    faces = [[place[v] for v in loop] for loop in data["faces"]]
    edges = {(a, b) for f in faces for a, b in zip(f, f[1:] + f[:1])}
    hem = [(a, b) for a, b in edges if (b, a) not in edges]
    inner = {}
    for a in sorted({v for edge in hem for v in edge}):
        inner[a] = len(out)
        out.append(points[under[a]] + normals[under[a]] * RIM * unit)
        under.append(under[a])
    faces += [[b, a, inner[a], inner[b]] for a, b in hem]
    return out, faces, [skin[v] for v in under], under[: len(place)] + [-1] * len(inner)


def drape(data, rig, points, normals, skin, unit):
    """A pleated skirt: over the hips it follows the body, below it falls and widens."""
    waist, hips = data["skirt"]["waist"], data["skirt"]["hips"]
    bone = rig.data.bones["leftUpperLeg"]
    top, knee = bone.head_local.z, bone.tail_local.z
    rows = [[points[v] + normals[v] * 0.028 * unit for v in waist]]
    rows.append([points[v] + normals[v] * 0.05 * unit for v in hips])
    share = [[skin[v] for v in waist], [{"hips": 1.0} for _ in hips]]
    start = rows[1]
    middle = sum(start, Vector()) / len(start)
    floor = top + (knee - top) * HEM
    for step in range(1, STEPS + 1):
        t = step / STEPS
        ring, parts = [], []
        for index, spot in enumerate(start):
            out = Vector((spot.x - middle.x, spot.y - middle.y, 0)).normalized()
            ripple = PLEAT * t * (1 if index % 2 else -1)
            place = spot + out * (FLARE * t + ripple) * unit
            place.z = spot.z + (floor - spot.z) * t
            ring.append(place)
            leg, left = 0.6 * t, 0.5 + 0.5 * out.x
            parts.append({"hips": 1 - leg, "leftUpperLeg": leg * left, "rightUpperLeg": leg * (1 - left)})
        rows.append(ring)
        share.append(parts)
    count, faces = len(waist), []
    for r in range(len(rows) - 1):
        for i in range(count):
            j = (i + 1) % count
            faces.append([r * count + i, r * count + j, (r + 1) * count + j, (r + 1) * count + i])
    flat = [p for row in rows for p in row]
    # Wind the faces outwards, whichever way the ring runs.
    a, b, c, _ = (flat[v] for v in faces[0])
    if (b - a).cross(c - a).dot(a - middle) < 0:
        faces = [f[::-1] for f in faces]
    return flat, faces, [w for row in share for w in row], [-1] * len(flat)


def outwards(points, faces):
    out = [Vector() for _ in points]
    for face in faces:
        a, b, c = (points[v] for v in face[:3])
        turn = (b - a).cross(c - a)
        for v in face:
            out[v] += turn
    return [v.normalized() for v in out]


def install(rig, body, data, options):
    """Expects the rest pose. An outfit from an earlier installation is replaced."""
    for old in find():
        mesh, paints = old.data, [m for m in old.data.materials if m]
        bpy.data.objects.remove(old)
        bpy.data.meshes.remove(mesh)
        for paint in paints:
            if not paint.users:
                bpy.data.materials.remove(paint)
    points, faces = shape(body, bpy.context.evaluated_depsgraph_get())
    unit, skin = head_size(rig, points), weights(body)
    turn = body.matrix_world.to_3x3()
    normals = [(turn @ v.normal).normalized() for v in body.data.vertices]
    for name, piece in data.items():
        make = drape(piece, rig, points, normals, skin, unit) if "skirt" in piece else sew(piece, points, normals, skin, unit)
        spots, loops, share, under = make
        title = "Outfit_" + name
        mesh = bpy.data.meshes.new(title)
        mesh.from_pydata(spots, [], loops)
        if mesh.validate(verbose=False):
            raise RuntimeError("Generated garment is invalid")
        mesh.attributes.new("studio_skin", "INT", "POINT").data.foreach_set("value", under)
        paint = bpy.data.materials.new(title)
        paint.use_nodes = True
        paint.diffuse_color = linear(piece["color"])
        shader = next(n for n in paint.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = paint.diffuse_color
        shader.inputs["Roughness"].default_value = 0.85
        mesh.materials.append(paint)
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(50))
        obj = bpy.data.objects.new(title, mesh)
        body.users_collection[0].objects.link(obj)
        groups = {}
        for index, row in enumerate(share):
            for bone, weight in row.items():
                if bone not in groups:
                    groups[bone] = obj.vertex_groups.new(name=bone)
                groups[bone].add([index], weight, "REPLACE")
        obj.parent = rig
        obj.matrix_parent_inverse = rig.matrix_world.inverted()
        obj.modifiers.new("Armature", "ARMATURE").object = rig
        obj["studio_role"], obj["studio_garment"] = "garment", name
        obj["studio_outfit"] = json.dumps(sorted(data))


def measure(rig, body, _):
    """How much skin comes through the cloth, at rest and bent. Expects and leaves the rest pose."""
    found = {o["studio_garment"]: o for o in find()}
    wanted = {n for o in found.values() for n in json.loads(o["studio_outfit"])}
    out = dict(
        missing=sorted(wanted - set(found)) if found else ["all"],
        loose=sorted(n for n, o in found.items() if not bound(o)),
        pieces={},
    )
    plan, unit = {}, None
    for name, obj in found.items():
        mesh = obj.data
        table = mesh.attributes.get("studio_skin")
        if not table or len(table.data) != len(mesh.vertices):
            continue
        under = [d.value for d in table.data]
        rim = {v for f in mesh.polygons if any(under[v] < 0 for v in f.vertices) for v in f.vertices}
        # Hems touch the skin on purpose. Only what the cloth covers counts.
        inner = [(i, s) for i, s in enumerate(under) if s >= 0 and i not in rim]
        plan[name] = obj, inner
        out["pieces"][name] = {}
    for pose, moves in {"rest": [], **POSES}.items():
        turned(rig, moves)
        graph = bpy.context.evaluated_depsgraph_get()
        skin, loops = shape(body, graph)
        bare, facing = BVHTree.FromPolygons(skin, loops), outwards(skin, loops)
        unit = unit or head_size(rig, skin)
        for name, (obj, inner) in plan.items():
            points, faces = shape(obj, graph)
            row = dict(lowest=min(p.z for p in points) / unit)
            if inner:
                tree, through = BVHTree.FromPolygons(points, faces), 0
                for _, s in inner:
                    # Looking straight out of the skin, something has to be in the way.
                    start = skin[s] + facing[s] * 1e-3 * unit
                    through += not any(t.ray_cast(start, facing[s], REACH * unit)[0] for t in (tree, bare))
                row["through"] = through / len(inner)
                row["far"] = max((points[i] - skin[s]).length for i, s in inner) / unit
            out["pieces"][name][pose] = row
    turned(rig, [])
    return out
