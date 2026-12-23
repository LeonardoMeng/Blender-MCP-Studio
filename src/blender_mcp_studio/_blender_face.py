# SPDX-License-Identifier: MIT
"""Expression plugin inside Blender: lay the face on the head, measure it, animate it."""

import json
import math

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from _blender_body import assign, head_size, linear, repeat, shape, turned

# Head heights. The gap keeps straight moves between two expressions above the round skin.
GAP, LAYER = 0.007, 0.0025
LENGTH = 90  # Frames between two blinks


def find():
    found = [o for o in bpy.context.scene.objects if o.get("studio_role") == "face"]
    return found[0] if len(found) == 1 and found[0].type == "MESH" else None


def works(names):
    """Whether the character really has these expressions, whatever its label says."""
    face = find()
    keys = face and face.data.shape_keys
    return bool(keys and set(names) <= set(keys.key_blocks.keys()))


def install(rig, body, data, options):
    """Expects the rest pose. A face from an earlier installation is replaced."""
    old, playing = find(), None
    if old:
        keys = old.data.shape_keys
        playing = keys and keys.animation_data and keys.animation_data.action
        mesh, paints = old.data, [m for m in old.data.materials if m]
        bpy.data.objects.remove(old)
        bpy.data.meshes.remove(mesh)
        for paint in paints:  # Frees the names for the new ones
            if not paint.users:
                bpy.data.materials.remove(paint)
    points, faces = shape(body, bpy.context.evaluated_depsgraph_get())
    tree, unit = BVHTree.FromPolygons(points, faces), head_size(rig, points)
    chin = max(p.z for p in points) - unit

    def lay(outline):
        out = []
        for (x, z), level in zip(outline, data["lift"]):
            start = Vector((x * unit, -100 * unit, chin + z * unit))
            spot, normal, _, _ = tree.ray_cast(start, Vector((0, 1, 0)))
            if spot is None:
                raise RuntimeError("The face does not fit on this head")
            out.append(spot + normal * (GAP + LAYER * level) * unit)
        return out

    mesh = bpy.data.meshes.new("Face")
    mesh.from_pydata(lay(data["points"]), [], data["faces"])
    paints = dict(eyeWhite="#ffffff", pupil="#1a1416") | options
    for name in data["materials"]:
        item = bpy.data.materials.new("Face_" + name)
        item.use_nodes = True
        item.diffuse_color = linear(paints[name])
        shader = next(n for n in item.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = item.diffuse_color
        shader.inputs["Roughness"].default_value = 0.6
        mesh.materials.append(item)
    for face, index in zip(mesh.polygons, data["material"]):
        face.material_index = index
    obj = bpy.data.objects.new("Face", mesh)
    body.users_collection[0].objects.link(obj)
    obj.shape_key_add(name="Basis")
    for name, outline in data["keys"].items():
        key = obj.shape_key_add(name=name)
        for point, spot in zip(key.data, lay(outline)):
            point.co = spot
        key.value = 0
    obj.vertex_groups.new(name="head").add(range(len(mesh.vertices)), 1, "REPLACE")
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    obj.modifiers.new("Armature", "ARMATURE").object = rig
    obj["studio_role"] = "face"
    obj["studio_eyes"] = json.dumps(data["eyes"])
    if playing:
        assign(mesh.shape_keys, playing)


class Still:
    """Set expressions by hand for a while, then give the face back to its motion."""

    def __init__(self, face):
        self.keys = face.data.shape_keys

    def __enter__(self):
        data = self.keys.animation_data
        self.action = data.action if data else None
        assign(self.keys, None)
        self.values = {k.name: k.value for k in self.keys.key_blocks}
        return self.show

    def show(self, name=None, value=1):
        for key in self.keys.key_blocks:
            key.value = value if key.name == name else 0
        bpy.context.view_layer.update()

    def __exit__(self, *_):
        for key in self.keys.key_blocks:
            key.value = self.values[key.name]
        assign(self.keys, self.action)


def measure(rig, body, names):
    """Expects the rest pose without an action, and leaves it like that."""
    face = find()
    if not works(names):
        have = face.data.shape_keys.key_blocks.keys() if face and face.data.shape_keys else []
        return dict(face=bool(face), missing=sorted(set(names) - set(have)))
    look = lambda obj: shape(obj, bpy.context.evaluated_depsgraph_get())  # noqa: E731
    skin, faces = look(body)
    tree, unit, eyes = BVHTree.FromPolygons(skin, faces), head_size(rig, skin), json.loads(face["studio_eyes"])

    def gaps(points):
        out = []
        for p in points:
            spot, normal, _, _ = tree.find_nearest(p)
            out.append((p - spot).dot(normal) / unit)
        return [min(out), max(out)]

    def opening(points, side):
        rows = [p.z for p in points[slice(*eyes[side])]]
        return max(rows) - min(rows)

    out = dict(face=True, missing=[], keys={})
    with Still(face) as show:
        show()
        rest, _ = look(face)
        out["gap"] = gaps(rest)
        for name in names:
            show(name, 0.5)
            half = gaps(look(face)[0])
            show(name)
            points, _ = look(face)
            full = gaps(points)
            moved = [(p - q).length / unit for p, q in zip(points, rest)]
            out["keys"][name] = dict(
                moved=max(moved),
                eyes={s: opening(points, s) / opening(rest, s) for s in eyes},
                gap=[min(half[0], full[0]), max(half[1], full[1])],
            )
        show()
        turned(rig, [("head", "Z", 30)])
        bone = rig.matrix_world @ rig.pose.bones["head"].matrix
        home = rig.matrix_world @ rig.data.bones["head"].matrix_local
        carried = bone @ home.inverted()
        out["drift"] = max((carried @ p - q).length for p, q in zip(rest, look(face)[0])) / unit
        turned(rig, [])
    return out


def animate(rig, motions, fps):
    """Write face motions next to the body motion. The first one becomes active.

    motions maps a name to the held expression and how far that already closes the eyes.
    """
    scene, keys = bpy.context.scene, find().data.shape_keys
    walking = rig.animation_data.action if rig.animation_data else None
    count = LENGTH
    if walking:
        # Whole body loops, so that body and face start again together.
        step = max(1, round(walking.frame_range[1] - walking.frame_range[0]))
        if json.loads(walking.get("studio_play", "{}")).get("once"):  # The body stays in its last pose while the face goes on
            count = max(LENGTH, step)
        else:
            count = step * math.ceil(LENGTH / step)
            repeat(walking)
    out = {}
    for name, spec in motions.items():
        old = bpy.data.actions.get(name)
        if old:
            bpy.data.actions.remove(old)
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        assign(keys, action)
        # Every expression is keyed, so nothing is left over from the motion shown before.
        for key in keys.key_blocks[1:]:
            key.value = float(key.name == spec["hold"])
            key.keyframe_insert("value", frame=0)
            key.keyframe_insert("value", frame=count)
        if spec["blink"]:
            key, middle = keys.key_blocks["blink"], count // 2
            for frame, value in ((-4, 0), (-1, 1), (1, 1), (5, 0)):
                key.value = value * (1 - spec["close"])
                key.keyframe_insert("value", frame=middle + frame)
        repeat(action)
        action.use_frame_range, action.use_cyclic = True, True
        action.frame_start, action.frame_end = 0, count
        out[name] = dict(face=True, frames=count, seconds=count / fps, expression=spec["hold"])
    assign(keys, bpy.data.actions[next(iter(motions))])
    scene.frame_start, scene.frame_end = 0, count - 1
    scene.frame_set(0)
    return out


def playing():
    face = find()
    data = face and face.data.shape_keys and face.data.shape_keys.animation_data
    return data.action.name if data and data.action else None
