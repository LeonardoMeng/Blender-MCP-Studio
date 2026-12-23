# SPDX-License-Identifier: MIT
"""Fixed worker: play one motion of a character, draw moments of it and measure it on every frame."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_face  # noqa: E402
import _blender_hands  # noqa: E402
import footing  # noqa: E402
from _blender_body import assign, character, crown, curves, head_size, is_animal  # noqa: E402
from _blender_motion import Contacts  # noqa: E402
from _blender_outer import Studio, bounds, crossing, outer, store, world  # noqa: E402

COLUMNS = 8
WIDTH = 196  # Eight of them stay below the image size at which clients start to shrink
BODY, FEET, CLOSE = (WIDTH, 260), (WIDTH, 110), (WIDTH, 196)
ANIMAL_COLUMNS, ANIMAL_WIDTH = 6, 260  # Animals are longer than tall, so fewer and wider pictures
ANIMAL = (ANIMAL_WIDTH, 200), (ANIMAL_WIDTH, 110), (ANIMAL_WIDTH, 230)
TOUCH = 0.005  # Share of the body height. Foot points this close to the lowest one carry weight.
AIR = 0.02  # Share of the body height. Above this the whole body is in the air, as in a jump.
# The floor below the feet is a ruler of four colors. It moves along with a walk on the spot.
RULER = ((0.10, 0.35, 0.85), (0.95, 0.60, 0.05), (0.10, 0.60, 0.30), (0.55, 0.25, 0.75))
MARK, INK = (0.9, 0.05, 0.05), (0.1, 0.1, 0.1)
DIGITS = {  # 3 x 5 pixels per digit, rows from the top, bits from the left
    "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (7, 1, 7, 4, 7), "3": (7, 1, 7, 1, 7),
    "4": (5, 5, 7, 1, 1), "5": (7, 4, 7, 1, 7), "6": (7, 4, 7, 5, 7), "7": (7, 1, 1, 2, 2),
    "8": (7, 5, 7, 5, 7), "9": (7, 5, 7, 1, 7),
}  # fmt: skip


def number(picture, value):
    """Frame number in the top left corner."""
    size, x = 3, 6
    for digit in str(value):
        for row, bits in enumerate(DIGITS[digit]):
            top = picture.shape[0] - 6 - row * size
            for column in range(3):
                if bits >> (2 - column) & 1:
                    left = x + column * size
                    picture[top - size : top, left : left + size, :3] = INK
        x += 4 * size


class View:
    """Paints world positions onto a picture of the given camera place."""

    def __init__(self, picture, place, scale):
        self.picture, self.back = picture, place.inverted()
        self.tall, self.width = picture.shape[:2]
        self.zoom = max(self.tall, self.width) / scale
        self.right = place.to_3x3().col[0]

    def spot(self, point):
        p = self.back @ point
        return self.width / 2 + p.x * self.zoom, self.tall / 2 + p.y * self.zoom

    def ring(self, point, radius=13, line=3):
        x, y = self.spot(point)
        rows, columns = numpy.ogrid[: self.tall, : self.width]
        away = numpy.hypot(columns + 0.5 - x, rows + 0.5 - y)
        self.picture[abs(away - radius) < line / 2, :3] = MARK

    def ruler(self, shift, step):
        """Colors just below floor level. Shift is how far the floor has moved by now."""
        origin, top = self.spot(Vector())
        top = round(top)
        if not 0 < top <= self.tall:
            return
        along = (numpy.arange(self.width) + 0.5 - origin) / self.zoom - shift.dot(self.right)
        colors = numpy.array(RULER, dtype=numpy.float32)[numpy.floor(along / step).astype(int) % len(RULER)]
        self.picture[max(0, top - 7) : top, :, :3] = colors


def center(points, faces, chosen):
    spots = [points[v] for f in chosen for v in faces[f]]
    return sum(spots, Vector()) / len(spots)


class Watch:
    """Compares every frame with the rest pose."""

    def __init__(self, rig, body):
        self.contacts = Contacts(rig, body)
        rest = self.contacts.rest
        self.height, self.unit = crown(rig, rest), head_size(rig, rest)
        self.parts = {o: [tuple(f.vertices) for f in o.data.polygons] for o in outer() if o.data.polygons}
        rig.data.pose_position = "REST"
        bpy.context.view_layer.update()
        self.known = {o: set(self.touching(o, rest)) for o in self.parts}
        rig.data.pose_position = "POSE"

    def touching(self, part, skin):
        tree = BVHTree.FromPolygons(skin, self.contacts.faces)
        return crossing(part, world(part), self.parts[part], tree, self.contacts)

    def hits(self, skin):
        """Everything that passes through something else now, with its place."""
        out, found = [], self.contacts.find(skin)
        if found:
            pair = max(found, key=lambda p: len(found[p]))
            spot = center(skin, self.contacts.faces, found[pair])
            out.append(dict(part=None, share=self.contacts.share(found), bones=list(pair), at=spot))
        for part in self.parts:
            pairs = {k: b for k, b in self.touching(part, skin).items() if k not in self.known[part]}
            if pairs:
                faces, bones = {a for a, _ in pairs}, list(pairs.values())
                out.append(
                    dict(
                        part=part["studio_part"],
                        share=len(faces) / len(self.parts[part]),
                        bones=sorted(set(bones), key=bones.count, reverse=True)[:3],
                        at=center(world(part), self.parts[part], faces),
                    )
                )
        return out

    def step(self, before, after):
        """Mean horizontal move of the foot points that stay on the floor, per foot.

        Each moment is given by its feet and its lowest height, see Contacts.
        """
        out, reach = {}, TOUCH * self.height
        (feet, low), (now, lower) = before, after
        if min(low, lower) > AIR * self.height:
            return dict.fromkeys(feet)
        for side, points in feet.items():
            down = [(p, q) for p, q in zip(points, now[side]) if p.z < low + reach and q.z < lower + reach]
            moves = [q - p for p, q in down]
            out[side] = [sum(m[k] for m in moves) / len(moves) / self.height for k in (0, 1)] if down else None
        return out


def pick(first, last, worst, columns=COLUMNS):
    """Even moments, with the nearest ones moved onto the frames where most goes wrong."""
    count = min(columns, last - first + 1)
    frames = [first + round(i * (last - first) / max(1, count - 1)) for i in range(count)]
    free = list(range(count))
    for frame in worst:
        if frame not in frames and free:
            near = min(free, key=lambda i: abs(frames[i] - frame))
            frames[near] = frame
        free = [i for i in free if frames[i] not in worst]
    return sorted(set(frames))


def preview(request, target):
    scene = bpy.context.scene
    rig, body = character()
    moves = [a.name for a in bpy.data.actions if any("pose.bones" in c.data_path for c in curves(a))]
    faces = [a.name for a in bpy.data.actions if any("key_blocks" in c.data_path for c in curves(a))]
    have = dict(body=moves, face=faces if _blender_face.find() else [])
    name, active = request["motion"], rig.animation_data.action if rig.animation_data else None
    name = name or (active.name if active else _blender_face.playing())
    if name not in have["body"] + have["face"]:
        return dict(missing=have)
    on_face, action = name in have["face"], bpy.data.actions[name]
    watch = Watch(rig, body)
    assign(_blender_face.find().data.shape_keys if on_face else rig, action)
    first, final = (round(v) for v in action.frame_range)
    start = first if request["start"] is None else request["start"]
    end = final if request["end"] is None else request["end"]
    if not first <= start < end <= final:
        return dict(missing=have, range=[first, final])
    focus = request["focus"] or ("head" if on_face else "body")

    # Feet need the whole motion, contacts of the body only the frames that are asked for.
    steps, hits, shut, before, lowest = [], {}, {}, None, dict.fromkeys(watch.contacts.soles, math.inf)
    for frame in range(start, end + 1) if on_face else range(first, final + 1):
        scene.frame_set(frame)
        skin, _ = watch.contacts.shape()
        feet = watch.contacts.feet(skin)
        moment = feet, watch.contacts.lowest(skin)
        if before:
            steps.append(watch.step(before, moment))
        before = moment
        for side, points in feet.items():
            lowest[side] = min(lowest[side], min(p.z for p in points) / watch.height)
        if start <= frame <= end:
            hits[frame] = watch.hits(skin)
            if on_face:
                shut[frame] = _blender_face.find().data.shape_keys.key_blocks["blink"].value
    hands = [] if on_face or is_animal(body) else _blender_hands.Hands(rig, body).worst(range(start, end + 1, 2))
    play = json.loads(action.get("studio_play", "{}"))
    once = play.get("once", False)
    for side, rows in play.get("shifts", {}).items() if not on_face else ():
        for index in rows:  # Here the motion moves a foot on purpose
            steps[index][side] = None
    speed = (0.0, 0.0) if on_face or once or not play.get("steps", True) else footing.ground(steps)
    worst = {}
    for frame, found in hits.items():
        for hit in found:
            if hit["share"] > request["limits"]["part" if hit["part"] else "body"]:
                worst.setdefault(hit["part"], []).append((hit["share"], frame))
    peaks = [h["frame"] for h in hands[:2]] + [max(w, key=lambda x: x[0])[1] for w in worst.values()][: COLUMNS // 2]
    if shut and max(shut.values()) > 0:  # A blink is short, so make sure that it is seen
        peaks.append(max(shut, key=shut.get))
    # The last frame of a loop is the first one again.
    stop = end - 1 if action.use_cyclic and end == final and end - start >= COLUMNS else end
    frames = pick(start, stop, [f for f in peaks if f <= stop], ANIMAL_COLUMNS if is_animal(body) else COLUMNS)
    seen = hits
    if is_animal(body):  # Legs always fold against the trunk, so only what is too much gets a ring
        most = dict(body=play.get("crossing") or request["limits"]["body"], part=request["limits"]["part"])
        seen = {f: [h for h in found if h["share"] > most["part" if h["part"] else "body"]] for f, found in hits.items()}
    draw(target, rig, watch, frames, focus, speed, seen, first, ANIMAL if is_animal(body) else (BODY, FEET, CLOSE))
    return dict(
        motion=name, loop=not once, crossing=play.get("crossing"), slides=play.get("slides", False), animal=is_animal(body), plays="face" if on_face else "body", available=have,
        range=[first, final], fps=scene.render.fps / scene.render.fps_base,
        focus=focus, frames=frames, speed=speed, hands=hands, steps=[] if on_face else steps, lowest=lowest,
        hits=[
            dict(frame=f, part=h["part"], share=h["share"], bones=h["bones"]) for f, found in hits.items() for h in found
        ],
    )  # fmt: skip


def draw(target, rig, watch, frames, focus, speed, hits, first, tiles):
    """One column per moment. Rows are front, left and back, then the feet from the left."""
    scene, height, unit = bpy.context.scene, watch.height, watch.unit
    (whole, low_, close), corners, soles = tiles, [], []
    for frame in frames:
        scene.frame_set(frame)
        corners += bounds()
        skin, _ = watch.contacts.shape()
        soles += [p for points in watch.contacts.feet(skin).values() for p in points]
    low, high = (Vector(f(p[i] for p in corners) for i in range(3)) for f in (min, max))
    low.z = min(low.z, -0.04 * height)  # Leaves room for the ruler
    middle = (low + high) / 2
    studio = Studio(target, 10 * (height + (high - low).length))
    side = -90 if focus.startswith("right") else 90

    def rows():
        if focus == "body":
            across = 2 * max(abs(p[i] - middle[i]) for p in (low, high) for i in (0, 1))
            scale = 1.04 * max(whole) * max((high.z - low.z) / whole[1], across / whole[0])
            for degrees in (0, 90, 180):
                yield degrees, middle, whole, scale
        if focus in ("body", "feet"):
            size = low_ if focus == "body" else close
            for degrees in (90,) if focus == "body" else (0, 90, 180):
                axis = 1 if degrees == 90 else 0
                near, far = (f(p[axis] for p in soles) for f in (min, max))
                scale = 1.1 * max(far - near, 0.3 * height)
                spot = Vector(((near + far) / 2 if axis == 0 else 0, (near + far) / 2 if axis else 0, 0))
                # Floor level a little above the lower edge
                spot.z = scale * (size[1] / size[0] / 2 - 0.08)
                yield degrees, spot, size, scale
        elif focus != "body":
            bone = rig.pose.bones[focus]
            spot = rig.matrix_world @ (bone.head if focus == "head" else (bone.head + bone.tail) / 2)
            if focus == "head":
                spot = spot + Vector((0, 0, 0.45 * unit))
            for degrees in (0, side, 180):
                yield degrees, spot, close, (1.6 if focus == "head" else 1.0) * unit

    columns = []
    for frame in frames:
        scene.frame_set(frame)
        column = []
        shift = Vector((*speed, 0)) * height * (frame - first)
        for degrees, spot, size, scale in rows():
            place = studio.around(spot, degrees)
            picture = studio.shoot(place, size, scale)
            view = View(picture, place, scale)
            view.ruler(shift, 0.25 * height)
            for hit in hits[frame]:
                view.ring(hit["at"])
            picture[:, -1, :3] = picture[0, :, :3] = 1
            column.append(picture)
        number(column[0], frame)
        columns.append(numpy.concatenate(column[::-1]))
    store(numpy.concatenate(columns, axis=1), target)


def main():
    _, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = preview(request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
