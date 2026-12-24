# SPDX-License-Identifier: MIT
"""Hands of a chibi in motion: calm wrists and arms, and what the visible hands pass through.

The other checks look at the base body. Its cuffs, skirt or bag are free shapes that it knows nothing about,
so a hand could leave a sleeve through its side without anyone noticing.
"""

import math

import bpy
from mathutils import Quaternion, Vector
from mathutils.bvhtree import BVHTree
import numpy as np

SIDES = dict(left=1, right=-1)
HAND = ("Hand", "Thumb", "Index", "Middle", "Ring", "Little")
WRIST = 10  # Degrees. The hand of a chibi is a short ball, which leaves the cuff sideways beyond this
HANG = 50  # Degrees below the T pose, at least, for characters without a picture that shows how their arms hang
ELBOW = 0.5  # Share of the bend that stays in a relaxed motion. The clips come from a stockier figure
TOUCH = 0.02  # Share of the faces of a hand that may meet another part


def swing(turn, axis):
    """The part of a turn that moves the axis, without the roll around it."""
    return axis.rotation_difference(turn @ axis)


def calm(frames, limit=WRIST):
    """Bend the wrists less. Fingers keep their pose in the hand."""
    out = []
    for frame in frames:
        turns = dict(frame["turns"])
        for side, x in SIDES.items():
            arm, hand = turns.get(side + "LowerArm"), turns.get(side + "Hand")
            if arm is None or hand is None:
                continue
            across = Vector((x, 0, 0))
            bent = arm.inverted() @ hand
            way = swing(bent, across)
            if way.angle <= math.radians(limit):
                continue
            goal = arm @ Quaternion(way.axis, math.radians(limit)) @ way.inverted() @ bent
            carry(turns, side, HAND, goal @ hand.inverted())
        out.append(frame | dict(turns=turns))
    return out


def carry(turns, side, names, extra):
    for name in turns:
        if name.startswith(side) and name[len(side) :].startswith(names):
            turns[name] = extra @ turns[name]


def loosen(frames):
    """Bend the elbows less, for motions with relaxed arms. Also tells the largest change in degrees."""
    out, most = [], 0
    for frame in frames:
        turns = dict(frame["turns"])
        for side, x in SIDES.items():
            upper, lower = turns.get(side + "UpperArm"), turns.get(side + "LowerArm")
            if upper is None or lower is None:
                continue
            way = swing(upper.inverted() @ lower, Vector((x, 0, 0)))
            less = Quaternion(way.axis, -way.angle * (1 - ELBOW))
            most = max(most, math.degrees(way.angle) * (1 - ELBOW))
            carry(turns, side, ("LowerArm", *HAND), upper @ less @ upper.inverted())
        out.append(frame | dict(turns=turns))
    return out, most


def drop(turns, side):
    """How far an arm hangs below the T pose, seen from the front."""
    across = Vector((SIDES[side], 0, 0))
    way = turns[side + "UpperArm"] @ across + turns[side + "LowerArm"] @ across
    return math.degrees(math.atan2(-way.z, way.x * SIDES[side]))


def lower(frames, side, degrees):
    """Bring one arm closer to the body in the whole motion. Its swing stays."""
    out = []
    for frame in frames:
        turns = dict(frame["turns"])
        extra = Quaternion((0, SIDES[side], 0), math.radians(degrees))
        carry(turns, side, ("UpperArm", "LowerArm", *HAND), extra)
        out.append(frame | dict(turns=turns))
    return out


def relax(poser, hands, frames, picture=None):
    """Let the arms hang on average as in the picture, unless the hands would enter clothes or hair.

    Without a picture, arms that hang lower than HANG already stay as they are.
    """
    (frames, straight), moved = loosen(frames), {}
    for side in SIDES:
        far = (picture or HANG) - sum(drop(f["turns"], side) for f in frames) / len(frames)
        if abs(far) < 2 or far < 0 and not picture:
            continue
        best = None
        for share in (1, 0.75, 0.5, 0.25, 0):
            tried = lower(frames, side, far * share)
            meets = 0
            for frame in tried[:: max(1, len(tried) // 8)]:
                poser.show(frame)
                meets = max(meets, sum(v for (s, _), v in hands.new().items() if s == side))
            if best is None or meets < best[0] - TOUCH:
                best = meets, tried, far * share
            if meets <= TOUCH:
                break
        frames, moved[side + "Arm"] = best[1], round(best[2])
    return frames, {k: v for k, v in moved.items() if v}, straight


def seen(obj, count, graph):
    """World places of the first points of a mesh, without the shell of its outline."""
    item = obj.evaluated_get(graph)
    mesh = item.to_mesh()
    flat = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", flat)
    item.to_mesh_clear()
    world = np.array(item.matrix_world)
    return flat.reshape(-1, 3)[:count] @ world[:3, :3].T + world[:3, 3]


class Hands:
    """Visible hands against everything else that is visible, compared with the rest pose."""

    def __init__(self, rig, body):
        import _blender_outer  # It imports the motions, and they import this module

        below = {s: {rig.data.bones[s + "Hand"].name, *(b.name for b in rig.data.bones[s + "Hand"].children_recursive)} for s in SIDES}
        self.items, self.hands = [], {s: [] for s in SIDES}
        for obj in [*_blender_outer.shaped(), *_blender_outer.outer(), body]:
            if obj.hide_render or not obj.data.polygons:
                continue
            mesh = obj.data
            mesh.calc_loop_triangles()
            faces = np.empty(len(mesh.loop_triangles) * 3, np.int32)
            mesh.loop_triangles.foreach_get("vertices", faces)
            faces = faces.reshape(-1, 3)
            held = _blender_outer.carrier(obj) if obj.get("studio_role") == "part" else None
            names = {g.index: g.name for g in obj.vertex_groups}
            owner = [held or (names[max(v.groups, key=lambda g: g.weight).group] if v.groups else "") for v in mesh.vertices]
            other = np.ones(len(faces), bool)
            for side, bones in below.items():
                mine = np.array([b in bones for b in owner])[faces]
                if obj.get("studio_role") != "part" and mine.all(1).any():  # A held item is no hand
                    self.hands[side].append((len(self.items), faces[mine.all(1)]))
                other &= ~mine.any(1)
            self.items.append((obj, len(mesh.vertices), faces[other], obj.get("studio_part") or "the body"))
        rig.data.pose_position = "REST"
        bpy.context.view_layer.update()
        self.known = self.find()
        rig.data.pose_position = "POSE"
        bpy.context.view_layer.update()

    def find(self):
        """Share of the faces of each hand that pass through each other part now."""
        if not any(self.hands.values()):
            return {}
        graph, out = bpy.context.evaluated_depsgraph_get(), {}
        spots = [seen(obj, count, graph) for obj, count, _, _ in self.items]
        for side, rows in self.hands.items():
            if not rows:
                continue
            points = np.concatenate([spots[i][faces].reshape(-1, 3) for i, faces in rows])
            low, high, total = points.min(0), points.max(0), len(points) // 3
            tree = BVHTree.FromPolygons(points.tolist(), np.arange(len(points)).reshape(-1, 3).tolist())
            own = {i for i, _ in rows}
            for index, (_, _, faces, name) in enumerate(self.items):
                if index in own or not len(faces):  # A hand grows out of its own mesh
                    continue
                corners = spots[index][faces]
                near = corners[((corners.max(1) >= low) & (corners.min(1) <= high)).all(1)].reshape(-1, 3)
                if len(near):
                    other = BVHTree.FromPolygons(near.tolist(), np.arange(len(near)).reshape(-1, 3).tolist())
                    hit = {a for a, _ in tree.overlap(other)}
                    if hit:
                        out[side, name] = len(hit) / total
        return out

    def new(self):
        """What the pose adds to the rest pose."""
        return {k: v - self.known.get(k, 0) for k, v in self.find().items() if v > self.known.get(k, 0)}

    def worst(self, frames):
        """The worst moment of each pair in the current motion."""
        out = {}
        for frame in frames if any(self.hands.values()) else ():
            bpy.context.scene.frame_set(frame)
            for (side, part), share in self.new().items():
                if share > max(TOUCH, out.get((side, part), dict(share=0))["share"]):
                    out[side, part] = dict(hand=side + "Hand", part=part, share=share, frame=frame, sleeve=self.sleeve(side, part))
        return sorted(out.values(), key=lambda r: -r["share"])

    def sleeve(self, side, part):
        """Whether a part covers the arm of this hand."""
        for obj, _, _, name in self.items:
            if name == part and obj.get("studio_role") == "made":
                names = {g.index: g.name for g in obj.vertex_groups}
                tops = [names[max(v.groups, key=lambda g: g.weight).group] for v in obj.data.vertices if v.groups]
                return sum(n in (side + "LowerArm", side + "Hand") for n in tops) * 4 > len(tops)
        return False
