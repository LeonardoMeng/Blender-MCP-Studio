# SPDX-License-Identifier: MIT
"""Sway plugin inside Blender: chains of bones in hair, tails and skirts, and their movement.

The movement is computed once and written into every body motion, so the character needs no
simulation afterwards, neither in Blender nor in a game.
"""

import heapq
import json
import math
import re

import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

import swing
from _blender_body import assign, character, crown, curves, head_size, repeat, shape
from _blender_outfit import STEPS

PREFIX = "sway_"
START = 0.3  # Hair hangs free from this height above the chin
HANGS = 0.12  # Hair has to reach this far below the chin
LONG, SLIM = 0.35, 1.6  # Attached parts have to be this long, and this much longer than wide
SPANS = dict(hair=0.35, tails=0.4, tail=0.3, part=0.3)  # Length of one bone
COUNTS = dict(hair=(2, 4), tails=(3, 6), tail=(3, 6), part=(2, 6))
BACK, SKIRT = 3, (16, 2)  # Chains across the back hair, chains around the skirt and bones in each
RING = 24  # Slices to find the middle line of an attached part


class Problem(ValueError):
    """Something the client can correct."""


def stored(body):
    return json.loads(body["studio_chains"]) if body.get("studio_chains") else None


def swaying():
    return [o for o in bpy.context.scene.objects if o.get("studio_sway")]


def bound(obj, rig):
    return any(m.type == "ARMATURE" and m.object == rig for m in obj.modifiers)


def motions():
    return [a for a in bpy.data.actions if any("pose.bones" in c.data_path for c in curves(a))]


def works(_):
    rig, body = character()
    data = stored(body)
    return bool(data) and all(b in rig.data.bones for c in data["chains"] for b in c["bones"]) and (
        {o.name for o in swaying() if bound(o, rig)} >= {c["object"] for c in data["chains"]}
    )


# Chains


class Chain:
    """Points in world space from root to tip, and which bones carry them without swing."""

    def __init__(self, label, kind, points, carry):
        self.label, self.kind, self.points, self.carry = label, kind, points, carry
        self.bones, self.room = [], swing.KINDS[kind]["room"]  # Way kept from the body


def bones_for(kind, length):
    low, high = COUNTS[kind]
    return min(high, max(low, round(length / SPANS[kind])))


def cut(path, count):
    """The path as this many straight pieces of the same length along it."""
    long = [0.0]
    for a, b in zip(path, path[1:]):
        long.append(long[-1] + (b - a).length)
    out, k = [], 0
    for step in range(count + 1):
        want = long[-1] * step / count
        while k < len(path) - 2 and long[k + 1] < want:
            k += 1
        out.append(path[k].lerp(path[k + 1], min(1, (want - long[k]) / max(1e-9, long[k + 1] - long[k]))))
    return out


def shares(chain, s, anchor):
    """Weights at a place along the chain, counted in bones. Joints are half and half."""
    if s <= 0:
        return {anchor: 1.0}
    u = s - 0.5
    low = math.floor(u)
    part = s / 0.5 if low < 0 else u - low
    part = part * part * (3 - 2 * part)
    if low >= len(chain.bones) - 1:
        return {chain.bones[-1]: 1.0}
    return {anchor if low < 0 else chain.bones[low]: 1 - part, chain.bones[low + 1]: part}


def blend(rows):
    out = {}
    for weight, row in rows:
        for bone, value in row.items():
            if weight * value > 1e-4:
                out[bone] = out.get(bone, 0) + weight * value
    # Games and exported files take four bones per point.
    out = dict(sorted(out.items(), key=lambda row: -row[1])[:4])
    total = sum(out.values())
    return {bone: value / total for bone, value in out.items()}


def nearest(points, spot, low=0, high=None):
    """Place along a chain that is closest to a spot, counted in bones."""
    best = None
    for i in range(low, len(points) - 1 if high is None else min(high, len(points) - 1)):
        way = points[i + 1] - points[i]
        t = (spot - points[i]).dot(way) / way.length_squared
        # Beyond both ends of the chain nothing is cut off, so that the root stays with the body.
        t = min(1.0, max(0.0 if i else -1.0, t))
        away = (points[i] + way * max(0.0, t) - spot).length_squared
        if best is None or away < best[0]:
            best = away, i + t
    return best[1]


def sheet(name, obj, lines, count, unit, chin, anchor, middle):
    """Chains side by side in hanging hair, all with their joints at the same heights.

    Every point follows the two chains next to it, so locks do not part where two chains meet.
    """
    turn = lambda p: math.degrees(math.atan2(p.x - middle.x, -(p.y - middle.y))) % 360  # noqa: E731
    if name == "right":
        turn = lambda p: math.degrees(math.atan2(-(p.x - middle.x), -(p.y - middle.y))) % 360  # noqa: E731
    low, high = (f(p.z for line in lines for p in line) for f in (min, max))
    top = min(chin + START * unit, high)
    size = bones_for("hair", (top - low) / unit)
    where = [turn(min(line, key=lambda p: abs(p.z - top))) for line in lines]
    first, last = min(where), max(where)
    spots = [first + (last - first) * (k + 0.5) / count for k in range(count)]
    wide = max(12.0, (last - first) / count)
    levels = [top + (low - top) * i / size for i in range(size + 1)]
    chains = []
    for k, spot in enumerate(spots):
        points = []
        for z in levels:
            total, place = 0.0, Vector()
            for line, at in zip(lines, where):
                pair = next(((a, b) for a, b in zip(line, line[1:]) if b.z <= z <= a.z), None)
                if pair is None:
                    continue  # This lock ends above
                a, b = pair
                here = a.lerp(b, (a.z - z) / max(1e-9, a.z - b.z))
                weight = math.exp(-(((at - spot) / wide) ** 2))
                total, place = total + weight, place + here * weight
            points.append(place / total if total else points[-1] + (points[-1] - points[-2]))
        chains.append(Chain(f"{name}_{k + 1}", "hair", points, [{anchor: 1.0}] * (size + 1)))

    def weigh(spot):
        s = (top - spot.z) / (top - low) * size
        at = turn(spot)
        k = 0 if count == 1 else min(count - 2, max(0, math.floor((at - spots[0]) / (spots[1] - spots[0]))))
        if count == 1:
            return shares(chains[0], s, anchor)
        t = min(1.0, max(0.0, (at - spots[k]) / (spots[k + 1] - spots[k])))
        return blend([(1 - t, shares(chains[k], s, anchor)), (t, shares(chains[k + 1], s, anchor))])

    return chains, weigh


def bundle(obj, lines, unit, anchor):
    """One chain per ponytail, along the mean of its locks."""
    groups = {}
    for line in lines:
        x = sum(p.x for p in line) / len(line) - obj.matrix_world.translation.x
        groups.setdefault(0 if abs(x) < 0.12 * unit else (1 if x > 0 else -1), []).append(line)
    chains = {}
    for side, rows in groups.items():
        longest = max(map(len, rows))
        path = [sum((r[i] for r in rows if i < len(r)), Vector()) / sum(i < len(r) for r in rows) for i in range(longest)]
        skip = next((i for i, p in enumerate(path) if (p - path[0]).length > 0.08 * unit), 0)  # The tied end
        path = path[skip:]
        length = sum((b - a).length for a, b in zip(path, path[1:])) / unit
        points = cut(path, bones_for("tails", length))
        name = {0: "tail", 1: "tail_L", -1: "tail_R"}[side]
        chains[side] = Chain(f"hair_{name}", "tails", points, [{anchor: 1.0}] * len(points))
        # Half as thick as its locks are apart, and a little of their own
        spread = [min((p - q).length for q in path) for line in rows for p in line[len(line) // 3 :]]
        chains[side].room = max(chains[side].room, sorted(spread)[len(spread) // 2] / unit + 0.05)

    def weigh(spot):
        side = 0 if 0 in chains else (1 if spot.x > obj.matrix_world.translation.x else -1)
        chain = chains.get(side) or next(iter(chains.values()))
        return shares(chain, nearest(chain.points, spot), anchor)

    return list(chains.values()), weigh


def spine(obj, unit):
    """Way of every vertex from the mount along the surface, and the middle line. Works for any mesh."""
    points = [obj.matrix_world @ v.co for v in obj.data.vertices]
    near = [[] for _ in points]
    for edge in obj.data.edges:
        a, b = edge.vertices
        size = (points[a] - points[b]).length
        near[a].append((b, size))
        near[b].append((a, size))
    home = obj.matrix_world.translation
    close = min((p - home).length for p in points)
    far = {i: 0.0 for i, p in enumerate(points) if (p - home).length < close + 0.06 * unit}
    queue = [(0.0, i) for i in far]
    while True:
        while queue:
            size, i = heapq.heappop(queue)
            if size > far[i]:
                continue
            for j, step in near[i]:
                if size + step < far.get(j, math.inf):
                    far[j] = size + step
                    heapq.heappush(queue, (far[j], j))
        loose = [i for i in range(len(points)) if i not in far]
        if not loose:
            break
        # Separate pieces, such as a ball at the end, go on from the closest point reached so far.
        known = list(far)
        tree = BVHTree.FromPolygons([points[i] for i in known], [(k, k, k) for k in range(len(known))], epsilon=0)
        best = None
        for i in loose:
            spot, _, k, away = tree.find_nearest(points[i])
            if spot is not None and (best is None or away < best[0]):
                best = away, i, known[k]
        if best is None:
            best = min(((points[i] - points[k]).length, i, k) for i in loose for k in known)
        away, i, k = best
        far[i] = far[k] + away
        queue = [(far[i], i)]
    end = max(far.values()) or 1e-9
    slices = [[] for _ in range(RING)]
    for i, size in far.items():
        slices[min(RING - 1, int(size / end * RING))].append(points[i])
    path = [sum(s, Vector()) / len(s) for s in slices if s]
    width = sorted(max((p - c).length for p in s) for s, c in zip([s for s in slices if s], path))[len(path) // 2]
    return path, [far[i] / end for i in range(len(points))], 2 * width


def strand(obj, label, kind, unit, anchor):
    """One chain along an attached part, or why it cannot swing."""
    path, share, width = spine(obj, unit)
    length = sum((b - a).length for a, b in zip(path, path[1:]))
    if length < LONG * unit or length < SLIM * width:
        return None, None
    points = cut(path, bones_for(kind, length / unit))
    chain, size = Chain(label, kind, points, [{anchor: 1.0}] * len(points)), len(points) - 1
    chain.room = max(chain.room, width / unit / 2 + 0.02)
    weights = []
    for vertex, q in zip(obj.data.vertices, share):
        # A curled tail comes close to itself, so only look near the way along its surface.
        guess = int(q * size)
        spot = obj.matrix_world @ vertex.co
        weights.append(lambda s=nearest(points, spot, max(0, guess - 1), guess + 2): shares(chain, s, anchor))
    return [chain], weights


def falls(garment):
    """Whether a garment hangs free. Fitted ones know the skin below each vertex."""
    table = garment.data.attributes.get("studio_skin")
    return bool(table) and all(d.value < 0 for d in table.data)


def hem(obj):
    """Chains around a skirt. Without swing they go where the hips and thighs carry the cloth."""
    rows = STEPS + 2
    count, extra = divmod(len(obj.data.vertices), rows)
    if extra:
        return None, None
    labels = {g.index: g.name for g in obj.vertex_groups}
    carry = [{labels[g.group]: g.weight for g in v.groups if g.weight > 0} for v in obj.data.vertices]
    around, size = SKIRT
    chains, first = [], count  # The ring over the hips, below the waist
    for k in range(around):
        spots = [first + round(STEPS * i / size) * count + round(k * count / around) % count for i in range(size + 1)]
        points = [obj.matrix_world @ obj.data.vertices[v].co for v in spots]
        chains.append(Chain(f"skirt_{k + 1}", "skirt", points, [{"hips": 1.0}, *(carry[v] for v in spots[1:])]))
    weights = []
    for index in range(len(obj.data.vertices)):
        row, column = divmod(index, count)
        if not row:
            weights.append(lambda old=carry[index]: old)
            continue
        k, t = divmod(column * around / count, 1)
        pair = chains[int(k)], chains[(int(k) + 1) % around]
        weights.append(
            lambda s=(row - 1) / STEPS * size, t=t, pair=pair: blend(
                [(1 - t, shares(pair[0], s, "hips")), (t, shares(pair[1], s, "hips"))]
            )
        )
    obj["studio_weights"] = json.dumps(carry)
    return chains, weights


def cloth(objects, rig, unit):
    """One ring of chains for all free shapes that hang from the hips: skirt, petticoat, apron."""
    if not objects:
        return []
    around, size = SKIRT
    spots = {o: [o.matrix_world @ v.co for v in o.data.vertices] for o in objects}
    top = max(o["studio_hang"] for o in objects)
    low = min(p.z for row in spots.values() for p in row)
    if top - low < 0.1 * unit:
        return []
    home = rig.matrix_world @ rig.data.bones["hips"].head_local
    turn = lambda p: math.atan2(p.x - home.x, -(p.y - home.y)) / math.tau * around % around  # noqa: E731
    levels = [top + (low - top) * i / size for i in range(size + 1)]
    reach = [[0.0] * around for _ in levels]
    for p in (p for row in spots.values() for p in row if p.z <= top + 0.05 * unit):
        i = min(size, max(0, round((top - p.z) / (top - low) * size)))
        k = round(turn(p)) % around
        reach[i][k] = max(reach[i][k], math.hypot(p.x - home.x, p.y - home.y))
    for i, row in enumerate(reach):
        known = [r for r in row if r] or [0.1 * unit]
        reach[i] = [r or sum(known) / len(known) for r in row]
    chains = []
    for k in range(around):
        a = math.tau * k / around
        points = [Vector((home.x + math.sin(a) * reach[i][k], home.y - math.cos(a) * reach[i][k], z)) for i, z in enumerate(levels)]
        side = 0.5 + 0.5 * math.sin(a)
        carry = [{"hips": 1.0}]
        for i in range(1, size + 1):
            leg = 0.5 * i / size
            carry.append({"hips": 1 - leg, "leftUpperLeg": leg * side, "rightUpperLeg": leg * (1 - side)})
        chains.append(Chain(f"skirt_{k + 1}", "skirt", points, carry))

    def hangs(p, old):
        s = (top - p.z) / (top - low) * size
        if s <= 0:
            return old
        k, t = divmod(turn(p), 1)
        pair = chains[int(k) % around], chains[(int(k) + 1) % around]
        new = blend([(1 - t, shares(pair[0], s, "hips")), (t, shares(pair[1], s, "hips"))])
        mix = min(1.0, s / size * 5)
        return blend([(mix, new), (1 - mix, old)])

    rows = []
    for obj in objects:
        labels = {g.index: g.name for g in obj.vertex_groups}
        carry = [{labels[g.group]: g.weight for g in v.groups if g.weight > 0} for v in obj.data.vertices]
        obj["studio_weights"] = json.dumps(carry)
        weigh = [lambda p=p, old=old: hangs(p, old) for p, old in zip(spots[obj], carry)]
        rows.append((obj, "skirt", [] if rows else chains, weigh))
    return rows


# Building


def strip(rig):
    """Back to parts that are rigid. Expects the rest position."""
    from _blender_outer import mounts

    places = mounts(rig)
    for obj in swaying():
        for item in [m for m in obj.modifiers if m.type == "ARMATURE"]:
            obj.modifiers.remove(item)
        obj.vertex_groups.clear()
        if obj.get("studio_weights"):
            dress(obj, rig, json.loads(obj["studio_weights"]))
            del obj["studio_weights"]
        elif obj.get("studio_mount") in places:
            place = obj.matrix_world.copy()
            obj.parent = places[obj["studio_mount"]]
            obj.matrix_parent_inverse.identity()
            obj.matrix_world = place
        del obj["studio_sway"]
    for action in motions():
        clean(action)
    if any(b.name.startswith(PREFIX) for b in rig.data.bones):
        with Editing(rig) as bones:
            for bone in [b for b in bones if b.name.startswith(PREFIX)]:
                bones.remove(bone)
    bpy.context.view_layer.update()


def clean(action):
    for layer in action.layers:
        for part in layer.strips:
            for bag in part.channelbags:
                for curve in [c for c in bag.fcurves if f'pose.bones["{PREFIX}' in c.data_path]:
                    bag.fcurves.remove(curve)


class Editing:
    def __init__(self, rig):
        self.rig = rig

    def __enter__(self):
        for obj in bpy.context.selected_objects:
            obj.select_set(False)
        self.rig.hide_set(False)
        bpy.context.view_layer.objects.active = self.rig
        self.rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        return self.rig.data.edit_bones

    def __exit__(self, *_):
        bpy.ops.object.mode_set(mode="OBJECT")


def dress(obj, rig, weights):
    """Bind a mesh with these weights per vertex, without moving it."""
    groups = {}
    for index, row in enumerate(weights):
        for bone, weight in row.items():
            if bone not in groups:
                groups[bone] = obj.vertex_groups.new(name=bone)
            groups[bone].add([index], weight, "REPLACE")
    place = obj.matrix_world.copy()
    obj.parent, obj.parent_type = rig, "OBJECT"
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    obj.matrix_world = place
    if not bound(obj, rig):
        obj.modifiers.new("Armature", "ARMATURE").object = rig


def plan(rig, body, extra):
    """What can swing here: rows of object, chains and weights per vertex. And what stays rigid."""
    from _blender_outer import mounts, outer

    points, _ = shape(body, bpy.context.evaluated_depsgraph_get())
    unit = head_size(rig, points)
    chin, places = crown(rig, points) - unit, mounts(rig)
    rows, still, names, locks = [], [], set(), {}
    for obj in outer():
        zone, name = obj.get("studio_hair"), obj["studio_part"]
        names.add(name.lower())
        anchor = places[obj["studio_mount"]].parent_bone
        world = [obj.matrix_world @ v.co for v in obj.data.vertices]
        if not world or zone == "cap":
            continue
        if zone:
            lines = [[obj.matrix_world @ (Vector(p) * unit) for p in line] for line in json.loads(obj["studio_strands"])]
            if obj.get("studio_shaped") and zone in ("left", "right", "back"):
                locks.setdefault(zone, []).append((obj, lines, anchor))  # Free locks of a zone hang together
            elif zone == "tails":
                rows.append((obj, name, *bundle(obj, lines, unit, anchor)))
            elif zone == "bangs" or min(p.z for line in lines for p in line) > chin - HANGS * unit:
                still.append(dict(part=name, why="short enough to simply follow the head"))
            else:
                middle = obj.matrix_world.translation
                count = BACK if zone == "back" else 1
                rows.append((obj, name, *sheet(zone, obj, lines, count, unit, chin, anchor, middle)))
        elif obj["studio_mount"] == "tail" or name.lower() in extra:
            kind = "tail" if obj["studio_mount"] == "tail" else "part"
            chains, weigh = strand(obj, f"{kind}_{len(rows) + 1}", kind, unit, anchor)
            if chains:
                rows.append((obj, name, chains, weigh))
            else:
                still.append(dict(part=name, why="too short or too round to have a length that bends"))
    for zone, found in locks.items():
        lines = [line for _, more, _ in found for line in more]
        if min(p.z for line in lines for p in line) > chin - HANGS * unit:
            still.append(dict(part=f"hair {zone}", why="short enough to simply follow the head"))
            continue
        obj, _, anchor = found[0]
        chains, weigh = sheet(zone, obj, lines, BACK if zone == "back" else 1, unit, chin, anchor, obj.matrix_world.translation)
        rows += [(o, f"hair {zone}", [] if i else chains, weigh) for i, (o, _, _) in enumerate(found)]
    for obj in bpy.context.scene.objects:
        if obj.get("studio_role") == "garment" and falls(obj):
            chains, weigh = hem(obj)
            if chains:
                rows.append((obj, "skirt", chains, weigh))
    hanging = [o for o in bpy.context.scene.objects if o.get("studio_role") == "made" and o.get("studio_hang")]
    rows += cloth(hanging, rig, unit)
    return rows, still, sorted(set(extra) - names), unit


def build(rig, body, options, strict):
    """Bones and weights. Expects the pose without an action, and leaves it so."""
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    strip(rig)
    extra = [n.strip().lower() for n in re.split("[,，、]", options["extra"]) if n.strip()] if options["extra"] != "none" else []
    rows, still, unknown, unit = plan(rig, body, extra)
    if strict and unknown:
        raise Problem(f"extra names parts that this character does not have: {', '.join(unknown)}")
    if strict and not rows:
        raise Problem(
            "Nothing on this character is long enough to swing. Add long hair with make_hair, a tail with "
            "attach_parts or a skirt with the outfit plugin first"
        )
    back = rig.matrix_world.inverted()
    with Editing(rig) as bones:
        for _, _, chains, _ in rows:
            for chain in chains:
                parent = bones[max(chain.carry[0], key=chain.carry[0].get)]
                for index, (a, b) in enumerate(zip(chain.points, chain.points[1:])):
                    bone = bones.new(f"{PREFIX}{chain.label}_{index + 1}")
                    bone.head, bone.tail = back @ a, back @ b
                    bone.parent, bone.use_connect = parent, bool(index)
                    parent = bone
                    chain.bones.append(bone.name)
    for bone in rig.pose.bones:
        if bone.name.startswith(PREFIX):
            bone.rotation_mode = "QUATERNION"
    found = []
    for obj, name, chains, weigh in rows:
        if callable(weigh):
            weights = [weigh(obj.matrix_world @ v.co) for v in obj.data.vertices]
        else:
            weights = [w() for w in weigh]
        obj.vertex_groups.clear()
        dress(obj, rig, weights)
        obj["studio_sway"] = True
        found += [
            dict(part=name, object=obj.name, kind=c.kind, room=c.room, bones=c.bones, carry=c.carry) for c in chains
        ]
    body["studio_chains"] = json.dumps(dict(options=options, chains=found, still=still), ensure_ascii=False)
    rig.data.pose_position = "POSE"
    bpy.context.view_layer.update()


# Moving


class Seen:
    """What the body does on every frame of one action."""

    def __init__(self, rig, body, action, chains):
        scene, self.action = bpy.context.scene, action
        self.first, self.last = (round(v) for v in action.frame_range)
        self.looped = action.use_cyclic
        self.deltas, self.trees = [], []
        world, back = rig.matrix_world, rig.matrix_world.inverted()
        used = {b for c in chains for row in c["carry"] for b in row}
        rest = {b: rig.data.bones[b].matrix_local.inverted() for b in used}
        assign(rig, action)
        for frame in range(self.first, self.last + (0 if self.looped else 1)):
            scene.frame_set(frame)
            self.deltas.append({b: world @ rig.pose.bones[b].matrix @ rest[b] @ back for b in used})
            self.trees.append(BVHTree.FromPolygons(*shape(body, bpy.context.evaluated_depsgraph_get())))


def level(turn):
    """The part of a turn around the vertical axis."""
    way = turn @ Vector((0, -1, 0))
    if math.hypot(way.x, way.y) < 0.2:
        return Quaternion()
    return Quaternion((0, 0, 1), math.atan2(way.x, -way.y))


def goals(chain, points, deltas):
    """Root and segments without swing, for one frame, in world space."""
    look = swing.KINDS[chain["kind"]]
    spots = [sum((w * (deltas[b] @ p) for b, w in row.items()), Vector()) for p, row in zip(points, chain["carry"])]
    ways = [b - a for a, b in zip(spots, spots[1:])]
    if look["hang"]:
        # Gravity already shaped the hair at rest, so hanging means to keep that direction.
        turn = deltas[max(chain["carry"][0], key=chain["carry"][0].get)].to_quaternion()
        flat = level(turn)
        for i in range(len(ways)):
            share = look["hang"] * (0.4 + 0.6 * (i + 1) / len(ways))
            ways[i] = turn.slerp(flat, share) @ (points[i + 1] - points[i])
    return spots[0], ways


def bake(rig, body, only=None):
    """Write the swing into body motions. Leaves the rest pose without an action."""
    data = stored(body)
    if not data or not data["chains"]:
        return
    chains, options = data["chains"], data["options"]
    scene, fps = bpy.context.scene, bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    skin, faces = shape(body, bpy.context.evaluated_depsgraph_get())
    unit, tree, low = head_size(rig, skin), BVHTree.FromPolygons(skin, faces), min(p.z for p in skin)
    rig.data.pose_position = "POSE"
    world = rig.matrix_world
    places = [
        [world @ rig.data.bones[c["bones"][0]].head_local, *(world @ rig.data.bones[b].tail_local for b in c["bones"])]
        for c in chains
    ]

    def gap(tree, p):
        spot, normal, _, size = tree.find_nearest(p)
        return spot, normal, size if (p - spot).dot(normal) >= 0 else -size

    # Points and the middles between them. Nothing is pushed further away than it already is at rest.
    dense = [[p for a, b in zip(row, row[1:]) for p in (a, a.lerp(b, 0.5))] + [row[-1]] for row in places]
    rooms = [
        [min(c["room"] * unit, gap(tree, p)[2]) for p in row] for c, row in zip(chains, dense)
    ]
    for action in motions():
        if only is not None and action.name not in only:
            continue
        clean(action)
        seen, solved = Seen(rig, body, action, chains), []
        for number, (chain, points, fine, room) in enumerate(zip(chains, places, dense, rooms)):
            frames = []
            for deltas in seen.deltas:
                root, ways = goals(chain, points, deltas)
                frames.append((tuple(root / unit), [tuple(w / unit) for w in ways]))

            def push(frame, index, spot):
                p, index = Vector(spot) * unit, round(2 * index)
                near, normal, size = gap(seen.trees[frame], p)  # noqa: B023
                if room[index] > size > -0.4 * unit:  # noqa: B023
                    way = (p - near) / size if abs(size) > 1e-6 else normal
                    p = near + way * room[index]  # noqa: B023
                p.z = max(p.z, low + min(0.02 * unit, fine[index].z - low))  # noqa: B023
                return tuple(p / unit)

            solved.append(
                swing.simulate(
                    frames, fps, chain["kind"], amount=options["amount"], wag=options["tail"],
                    chain=number, looped=seen.looped, push=push,
                )
            )  # fmt: skip
        write(rig, chains, places, seen, solved, unit)
        if seen.looped:
            repeat(action)
    assign(rig, None)
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    scene.frame_set(scene.frame_current)
    bpy.context.view_layer.update()


def write(rig, chains, places, seen, solved, unit):
    """Turn the bones towards the solved points and key every frame."""
    bag = next(b for layer in seen.action.layers for s in layer.strips for b in s.channelbags)
    spin = rig.matrix_world.to_quaternion()
    frames = list(range(len(seen.deltas))) + ([0] if seen.looped else [])
    for chain, points, rows in zip(chains, places, solved):
        anchor = max(chain["carry"][0], key=chain["carry"][0].get)
        rest = [spin @ rig.data.bones[b].matrix_local.to_quaternion() for b in chain["bones"]]
        keys = {b: [] for b in chain["bones"]}
        for index in frames:
            above = base = seen.deltas[index][anchor].to_quaternion()
            for i, bone in enumerate(chain["bones"]):
                carried = base @ (points[i + 1] - points[i])
                now = (Vector(rows[index][i + 1]) - Vector(rows[index][i])) * unit
                turn = carried.rotation_difference(now) @ base
                value = (above @ rest[i]).inverted() @ turn @ rest[i]
                # Not make_compatible, which gives NaN when two frames are almost the same.
                if keys[bone] and value.dot(keys[bone][-1]) < 0:
                    value = -value
                keys[bone].append(value)
                above = turn
        for bone, values in keys.items():
            for part in range(4):
                curve = bag.fcurves.new(f'pose.bones["{bone}"].rotation_quaternion', index=part)
                curve.keyframe_points.add(len(values))
                flat = [v for k, q in enumerate(values) for v in (seen.first + k, q[part])]
                curve.keyframe_points.foreach_set("co", flat)
                for key in curve.keyframe_points:
                    key.interpolation = "LINEAR"
                curve.update()


# Entry points


def install(rig, body, data, options, strict=True):
    """Expects the rest pose without an action."""
    build(rig, body, options, strict)
    bake(rig, body)


def renew(rig, body):
    """After hair, parts or clothes changed: fit bones and swing to what is there now.

    Any action may be active, and stays active.
    """
    data = stored(body)
    if not data:
        return
    scene, frame, state = bpy.context.scene, bpy.context.scene.frame_current, rig.animation_data
    action = state.action if state else None
    if action:
        state.action = None
    pose = {b.name: b.matrix_basis.copy() for b in rig.pose.bones if not b.name.startswith(PREFIX)}
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    install(rig, body, None, data["options"], strict=False)
    for name, value in pose.items():
        rig.pose.bones[name].matrix_basis = value
    if action:
        assign(rig, action)
    scene.frame_set(frame)


def report(body):
    """What swings now and what stays rigid, for the client."""
    data = stored(body)
    if not data:
        return None
    rows = {}
    for chain in data["chains"]:
        row = rows.setdefault(chain["part"], dict(part=chain["part"], chains=0, bonesEach=len(chain["bones"])))
        row["chains"] += 1
    return dict(swings=list(rows.values()), rigid=data["still"], options=data["options"])


def measure(rig, body, _):
    """Expects the rest pose without an action, and leaves it like that."""
    data = stored(body) or dict(chains=[])
    chains = data["chains"]
    out = dict(
        missing=sorted({b for c in chains for b in c["bones"]} - set(rig.data.bones.keys())),
        loose=sorted({c["part"] for c in chains if not (o := bpy.data.objects.get(c["object"])) or not bound(o, rig)}),
        stored=bool(stored(body)), shift=0.0, motions={},
    )  # fmt: skip
    if out["missing"] or out["loose"] or not chains:
        return out
    scene, graph = bpy.context.scene, bpy.context.evaluated_depsgraph_get()
    unit = head_size(rig, shape(body, graph)[0])
    for obj in swaying():
        points, _ = shape(obj, graph)
        out["shift"] = max([out["shift"], *((obj.matrix_world @ v.co - p).length / unit for v, p in zip(obj.data.vertices, points))])
    world, back = rig.matrix_world, rig.matrix_world.inverted()
    long = [sum(rig.data.bones[b].length for b in c["bones"]) / unit for c in chains]
    for action in motions():
        assign(rig, action)
        first, last = (round(v) for v in action.frame_range)
        tips = []
        for frame in range(first, last + 1):
            scene.frame_set(frame)
            row = []
            for chain in chains:
                tip, anchor = rig.pose.bones[chain["bones"][-1]], chain["carry"][0]
                bone = max(anchor, key=anchor.get)
                carried = world @ rig.pose.bones[bone].matrix @ rig.data.bones[bone].matrix_local.inverted() @ back
                row.append(((carried.inverted() @ world @ tip.tail) / unit, (world @ tip.tail) / unit))
            tips.append(row)
        reach = [max((a[k][0] - b[k][0]).length for a in tips[::3] for b in tips[::3]) for k in range(len(chains))]
        # Against the body, so that a fast motion of the body itself does not count
        steps = [max((b[k][0] - a[k][0]).length for a, b in zip(tips, tips[1:])) / long[k] for k in range(len(chains))]
        out["motions"][action.name] = dict(
            swing=max(reach), once=not action.use_cyclic,
            seam=max((a[1] - b[1]).length for a, b in zip(tips[0], tips[-1])) if action.use_cyclic else 0.0,
            jump=max(steps), jumps=chains[steps.index(max(steps))]["part"],
            parts={c["part"]: max(r for r, d in zip(reach, chains) if d["part"] == c["part"]) for c in chains},
        )
    assign(rig, None)
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix()
    bpy.context.view_layer.update()
    return out
