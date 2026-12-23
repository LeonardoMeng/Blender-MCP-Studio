# SPDX-License-Identifier: MIT
"""Motions of four-legged animals, computed for the skeleton at hand instead of copied from a clip.

Every moment says where the trunk is and where each paw stands. The legs are then bent to reach. A
paw on the floor therefore stays where it is on any proportions, and toes stay flat below it.
Angles are degrees. Pitch above 0 lifts the front end, yaw above 0 turns to the left of the animal.
"""

import json
import math

import bpy
from mathutils import Matrix, Quaternion, Vector
import numpy as np

from _blender_body import assign

LIMBS = {
    "leftFront": ("leftUpperArm", "leftLowerArm", "leftHand", "leftFingers"),
    "rightFront": ("rightUpperArm", "rightLowerArm", "rightHand", "rightFingers"),
    "leftHind": ("leftUpperLeg", "leftLowerLeg", "leftFoot", "leftToes"),
    "rightHind": ("rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes"),
}
REACH = 0.985  # A leg is never stretched completely, or the joint would snap
SCAPULA = 14  # Degrees that a shoulder blade turns at most
X = Vector((1, 0, 0))
# first: when each paw touches down, as a share of the cycle. down: share on the floor. step: length of
# a step in leg lengths. heel: how far the paw rolls off. fold: how far it folds in the air.
GAITS = {
    "walk": dict(frames=32, first=(0.25, 0.75, 0.0, 0.5), down=0.64, step=0.62, lift=0.13, heel=32, fold=48, bounce=0.006, beats=2, high=0.1, low=0.012, sway=1.0),
    "trot": dict(frames=20, first=(0.0, 0.5, 0.5, 0.0), down=0.46, step=0.72, lift=0.2, heel=36, fold=62, bounce=0.022, beats=2, high=0.2, low=0.02, sway=0.3),
    "run": dict(frames=15, first=(0.62, 0.5, 0.0, 0.1), down=0.27, step=0.8, lift=0.3, heel=40, fold=75, bounce=0.05, beats=1, high=0.93, low=0.03, sway=0.0),
}  # fmt: skip
STYLE = {
    "cat": dict(pace=1.12, head=-4, tail=dict(idle=(14, 1), walk=(10, 1), trot=(8, 1), run=(6, 1), sit=(24, 1), lie=(24, 1), eat=(12, 1))),
    "dog": dict(pace=1.0, head=0, tail=dict(idle=(20, 4), walk=(16, 2), trot=(12, 2), run=(8, 1), sit=(26, 5), lie=(12, 2), eat=(16, 4))),
}  # fmt: skip
PLAIN = dict(shift=(0.0, 0.0, 0.0), hips=0.0, spine=0.0, chest=0.0, neck=0.0, head=0.0, yaw=(0.0, 0.0, 0.0), roll=0.0, look=0.0, tilt=0.0, ears=(0.0, 0.0), tail=0.0)


def turn(axis, degrees):
    return Quaternion(axis, math.radians(degrees))


def pitch(degrees):
    return turn(X, -degrees)


def yaw(degrees):
    return turn((0, 0, 1), degrees)


def soft(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def aligned(old, new, normal, other):
    """The turn that brings one direction and the side of its joint onto another."""

    def basis(way, side):
        way = way.normalized()
        side = (side - way * side.dot(way)).normalized()
        return Matrix((way, side, way.cross(side))).transposed()

    return (basis(new, other) @ basis(old, normal).transposed()).to_quaternion()


class Animal:
    """Joints at rest, and the turns of all bones for a moment."""

    def __init__(self, rig, body):
        self.kind = json.loads(body["studio_parameters"]) and body["studio_standard"].split("/")[1].split("@")[0]
        self.p = json.loads(body["studio_parameters"])
        self.height = self.p["height"]
        self.head = {b.name: b.head_local.copy() for b in rig.data.bones}
        self.end = {b.name: b.tail_local.copy() for b in rig.data.bones}
        self.above = {b.name: b.parent and b.parent.name for b in rig.data.bones}
        self.tails = sorted((n for n in self.head if n.startswith("tail") and n[4:].isdigit()), key=lambda n: int(n[4:]))
        self.paw = {k: self.head[b[3]] for k, b in LIMBS.items()}
        self.front = self.head["leftUpperArm"].z  # Leg lengths that decide about steps
        self.hind = self.head["leftUpperLeg"].z
        self.leg = min(self.front, self.hind)
        self.floor = {k: self.paw[k].z for k in LIMBS}
        self.thick = dict(tail=self.p["tailWidth"] * self.height / 2, leg=self.p["legWidth"] * self.height / 2)
        self.missed = 0.0

    def solve(self, m):
        """A frame for the writer: turns away from rest, and the way of the hips in leg lengths."""
        m = PLAIN | m
        turns, spot = {}, {}
        spot["hips"] = self.head["hips"] + Vector(m["shift"])
        turns["hips"] = yaw(m["yaw"][0]) @ pitch(m["hips"]) @ turn((0, 1, 0), m["roll"])

        def follow(name, value=None):
            over = self.above[name]
            spot[name] = spot[over] + turns[over] @ (self.head[name] - self.head[over])
            turns[name] = turns[over] if value is None else value

        follow("spine", turns["hips"] @ yaw(m["yaw"][1]) @ pitch(m["spine"]))
        follow("chest", turns["spine"] @ yaw(m["yaw"][2]) @ pitch(m["chest"]))
        # Neck and head look where they are told, whatever the trunk does
        follow("neck", yaw(0.4 * m["look"]) @ pitch(m["neck"]))
        follow("head", yaw(m["look"]) @ pitch(m["head"]) @ turn((0, 1, 0), m["tilt"]))
        for side, value in zip(("left", "right"), m["ears"]):
            if side + "Ear" in self.head:
                follow(side + "Ear", turns["head"] @ turn(X, value))
        for name in LIMBS:
            self.limb(name, m["paws"][name], turns, spot, follow)
        self.tail(m, turns, spot, follow)
        return dict(turns=turns, shift=Vector(m["shift"]) / self.length)

    def limb(self, name, paw, turns, spot, follow):
        """Bend one leg so that its paw is where it should be. paw is place, heel and toes."""
        upper, lower, foot, toes = LIMBS[name]
        ball, heel, curl = Vector(paw[0]), paw[1], paw[2]
        up = self.head[foot] - self.head[toes]
        front = name.endswith("Front")
        if front:
            blade = upper.replace("UpperArm", "Shoulder")
            over = self.above[blade]
            top = spot[over] + turns[over] @ (self.head[blade] - self.head[over])
            rest = turns[over] @ (self.head[toes] - self.head[blade])
            ahead = (rest.y - (ball - top).y) / self.leg
            follow(blade, turns[over] @ turn(X, -SCAPULA * max(-1.0, min(1.0, 1.4 * ahead))))
        follow(upper)
        start = spot[upper]
        a, b = (self.end[upper] - self.head[upper]).length, (self.end[lower] - self.head[lower]).length
        most, best = REACH * (a + b), None
        # A paw that is far away lifts its heel, as animals do
        for more in range(0, 82, 2):
            for sign in (1, -1) if more else (1,):
                goal = ball + turn(X, heel + sign * more) @ up
                far = (goal - start).length
                if best is None or max(far, most) < best[0] - 1e-9:
                    best = max(far, most), goal, heel + sign * more
            if best[0] <= most:
                break
        far, goal, heel = best
        way = goal - start
        self.missed = max(self.missed, (far - most) / self.height)
        size = min(max(way.length, abs(a - b) + 0.02 * (a + b)), most)
        way = way.normalized()
        # Elbows point back, knees point forward
        old = self.head[foot] - self.head[upper]
        bent = self.end[upper] - self.head[upper]
        bent = bent - old * (bent.dot(old) / old.length_squared)
        out = way.cross(turns[self.above[upper]] @ Vector((-1, 0, 0) if front else X)).normalized()
        along = (a * a - b * b + size * size) / (2 * size)
        middle = start + way * along + out * math.sqrt(max(0.0, a * a - along * along))
        turns[upper] = aligned(self.end[upper] - self.head[upper], middle - start, bent, out)
        spot[lower], reached = middle, start + way * size
        turns[lower] = aligned(self.end[lower] - self.head[lower], reached - middle, bent, out)
        spot[foot], turns[foot] = reached, turn(X, heel)
        spot[toes] = reached - turns[foot] @ up
        turns[toes] = turn(X, curl)

    def tail(self, m, turns, spot, follow):
        """Swing the tail, and lay it down where it would reach into the floor."""
        many = len(self.tails)
        base = turns["hips"] @ pitch(-m.get("carry", 0.0))
        for i, name in enumerate(self.tails):
            share = (i + 1) / many
            wag = m.get("wag", (0.0, 0.0))
            side = wag[0] * (0.35 + share) * math.sin(wag[1] - 2.2 * share) + m.get("aside", 0.0) * share
            follow(name, yaw(-side) @ base @ pitch(-m["tail"] * share))
            way = turns[name] @ (self.end[name] - self.head[name])
            room = 1.05 * self.thick["tail"] * (1 - 0.35 * share)
            if spot[name].z + way.z < room:
                rise = min(0.95, max(-0.95, (room - spot[name].z) / way.length))
                flat = Vector((way.x, way.y, 0))
                if flat.length < 0.2 * way.length:
                    flat = Vector((0, 1, 0))
                goal = flat.normalized() * math.sqrt(1 - rise * rise) + Vector((0, 0, rise))
                turns[name] = way.rotation_difference(goal) @ turns[name]


class Moves:
    """The motions, as lists of moments."""

    def __init__(self, animal, lowest):
        self.a, self.lowest = animal, lowest
        self.style = STYLE[animal.kind]
        self.poses = {}

    def paws(self, **moved):
        """All paws at rest, or moved by (x outwards, y, z, heel, toes) in metres and degrees."""
        out = {}
        for name, spot in self.a.paw.items():
            x, y, z, heel, toes = moved.get(name[4:] if name.startswith("left") else name[5:], (0, 0, 0, 0, 0))
            side = 1 if name.startswith("left") else -1
            out[name] = ((spot.x + side * x, spot.y + y, spot.z + z), heel, toes)
        return out

    def wag(self, name, t):
        """An animal moves its tail by itself. t runs from 0 to 1."""
        size, often = self.style["tail"][name]
        return size, 2 * math.pi * often * t

    def gait(self, name):
        g, a = GAITS[name], self.a
        count = round(g["frames"] * self.style["pace"])
        half = g["step"] * a.leg / 2
        frames = []
        for index in range(count + 1):
            t = index / count
            paws = {}
            for limb, first in zip(LIMBS, g["first"]):
                home, place = a.paw[limb], (t - first) % 1
                front = limb.endswith("Front")
                if place < g["down"]:
                    s = place / g["down"]
                    y, z = -half + 2 * half * s, 0.0
                    heel, toes = g["heel"] * soft((s - 0.55) / 0.45), 0.0
                else:
                    u = (place - g["down"]) / (1 - g["down"])
                    # Leaves and meets the floor at the speed of the floor
                    v = 2 * half * (1 - g["down"]) / g["down"]
                    y = half * (4 * u**3 - 6 * u**2 + 1) + v * (2 * u**3 - 3 * u**2 + u)
                    z = g["lift"] * a.leg * math.sin(math.pi * u) ** 1.2 * (1.0 if front else 0.85)
                    heel = g["heel"] * (1 - soft(1.6 * u)) + g["fold"] * math.sin(math.pi * u) ** 1.5 * (1.0 if front else 0.45)
                    toes = 0.9 * g["fold"] * math.sin(math.pi * u) ** 1.3
                paws[limb] = ((home.x * (0.86 if name != "trot" else 0.9), home.y + y, home.z + z), heel, toes)
            wave = lambda often, when: math.cos(2 * math.pi * often * (t - when))  # noqa: B023, E731
            low = -(g["low"] + g["bounce"]) * a.height
            m = dict(paws=paws, shift=[0.0, 0.0, low + g["bounce"] * a.height * wave(g["beats"], g["high"])], wag=self.wag(name, t))
            if name == "run":
                bent = wave(1, 0.93)  # Back is round while all paws are below the belly, and long in the flight after
                m |= dict(hips=13 * bent, spine=-13 * bent, chest=-9 * bent, neck=-14 + 5 * bent, head=self.style["head"] - 2 * bent, tail=-8, carry=12 - 10 * bent)
            else:
                sway = g["sway"]
                m["shift"][0] = 0.012 * sway * a.height * wave(1, 0.32)
                m |= dict(
                    yaw=(3.0 * sway * wave(1, 0.0), -3.5 * sway * wave(1, 0.0), -2.0 * sway * wave(1, 0.0)), roll=2.0 * sway * wave(1, 0.82),
                    hips=0.8 * wave(2, 0.1), spine=-0.8 * wave(2, 0.1), neck=-8 + 2.5 * wave(2, 0.2), head=self.style["head"] + 1.2 * wave(2, 0.3),
                )  # fmt: skip
            frames.append(m)
        return frames

    def resting(self, name, base, count):
        """Breathing, looking around and moving the ears, on top of a pose."""
        frames, still = [], name != "eat"
        for index in range(count + 1):
            t = index / count
            breath = math.sin(2 * math.pi * 3 * t)
            look = 16 * (soft((t - 0.18) / 0.08) - soft((t - 0.42) / 0.08)) - 13 * (soft((t - 0.6) / 0.08) - soft((t - 0.86) / 0.08)) if still else 0
            flick = lambda when: 16 * max(0.0, math.sin(math.pi * min(1, max(0, (t - when) / 0.05)))) ** 2  # noqa: B023, E731
            m = dict(base)
            m |= dict(
                chest=base.get("chest", 0) + 0.7 * breath, neck=base.get("neck", 0) + 0.9 * breath, look=look, tilt=0.25 * look,
                head=base.get("head", 0) + (0.6 * breath if still else 0), ears=(flick(0.3) + flick(0.37), flick(0.72)), wag=self.wag(name, t),
            )  # fmt: skip
            if not still:  # Chewing
                bite = math.sin(2 * math.pi * 6 * t)
                m |= dict(head=base["head"] + 3.5 * bite, neck=base["neck"] + 1.2 * math.sin(2 * math.pi * 6 * t - 0.6))
            frames.append(m)
        return frames

    def stand(self):
        return dict(paws=self.paws(), head=0.0)

    def settle(self, build, start):
        """Lower a pose until something that is seen rests on the floor."""
        down = start
        for _ in range(6):
            gap = self.lowest(self.a.solve(build(down)))
            down -= gap
            if abs(gap) < 0.002 * self.a.height:
                break
        return build(down)

    def sitting(self):
        if "sit" in self.poses:
            return self.poses["sit"]
        a = self.a
        hip, arm = a.head["hips"], a.head["leftUpperArm"]
        foot = (a.head["leftFoot"] - a.paw["leftHind"]).length
        up = a.head["leftFoot"] - a.paw["leftHind"]
        flat = -(80 - math.degrees(math.atan2(up.y, up.z)))

        def build(z):
            """The hips are at height z, and the chest stays above the front paws."""
            raised, back = 35.0, 0.0
            for _ in range(12):
                m = dict(
                    shift=(0, back, z - hip.z), hips=raised + 8, spine=-6, chest=-6, neck=0.35 * raised, head=self.style["head"], tail=0, aside=70, carry=raised * 0.8,
                    paws=self.paws(Hind=(0.5 * a.thick["leg"], hip.y + back - 1.12 * foot - a.paw["leftHind"].y, 0, flat, 0)),
                )  # fmt: skip
                f = a.solve(m)
                place = self.where(m, f, "leftUpperArm")
                back += (arm.y + 0.015 * a.height) - place.y
                raised = min(58.0, max(5.0, raised + 60 * (0.98 * arm.z - place.z) / a.height))
            return m

        self.poses["sit"] = self.settle(build, 0.35 * hip.z) | dict(rests=True)
        return self.poses["sit"]

    def where(self, m, frame, name):
        """Place of a joint in a solved frame."""
        path = [name]
        while path[-1] != "hips":
            path.append(self.a.above[path[-1]])
        spot = self.a.head["hips"] + Vector(m["shift"])
        for over, bone in zip(path[::-1], path[::-1][1:]):
            spot = spot + frame["turns"][over] @ (self.a.head[bone] - self.a.head[over])
        return spot

    def lying(self):
        if "lie" in self.poses:
            return self.poses["lie"]
        a = self.a
        arm, elbow, wrist, ball = (a.head[n] for n in ("leftUpperArm", "leftLowerArm", "leftHand", "leftFingers"))
        fore, hand = (wrist - elbow).length, (ball - wrist).length
        foot, rear = (a.head["leftFoot"] - a.paw["leftHind"]).length, a.head["leftFoot"] - a.paw["leftHind"]
        up = wrist - ball
        flat = lambda way: -(84 - math.degrees(math.atan2(way.y, way.z)))  # noqa: E731

        def build(z):
            """The trunk has come down by z."""
            forward = elbow.y - 0.985 * fore - hand - ball.y
            m = dict(
                shift=(0, 0, -z), hips=-1, spine=0, chest=2, neck=4, head=self.style["head"], aside=75, carry=20,
                paws=self.paws(
                    Front=(0, forward, 0, flat(up), 0),
                    Hind=(0.9 * a.thick["leg"], a.head["hips"].y - 0.85 * foot - a.paw["leftHind"].y, 0, flat(rear), 0),
                ),
            )  # fmt: skip
            return m

        def lower(value):
            return build(-value)

        self.poses["lie"] = self.settle(lower, -(elbow.z - a.thick["leg"]))
        return self.poses["lie"]

    def eating(self):
        """Lower neck and chest until the mouth is at the floor."""
        if "eat" in self.poses:
            return self.poses["eat"]
        a, best = self.a, None
        mouth = a.head["head"] + Vector((0, -(0.7 + self.a.p["muzzle"]) * a.p["headSize"], -0.5 * a.p["headSize"])) * a.height
        for bow in range(0, 40, 3):
            for down in range(20, 118, 4):
                m = dict(paws=self.paws(), shift=(0, 0.1 * bow / 40 * a.height, -0.02 * a.height), hips=-bow * 0.6, spine=-bow * 0.4, neck=-down, head=-min(62, 0.6 * down))
                f = a.solve(m)
                spot = self.where(m, f, "head") + f["turns"]["head"] @ (mouth - a.head["head"])
                off = abs(spot.z - 0.035 * a.height) + 0.004 * a.height * bow / 3
                if best is None or off < best[0]:
                    best = off, m
        self.poses["eat"] = best[1]
        return best[1]

    def between(self, keys, count):
        """Moments from pose to pose. keys are (time from 0 to 1, pose). Paws that move are lifted."""
        frames = []
        for index in range(count + 1):
            t = index / count
            k = max(i for i, (when, _) in enumerate(keys) if when <= t + 1e-9)
            if k == len(keys) - 1:
                frames.append(dict(keys[-1][1]))
                continue
            (start, old), (end, new) = keys[k], keys[k + 1]
            u = (t - start) / (end - start)
            m, s = {}, soft(u)
            for key in (set(old) | set(new)) - {"paws", "wag", "fly", "rests"}:
                a, b = (p.get(key, PLAIN.get(key, 0.0)) for p in (old, new))
                m[key] = tuple(x + (y - x) * s for x, y in zip(a, b)) if isinstance(a, (tuple, list)) else a + (b - a) * s
            m["paws"] = {}
            for i, limb in enumerate(LIMBS):
                (a, h, c), (b, g, d) = old["paws"][limb], new["paws"][limb]
                way = math.dist(a[:2], b[:2])
                late = (0.05, 0.25, 0.15, 0.35)[i] if not new.get("fly") and not old.get("fly") else 0.0
                v = soft((u - late) / (0.6 if late else 1.0))
                rise = min(0.3 * way, 0.12 * self.a.leg) * math.sin(math.pi * v) if way > 0.01 * self.a.height and late else 0.0
                if old.get("rests") and limb.endswith("Hind"):  # The rump is down, so these slide
                    rise = 0.0
                spot = [x + (y - x) * v for x, y in zip(a, b)]
                spot[2] += rise
                m["paws"][limb] = (tuple(spot), h + (g - h) * v, c + (d - c) * v)
            frames.append(m)
        return frames

    def jumping(self):
        a, h = self.a, self.a.height
        high = 0.55 * a.leg
        # The chest rises first and takes the front paws with it
        reared = math.sin(math.radians(20)) * (a.head["hips"].y - a.head["leftUpperArm"].y) + 0.07 * a.hind
        crouch = dict(paws=self.paws(), shift=(0, 0.05 * h, -0.3 * a.hind), hips=6, spine=-3, chest=-3, neck=-6, head=4, ears=(-8, -8), tail=-10)
        off = dict(paws=self.paws(Front=(0, -0.1 * a.leg, reared + 0.15 * a.leg, 45, 50), Hind=(0, 0, 0, 38, 0)), shift=(0, -0.02 * h, 0.07 * a.hind), hips=20, spine=4, chest=2, neck=8, head=8, tail=6, fly=True)
        top = dict(paws=self.paws(Front=(0, -0.02 * a.leg, high + 0.22 * a.leg, 60, 70), Hind=(0, 0.02 * a.leg, high + 0.2 * a.leg, 40, 45)), shift=(0, 0, high), hips=2, spine=-4, chest=-4, neck=0, head=0, ears=(14, 14), tail=-14, fly=True)
        # The front paws land where they will stand, or they would slide there
        land = dict(paws=self.paws(Front=(0, 0, 0, 0, 0), Hind=(0, 0.05 * a.leg, 0.45 * high, 40, 40)), shift=(0, 0, 0.2 * high), hips=-11, spine=-3, chest=0, neck=4, head=2, tail=-10, fly=True)
        sink = dict(paws=self.paws(), shift=(0, 0, -0.2 * a.hind), hips=-2, spine=0, chest=0, neck=-6, head=0)
        return self.between([(0, self.stand()), (0.24, crouch), (0.36, off), (0.52, top), (0.68, land), (0.8, sink), (1, self.stand())], 42)

    def make(self, name):
        if name in GAITS:
            return self.gait(name)
        if name == "idle":
            return self.resting(name, self.stand(), 120)
        if name == "sit":
            return self.resting(name, self.sitting(), 120)
        if name == "lie":
            return self.resting(name, self.lying(), 120)
        if name == "eat":
            return self.resting(name, self.eating(), 60)
        if name == "sitDown":
            return self.closed(self.between([(0, self.stand()), (1, self.sitting())], 32), "sit")
        if name == "lieDown":
            return self.closed(self.between([(0, self.stand()), (0.45, self.sitting()), (1, self.lying())], 54), "lie")
        return self.jumping()

    def closed(self, frames, then):
        """End exactly where the resting motion starts."""
        last = self.resting(then, self.poses[then], 120)[0]
        many = len(frames) - 1
        for index, m in enumerate(frames):
            size, start = last["wag"]
            m["wag"] = (size * soft(2 * index / many - 1), start)
        frames[-1] = last
        return frames


def ground(rig, body, contacts):
    """How low the trunk of what is seen reaches now, without legs and tail, or whole."""
    items, legs = [], ("LowerArm", "Hand", "Fingers", "LowerLeg", "Foot", "Toes")
    import _blender_outer  # It imports the motions, and they import this module

    for obj in [*_blender_outer.shaped(), body]:
        if obj.hide_render:
            continue
        names = {g.index: g.name for g in obj.vertex_groups}
        tops = [names[max(v.groups, key=lambda g: g.weight).group] if v.groups else "" for v in obj.data.vertices]
        chosen = np.array([not (b.endswith(legs) or b.startswith("tail") or b.startswith("sway_")) for b in tops], bool)
        if chosen.any():
            items.append((obj, chosen))
    if not items:
        items = [(body, np.array([not (b.endswith(legs) or b.startswith("tail")) for b in contacts.owner], bool))]

    def lowest(whole=False):
        graph, out = bpy.context.evaluated_depsgraph_get(), []
        for obj, chosen in items:
            heights = places(obj, graph)[: len(chosen)][:, 2]
            out.append(float((heights if whole else heights[chosen]).min()))
        return min(out)

    return lowest


def places(obj, graph):
    """World places of all points now, quickly."""
    item = obj.evaluated_get(graph)
    mesh = item.to_mesh()
    flat = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", flat)
    item.to_mesh_clear()
    world = np.array(item.matrix_world)
    return flat.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]


def shares(rig, body):
    """How thick the visible legs and the tail are, which may be more than on the hidden body."""
    import _blender_outer

    found = dict(tail=[], leg=[])
    world = rig.matrix_world
    for obj in _blender_outer.shaped():
        names = {g.index: g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            if not v.groups:
                continue
            bone = names[max(v.groups, key=lambda g: g.weight).group]
            kind = "tail" if bone.startswith("tail") else "leg" if bone.endswith(("Hand", "Foot")) else None
            if kind:
                a, b = (world @ getattr(rig.data.bones[bone], n) for n in ("head_local", "tail_local"))
                p, way = obj.matrix_world @ v.co, b - a
                t = min(1.0, max(0.0, (p - a).dot(way) / way.length_squared))
                found[kind].append((p - a - way * t).length)
    return {k: float(np.percentile(v, 85)) for k, v in found.items() if len(v) > 20}


def move(rig, body, names, info, fps, sways):
    """Write the motions as actions and measure them like the ones of people."""
    import _blender_motion as motion
    import _blender_sway

    scene = bpy.context.scene
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix()
        bone.rotation_mode = "QUATERNION"
    poser, contacts, out = motion.Poser(rig), motion.Contacts(rig, body), {}
    assign(rig, None)
    animal = Animal(rig, body)
    animal.length = poser.length
    animal.thick |= shares(rig, body)
    seen = ground(rig, body, contacts)

    def lowest(frame, whole=False):
        poser.show(frame)
        return seen(whole)

    moves = Moves(animal, lowest)
    for name in names:
        assign(rig, None)
        steps, loop = moves.make(name), info[name]["loop"]
        animal.missed = 0.0
        frames = [animal.solve(m) for m in steps]
        if info[name].get("rests"):  # Hocks and rump of what is seen may be thicker than expected
            deep = [max(0.0, -lowest(f, True)) for f in (frames[:1] if loop else frames)]
            for f, d in zip(frames, deep * len(frames) if loop else deep):
                f["shift"] = f["shift"] + Vector((0, 0, d / animal.length))
        count = len(frames) - 1
        rate = fps / 30
        if abs(rate - 1) > 0.01:  # Motions are made for 30 frames per second
            count = max(1, round(count * rate))
        if len(frames) != count + 1:
            old = len(frames) - 1
            frames = [blend(frames, i * old / count) for i in range(count + 1)]
        action = poser.write(frames, name, loop)
        out[name] = dict(loop=loop, frames=count, seconds=count / fps, unreached=round(animal.missed, 4))
        action.use_frame_range, action.use_cyclic = True, loop
        action.frame_start, action.frame_end = 0, count
        action["studio_play"] = json.dumps(dict(once=not loop, shifts={}, crossing=info[name].get("crossing"), steps=name in GAITS, slides=info[name].get("slides", False)))
        out[name] |= motion.measure(contacts, count) | dict(hands=[])
    if sways:
        _blender_sway.bake(rig, body, set(out))
    first = names[0]
    assign(rig, bpy.data.actions[first])
    scene.frame_start = 0
    scene.frame_end = max(1, out[first]["frames"] - out[first]["loop"])
    scene.frame_set(0)
    return out


def blend(frames, place):
    k = min(len(frames) - 2, int(place))
    a, b, t = frames[k], frames[k + 1], place - k
    return dict(turns={n: a["turns"][n].slerp(b["turns"][n], t) for n in a["turns"]}, shift=a["shift"].lerp(b["shift"], t))
