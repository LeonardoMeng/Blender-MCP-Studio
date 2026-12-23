# SPDX-License-Identifier: MIT
"""Keep feet on the floor when a clip moves to a body with other proportions.

The source decides when a foot is down and how it is turned. The legs are then bent so that the
sole of this body reaches the floor at that moment, and stays where it is while it is down.
"""

import math

from mathutils import Quaternion, Vector

import footing

SIDES = ("left", "right")
TOUCH = 0.005  # Share of the body height, as in the motion preview
STILL = 0.002  # Share of the body height per frame. Slower than this, the character stands.
SLACK = 0.008  # Share of the leg length. The source is measured by its joints, not by its soles.
REACH = 0.998  # A leg is never stretched completely, or the knee would snap
SHIFT = 0.02  # Share of the leg length per frame. Faster than this, the source moves its foot on purpose.


def soles(ankle, ball):
    """Points under a resting foot: heel, ball and tip of the toes, on the floor."""
    forward = Vector((ball.x - ankle.x, ball.y - ankle.y, 0))
    heel, tip = ankle - 0.4 * forward, ball + 0.8 * forward
    return [Vector((p.x, p.y, 0)) for p in (heel, ball, tip)]


def track(rest, posed, turns, length):
    """Where the source has its feet: way of the ankle from rest, and height above the floor."""
    out = {}
    for side in SIDES:
        foot, toes = side + "Foot", side + "Toes"
        heel, ball, tip = soles(rest[foot], rest[toes])
        points = [posed[foot] + turns[foot] @ (p - rest[foot]) for p in (heel, ball)]
        points.append(posed[toes] + turns[toes] @ (tip - rest[toes]))
        lift = min(p.z for p in points) / length
        out[side] = dict(way=(posed[foot] - rest[foot]) / length, lift=max(0, lift - SLACK))
    return out


def smooth(values, side=3):
    """Mean over the frames around each one."""
    last = len(values) - 1
    return [sum(values[min(max(i + k, 0), last)] for k in range(-side, side + 1)) / (2 * side + 1) for i in range(last + 1)]


def ease(t):
    return t * t * (3 - 2 * t)


class Legs:
    """Bends the legs of one body so that the ankles reach given places."""

    def __init__(self, rig):
        place = rig.matrix_world
        self.rest = {
            b.name: place @ b.head_local
            for b in rig.data.bones
            if b.name == "hips" or b.name.endswith(("UpperLeg", "LowerLeg", "Foot", "Toes"))
        }
        at = self.rest
        self.size = {
            s: ((at[s + "UpperLeg"] - at[s + "LowerLeg"]).length, (at[s + "LowerLeg"] - at[s + "Foot"]).length)
            for s in SIDES
        }
        self.length = sum(self.size["left"])

    def hip(self, frame, side):
        """Top of the leg."""
        arm = self.rest[side + "UpperLeg"] - self.rest["hips"]
        return self.rest["hips"] + frame["shift"] * self.length + frame["turns"]["hips"] @ arm

    def hang(self, frame, side):
        """Where the ankle is when the leg only follows the turns of the source."""
        upper, lower, foot = (side + n for n in ("UpperLeg", "LowerLeg", "Foot"))
        at, turns = self.rest, frame["turns"]
        return self.hip(frame, side) + turns[upper] @ (at[lower] - at[upper]) + turns[lower] @ (at[foot] - at[lower])

    def drop(self, frame):
        """How far the hips have to come down for both feet to be in reach."""
        need = 0
        for side in SIDES:
            way = frame["feet"][side] - self.hip(frame, side)
            reach, flat = REACH * sum(self.size[side]), math.hypot(way.x, way.y)
            need = max(need, -way.z - math.sqrt(max(0, reach**2 - flat**2)))
        return need

    def bend(self, frame):
        """Turn thighs and shins. The knees keep pointing where the source has them."""
        turns = dict(frame["turns"])
        for side in SIDES:
            upper, lower, foot = (side + n for n in ("UpperLeg", "LowerLeg", "Foot"))
            thigh, shin = self.size[side]
            way = frame["feet"][side] - self.hip(frame, side)
            far = min(max(way.length, abs(thigh - shin) + 1e-6), REACH * (thigh + shin))
            down = way.normalized()
            hinge = turns[upper] @ Vector((1, 0, 0))
            hinge = (hinge - hinge.project(down)).normalized()
            angle = math.acos(max(-1, min(1, (thigh**2 + far**2 - shin**2) / (2 * thigh * far))))
            # A knee bends forward, which is towards -Y.
            first = Quaternion(hinge, -angle) @ down
            second = down * far - first * thigh
            for name, end, goal in ((upper, lower, first), (lower, foot, second)):
                now = turns[name] @ (self.rest[end] - self.rest[name])
                turns[name] = now.rotation_difference(goal) @ turns[name]
        return frame | dict(turns=turns)

    def widen(self, frame, degrees):
        """Set the feet further apart, still on the floor."""
        step = math.sin(math.radians(degrees)) * self.length
        feet = {s: p + Vector((step * x, 0, 0)) for (s, p), x in zip(frame["feet"].items(), (1, -1))}
        return self.settle([frame | dict(feet=feet)])[0]

    def settle(self, frames, loop=True):
        """Lower the hips smoothly where a foot is out of reach, then bend the legs.

        A single frame is lowered by just what it needs. In a loop the last frame repeats the first one.
        """
        need = [self.drop(f) for f in frames]
        if len(frames) > 1 and max(need) > 0:
            count, side = len(frames) - loop, 3
            at = (lambda i: i % count) if loop else (lambda i: min(max(i, 0), count - 1))
            near = lambda rows, i: [rows[at(i + k)] for k in range(-side, side + 1)]  # noqa: E731
            most = [max(near(need, i)) for i in range(count)]
            need = [sum(near(most, i)) / (2 * side + 1) for i in range(count)]
            if loop:
                need.append(need[0])
        out = []
        for frame, down in zip(frames, need):
            shift = frame["shift"] - Vector((0, 0, down / self.length))
            out.append(self.bend(frame | dict(shift=shift)))
        return out


def look(poser, contacts, frames):
    """Real positions of the skin of both feet on every frame."""
    feet = {
        s: [i for i, o in enumerate(contacts.owner) if o in (s + "Foot", s + "Toes")] for s in SIDES
    }
    out = []
    for frame in frames:
        poser.show(frame)
        skin, _ = contacts.shape()
        out.append({s: [skin[i] for i in points] for s, points in feet.items()})
    return out


def steps(seen, height):
    """Mean horizontal move of the points that stay on the floor, per foot and frame."""
    out, reach = [], TOUCH * height
    for before, after in zip(seen, seen[1:]):
        row = {}
        for side in SIDES:
            down = [(p, q) for p, q in zip(before[side], after[side]) if p.z < reach and q.z < reach]
            row[side] = [sum(q[k] - p[k] for p, q in down) / len(down) for k in (0, 1)] if down else None
        out.append(row)
    return out


def bridge(values, loop=True):
    """Fill the gaps smoothly. Values are vectors, or None while a foot is in the air."""
    count, known = len(values), [i for i, v in enumerate(values) if v is not None]
    if not known:
        return [Vector((0, 0, 0))] * count
    out = list(values)
    if not loop:  # Nothing comes before the first touch or after the last one
        known = [-1, *known, count]
        out = [values[known[1]], *values, values[known[-2]]]
        for start, end in zip(known, known[1:]):
            a, b = out[start + 1], out[end + 1]
            for index in range(start + 1, end):
                out[index + 1] = a.lerp(b, ease((index - start) / (end - start)))
        return out[1:-1]
    for start, end in zip(known, [*known[1:], known[0] + count]):
        a, b = values[start], values[end % count]
        for index in range(start + 1, end):
            out[index % count] = a.lerp(b, ease((index - start) / (end - start)))
    return out


def hold(moves, speed, loop=True):
    """Shift per frame that takes the sliding out of one foot, or None in the air."""
    if not loop:  # As a loop that is in the air between its end and its start
        return hold([*moves, None], speed)
    count = len(moves)
    out = [None] * count
    # Start in the air, so that no touch is cut by the end of the loop.
    first = next((i for i, m in enumerate(moves) if not m), 0)
    index = 0
    while index < count:
        start, drift = index, [Vector((0, 0, 0))]
        while index < count and (move := moves[(first + index) % count]):
            drift.append(drift[-1] + Vector((move[0] - speed[0], move[1] - speed[1], 0)))
            index += 1
        if index == start:
            index += 1
            continue
        middle = Vector([(min(d[k] for d in drift) + max(d[k] for d in drift)) / 2 for k in range(3)])
        for step, way in enumerate(drift):
            if step < count:
                out[(first + start + step) % count] = middle - way
    return out


def plant(poser, contacts, legs, frames, loop=True):
    """Bring the feet of all frames to the floor and stop them from sliding.

    Only a foot that is down is corrected. In the air it follows the source, and passes smoothly
    from one correction to the next. The last frame of a loop repeats the first one. A motion that
    plays once stands on a floor that does not move, and may shift a foot on purpose.
    """
    height = max(p.z for p in contacts.rest) - min(p.z for p in contacts.rest)
    frames = [
        f | dict(feet={s: legs.rest[s + "Foot"] + f["track"][s]["way"] * legs.length for s in SIDES})
        for f in (frames[:-1] if loop else frames)
    ]
    count = len(frames)
    if not loop:  # Someone who lies stretches the legs like the source, wherever that puts the feet
        for frame, share in zip(frames, smooth([float(f["lying"]) for f in frames])):
            for side in SIDES if share else ():
                frame["feet"][side] = frame["feet"][side].lerp(legs.hang(frame, side), share)

    def correct(side, values):
        for frame, extra in zip(frames, bridge(values, loop)):
            frame["feet"][side] = frame["feet"][side] + extra

    def solve():
        done = legs.settle([*frames, frames[0]] if loop else frames, loop)
        return done, look(poser, contacts, done)

    shifts = {s: set() for s in SIDES}
    for turn in range(3):
        _, seen = solve()
        lowest = {s: [min(p.z for p in row[s]) for row in seen[:count]] for s in SIDES}
        down = {s: [f["track"][s]["lift"] <= 0 and not f["lying"] for f in frames] for s in SIDES}
        if not turn:
            # Soles differ in thickness from the source. That moves the whole body, not the knees.
            every = [z for s in SIDES for z, d in zip(lowest[s], down[s]) if d]
            up = -sum(every) / len(every) if every else 0
            frames = [
                f | dict(
                    shift=f["shift"] + Vector((0, 0, up / legs.length)),
                    feet={s: p + Vector((0, 0, up)) for s, p in f["feet"].items()},
                )
                for f in frames
            ]  # fmt: skip
            lowest = {s: [z + up for z in rows] for s, rows in lowest.items()}
        for side in SIDES:
            correct(side, [Vector((0, 0, -z)) if d else None for z, d in zip(lowest[side], down[side])])
    for turn in range(2):
        moves = steps(solve()[1], height)
        if not loop:
            for index, (move, before, after) in enumerate(zip(moves, frames, frames[1:])):
                for side in SIDES:
                    way = after["track"][side]["way"] - before["track"][side]["way"]
                    if before["lying"] or after["lying"] or math.hypot(way.x, way.y) > SHIFT:
                        move[side] = None
                        shifts[side].add(index)
        speed = footing.ground(moves) if loop else (0.0, 0.0)
        if math.hypot(*speed) < STILL * height:
            speed = (0.0, 0.0)
        else:  # The mean keeps the corrections small where the source changes its speed
            every = [m for row in moves for m in row.values() if m]
            speed = tuple(sum(m[k] for m in every) / len(every) for k in (0, 1))
        for side in SIDES:
            correct(side, hold([row[side] for row in moves], speed, loop))
    # A foot that swings must not dip into the floor.
    _, seen = solve()
    for frame, row in zip(frames, seen):
        for side in SIDES:
            low = min(p.z for p in row[side])
            if low < 0:
                frame["feet"][side] = frame["feet"][side] - Vector((0, 0, low))
    return solve()[0], {s: sorted(v) for s, v in shifts.items()}


def settle_back(poser, contacts, legs, frames):
    """Tilt a body that lies flat, so that a large head does not lift its back off the floor."""
    parts = {n: [i for i, o in enumerate(contacts.owner) if contacts.region(o) == n] for n in ("torso", "head")}
    for _ in range(2):
        tilts, axes = [], []
        for frame in frames:
            tilt, axis = 0.0, None
            if frame["flat"]:
                poser.show(frame)
                skin = contacts.shape()[0]
                spots = {n: min((skin[i] for i in chosen), key=lambda p: p.z) for n, chosen in parts.items()}
                way = spots["head"] - spots["torso"]
                flat = Vector((way.x, way.y, 0))
                if flat.length > 0.5 * legs.length:
                    tilt, axis = math.atan2(way.z, flat.length), flat.normalized().cross(Vector((0, 0, 1)))
            tilts.append(tilt)
            axes.append(axis)
        known = [a for a in axes if a]
        if not known:
            return frames
        out = []
        for frame, tilt, axis in zip(frames, smooth(tilts), axes):
            if tilt:
                turn = Quaternion(axis or known[0], -tilt)
                turned = {n: turn @ t for n, t in frame["turns"].items()}
                hips = legs.rest["hips"] + frame["shift"] * legs.length
                feet = {s: hips + turn @ (p - hips) for s, p in frame["feet"].items()}
                frame = frame | dict(turns=turned, feet=feet)
            out.append(legs.bend(frame))
        frames = out
    return frames


def support(poser, contacts, legs, frames):
    """Rest the body on the floor wherever the source does: on its back, its knees or its hands.

    Bodies differ in thickness, so the hips are raised or lowered on each frame. Feet that stand
    stay where they are, because the legs bend again. Someone who lies does not stand, so there the
    trunk decides and the legs move along with it.
    """
    height = max(p.z for p in contacts.rest) - min(p.z for p in contacts.rest)
    legged = {s: {i for i, o in enumerate(contacts.owner) if contacts.region(o) == s + "Leg"} for s in SIDES}
    both = legged["left"] | legged["right"]
    frames = settle_back(poser, contacts, legs, frames)
    for _ in range(4):
        ups, along = [], {s: [] for s in SIDES}
        for frame in frames:
            poser.show(frame)
            skin = contacts.shape()[0]
            low = min(p.z for i, p in enumerate(skin) if not (frame["lying"] and i in both))
            up = Vector((0, 0, -low)) if low < 0 or frame["lying"] or frame["low"] <= 2 * SLACK else None
            ups.append(up)
            for side in SIDES:
                way = Vector()
                if frame["lying"]:  # A raised leg stays raised, but may not sink into the floor
                    rise = -up.z - min(skin[i].z for i in legged[side])
                    way = up + Vector((0, 0, rise if frame["track"][side]["lift"] <= 0 else max(0, rise)))
                along[side].append(way if frame["lying"] or up is not None else None)
        ups = bridge(ups, False)
        along = {s: bridge(rows, False) for s, rows in along.items()}
        if max(abs(u.z) for rows in (ups, *along.values()) for u in rows) < 0.001 * height:
            break
        frames = [
            legs.bend(
                f | dict(
                    shift=f["shift"] + up / legs.length,
                    feet={s: p + along[s][i] for s, p in f["feet"].items()},
                )
            )
            for i, (f, up) in enumerate(zip(frames, ups))
        ]  # fmt: skip
    return frames


def turned(before, after):
    """Largest turn of a leg bone in degrees, between two versions of the same frames."""
    names = [s + n for s in SIDES for n in ("UpperLeg", "LowerLeg")]
    return max(
        math.degrees((a["turns"][n] @ b["turns"][n].inverted()).angle) % 360
        for a, b in zip(before, after)
        for n in names
    )
