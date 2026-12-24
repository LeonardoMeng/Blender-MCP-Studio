# SPDX-License-Identifier: MIT
"""Changes to a ready motion that a character asks for: arms, elbows, wrists, trunk, legs and tempo.

Frames hold one turn for each bone, from the rest pose, about the axes of the world. The character
faces -Y and its left is +X. Feet are planted and the floor is set after this, so legs may change too.
"""

import math

from mathutils import Quaternion, Vector

from _blender_feet import look
from _blender_hands import HAND, SIDES, carry, swing

ARM = ("UpperArm", "LowerArm", *HAND)
TRUNK = ("spine", "chest", "upperChest", "neck", "head")
DOWN = Vector((0, 0, -1))
CLEAR = 0.01  # Share of the body height that stays between the floor and a foot in the air


def size(turn):
    """Smallest angle in radians. Quaternion.angle is not a number when rounding lifts w above 1."""
    return 2 * math.atan2(Vector((turn.x, turn.y, turn.z)).length, abs(turn.w))


def scaled(turn, factor):
    """A turn made smaller or larger about its own axis."""
    turn = turn if turn.w >= 0 else -turn
    angle = size(turn)
    return Quaternion(Vector((turn.x, turn.y, turn.z)), angle * factor) if angle > 1e-6 else Quaternion()


def about(axis, degrees):
    return Quaternion(axis, math.radians(degrees))


def mean(turns):
    """Good enough for turns that lie close together, such as one bone in one motion."""
    rows = [turn if turn.dot(turns[0]) >= 0 else -turn for turn in turns]
    return Quaternion([sum(part) for part in zip(*rows)]).normalized()  # A Vector of four would keep its last part


def roll(turn, axis):
    """Signed turn around the axis alone, in degrees."""
    left = swing(turn, axis).inverted() @ turn
    return math.degrees(2 * math.atan2(Vector((left.x, left.y, left.z)).dot(axis), left.w) + math.pi) % 360 - 180


def tempo(frames, speed, loop):
    """Play faster or slower with the same number of frames each second."""
    count = max(4, round((len(frames) - 1) / speed))
    out = []
    for index in range(count + 1):
        place = index * (len(frames) - 1) / count
        start = min(int(place), len(frames) - 2)
        one, two, share = frames[start], frames[start + 1], place - start
        turns = {}
        for name, turn in one["turns"].items():
            goal = two["turns"].get(name, turn)
            turns[name] = turn.slerp(goal if turn.dot(goal) >= 0 else -goal, share)
        nearest = one if share < 0.5 else two
        track = {
            s: dict(way=a["way"].lerp(b["way"], share), lift=a["lift"] + (b["lift"] - a["lift"]) * share)
            for (s, a), b in zip(one["track"].items(), two["track"].values())
        }
        out.append(nearest | dict(turns=turns, track=track, shift=one["shift"].lerp(two["shift"], share)))
    if loop:
        out[-1] = out[0]
    return out


def arms(frames, side, wish):
    x = SIDES[side]
    names = [side + n for n in ("UpperArm", "LowerArm", "Hand")]
    if any(n not in frames[0]["turns"] for n in names):
        return
    across = Vector((x, 0, 0))
    middle = mean([f["turns"][names[0]] for f in frames])
    for frame in frames:
        turns = frame["turns"]
        upper = turns[names[0]]
        if wish["armSwing"] != 1:
            goal = middle @ scaled(middle.inverted() @ upper, wish["armSwing"])
            carry(turns, side, ARM, goal @ upper.inverted())
        carry(turns, side, ARM, about((0, 1, 0), -x * wish["armsOut"]) @ about((1, 0, 0), -wish["armsForward"]))
        upper, lower = turns[names[0]], turns[names[1]]
        if wish["elbowBend"] != 1:
            way = swing(upper.inverted() @ lower, across)
            carry(turns, side, ("LowerArm", *HAND), upper @ scaled(way, wish["elbowBend"] - 1) @ upper.inverted())
        lower, hand = turns[names[1]], turns[names[2]]
        bent = lower.inverted() @ hand
        way, turned = swing(bent, across), roll(bent, across)
        bend, most = math.degrees(size(way)), wish["wristBend"]
        kept = scaled(way, most / bend) if most is not None and bend > most else way
        most = wish["wristTwist"]
        twist = turned if most is None else max(-most, min(most, turned))
        carry(turns, side, HAND, lower @ kept @ about(across, twist) @ hand.inverted())
        if wish["fingerBend"] != 1:
            hand = turns[names[2]]
            chain = [n for n in turns if n.startswith(side) and n[len(side) :].startswith(HAND[1:])]
            old = {n: turns[n].copy() for n in chain}
            for name in sorted(chain, key=joint):
                parent = before(name, old) or names[2]
                was = old[parent] if parent in old else hand
                turns[name] = turns[parent] @ scaled(was.inverted() @ old[name], wish["fingerBend"])


JOINTS = ("Metacarpal", "Proximal", "Intermediate", "Distal")


def joint(name):
    return next((i for i, part in enumerate(JOINTS) if name.endswith(part)), len(JOINTS))


def before(name, known):
    """The next joint towards the hand."""
    for part in reversed(JOINTS[: joint(name)]):
        stem = name[: -len(JOINTS[joint(name)])] if joint(name) < len(JOINTS) else name
        if stem + part in known:
            return stem + part
    return None


def trunk(frames, degrees):
    """Lean from the waist. The spine takes half, and the head keeps half of its look ahead."""
    for frame in frames:
        turns = frame["turns"]
        for name in turns:
            above = name in TRUNK or name.endswith("Shoulder") or any(name.startswith(s) and name[len(s) :].startswith(ARM) for s in SIDES)
            if above:
                turns[name] = about((1, 0, 0), degrees * (0.5 if name in ("spine", "head") else 1)) @ turns[name]


def twist(frames, degrees):
    """Turn the chest with the arms, forward on the side whose arm is forward.

    The arms keep their direction, so the back gets out of the way of the arm that swings back.
    """
    left, right = (
        [-(f["turns"][side + "UpperArm"] @ Vector((x, 0, 0))).y for f in frames] for side, x in SIDES.items()
    )
    apart = [a - b for a, b in zip(left, right)]
    middle = (min(apart) + max(apart)) / 2
    most = max(0.2, max(apart) - middle)  # Hardly any movement stays hardly any
    for frame, value in zip(frames, apart):
        turns = frame["turns"]
        for name, part in dict(spine=0.5, chest=1, upperChest=1, neck=0.5, leftShoulder=1, rightShoulder=1).items():
            if name in turns:
                turns[name] = about((0, 0, 1), -degrees * part * (value - middle) / most) @ turns[name]


def follow(frames, share):
    """Roll each shoulder forward and back with its arm, so armor on both keeps its place to each other.

    This takes the place of what the shoulder does in the motion. A shrug would push armor into the neck.
    """
    for frame in frames:
        turns = frame["turns"]
        chest = turns[next(n for n in ("chest", "upperChest", "spine") if n in turns)]
        if "chest" in turns and "upperChest" in turns:  # One stiff piece, or the shoulders slide along the armor
            chest = mean([chest, turns["upperChest"]])
            turns["chest"], turns["upperChest"] = chest.copy(), chest.copy()
        for side, x in SIDES.items():
            if side + "Shoulder" in turns:
                way = chest.inverted() @ turns[side + "UpperArm"] @ Vector((x, 0, 0))
                back = math.degrees(math.asin(max(-1, min(1, way.y))))
                turns[side + "Shoulder"] = chest @ about((1, 0, 0), share * back)


def strides(frames, side, factor):
    """Move the ankles, because the legs are bent towards them afterwards."""
    ways = [f["track"][side]["way"] for f in frames]
    middle = sum(w.y for w in ways) / len(ways)
    for way in ways:
        way.y = middle + (way.y - middle) * factor


def straighten(legs, frame, side, near, share):
    """Move the ankle away from the hip, part of the way to near. The foot turns along with the shin."""
    leg = frame["feet"][side] - legs.hip(frame, side)
    goal = frame["feet"][side] + leg * (share * (near / leg.length - 1))
    out = legs.bend(frame | dict(feet=frame["feet"] | {side: goal}))
    shin = side + "LowerLeg"
    carry(out["turns"], side, ("Foot", "Toes"), out["turns"][shin] @ frame["turns"][shin].inverted())
    return out


def knees(poser, contacts, legs, frames, most):
    """Straighten a knee while its foot is in the air, as far as the floor below the foot allows.

    This comes after the feet are planted. Earlier it would change where the feet touch down.
    """
    height = max(p.z for p in contacts.rest) - min(p.z for p in contacts.rest)
    seen, near, shares = look(poser, contacts, frames), {}, {}
    for side in SIDES:
        thigh, shin = legs.size[side]
        near[side] = math.sqrt(thigh**2 + shin**2 + 2 * thigh * shin * math.cos(math.radians(most)))
        for index, frame in enumerate(frames):
            far = (frame["feet"][side] - legs.hip(frame, side)).length
            if min(p.z for p in seen[index][side]) > CLEAR * height and 1e-6 < far < near[side]:
                shares[index, side] = [0, 1]  # What surely fits, and what to try next

    def moved(pick):
        out = list(frames)
        for (index, side), share in shares.items():
            out[index] = straighten(legs, out[index], side, near[side], pick(share))
        return out

    for turn in range(6):  # Halve the range that is left. The first try is the full way.
        at = (lambda s: s[1]) if not turn else (lambda s: sum(s) / 2)
        seen = look(poser, contacts, moved(at))
        for (index, side), share in shares.items():
            fits = min(p.z for p in seen[index][side]) >= CLEAR * height
            share[0 if fits else 1] = at(share)
    return moved(lambda s: s[0])


def bounce(frames, factor):
    """How deep the hips sink below their highest point. The knees take it up."""
    top = max(f["shift"].z for f in frames)
    for frame in frames:
        frame["shift"].z = top + (frame["shift"].z - top) * factor


def own(frame):
    """A copy that can be changed."""
    track = {s: dict(t, way=t["way"].copy()) for s, t in frame["track"].items()}
    return frame | dict(turns=dict(frame["turns"]), shift=frame["shift"].copy(), track=track)


def adjust(frames, wish, loop):
    """The frames with every wish applied. Values are filled in and checked by adjust.py."""
    frames = [own(f) for f in frames]
    if wish["lean"]:
        trunk(frames, wish["lean"])
    if wish["bounce"] != 1:
        bounce(frames, wish["bounce"])
    for side in SIDES:
        arms(frames, side, wish | wish[side])
        strides(frames, side, wish["stride"])
    if wish["chestTwist"]:
        twist(frames, wish["chestTwist"])
    if wish["shoulderFollow"] is not None:
        follow(frames, wish["shoulderFollow"])
    return tempo(frames, wish["speed"], loop) if wish["speed"] != 1 else frames


def describe(rig, frames):
    """What can be adjusted, in degrees, as it is now. Lets the client tell how much to change."""
    bones, out = rig.data.bones, {}

    def way(frame, name, end):
        return frame["turns"][name] @ (bones[end].head_local - bones[name].head_local)

    def bend(frame, *joints):
        first, second = (way(frame, a, b) for a, b in zip(joints, joints[1:]))
        return math.degrees(first.angle(second))

    spine = [b for b in ("spine", "chest", "upperChest", "neck") if b in frames[0]["turns"] and b in bones]
    ways = [sum((way(f, a, b) for a, b in zip(spine, spine[1:])), Vector()) for f in frames]
    leans = [math.degrees(math.atan2(-w.y, w.z)) for w in ways]
    out["lean"] = [round(min(leans)), round(max(leans))]
    for side, x in SIDES.items():
        upper, lower, hand, thigh, shin, foot = (side + n for n in ("UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot"))
        rows, across = {k: [] for k in ("armsOut", "elbowBend", "wristBend", "wristTwist", "kneeBend")}, Vector((x, 0, 0))
        for frame in frames:
            if any(n not in frame["turns"] for n in (upper, lower, hand, thigh, shin)):
                continue
            arm = way(frame, upper, lower) + way(frame, lower, hand)
            bent = frame["turns"][lower].inverted() @ frame["turns"][hand]
            rows["armsOut"].append(math.degrees(math.atan2(arm.x * x, -arm.z)))
            rows["elbowBend"].append(bend(frame, upper, lower, hand))
            rows["wristBend"].append(math.degrees(size(swing(bent, across))))
            rows["wristTwist"].append(abs(roll(bent, across)))
            rows["kneeBend"].append(bend(frame, thigh, shin, foot))
        out[side] = {k: [round(min(v)), round(max(v))] for k, v in rows.items() if v}
    return out
