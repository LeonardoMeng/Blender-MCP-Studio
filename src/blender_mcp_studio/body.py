"""Parametric chibi base body: one fixed cage, skeleton, weights, UVs and mounts.

Everything is generated here from the standard, without Blender or third-party meshes.
Parameters move joints and surface together. Topology, weights and UVs never change.
"""

from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re

STANDARD = json.loads(
    Path(__file__).with_name("body_standard.json").read_text(encoding="utf-8")
)
N = 16  # Columns around torso and head. 0 front, 4 left, 8 back, 12 right.
MATERIALS = ("Body_Skin", "Body_Basewear")


def flip(name):
    """The opposite side of a bone or mount name. Center names stay the same."""
    for a, b in (("left", "right"), ("right", "left")):
        if name.startswith(a):
            return b + name[len(a) :]
    return name


def mirrored(rows, *keys):
    """The standard lists left entries only. Add the right side."""
    out = []
    for row in rows:
        out.append(row)
        if flip(row["name"]) != row["name"]:
            out.append(
                {**row, **{k: flip(row[k]) for k in keys if isinstance(row[k], str)}}
            )
    return out


def bones():
    rows = mirrored(STANDARD["bones"], "name", "parent")
    return [dict(humanoid=True, deform=True) | row for row in rows]


def mounts():
    return mirrored(STANDARD["mounts"], "name", "bone")


def pose(name):
    """Both sides as (bone, axis, degrees). Mirroring across X negates Y and Z turns."""
    out = []
    for bone, axis, angle in STANDARD["poses"][name]:
        out.append((bone, axis, angle))
        if flip(bone) != bone:
            out.append((flip(bone), axis, angle if axis == "X" else -angle))
    return out


def parameters(values=None):
    result = {k: v["default"] for k, v in STANDARD["parameters"].items()}
    for key, value in (values or {}).items():
        if key not in result:
            raise ValueError(f"Unknown body parameter: {key}")
        low, high = (STANDARD["parameters"][key][k] for k in ("min", "max"))
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not low <= value <= high
        ):
            raise ValueError(f"{key} must be a number from {low} to {high}")
        result[key] = float(value)
    return result


def layout(p):
    """Unit-height measures. Height is applied once, at the very end."""
    chin = 1 - 1 / p["headRatio"]
    k = chin / 0.6
    w = math.sqrt(k)
    g = w * p["girth"]
    crotch = chin * p["legLength"]
    shoulder = chin - 0.062 * w
    sx = 0.072 * w * p["shoulderWidth"]
    elbow = sx + 0.085 * k * p["armLength"]
    wrist = elbow + 0.08 * k * p["armLength"]
    hx = 0.047 * max(w, g) * p["hipWidth"]
    ankle = 0.05 * w
    return dict(
        chin=chin, k=k, w=w, g=g, crotch=crotch, shoulder=shoulder, sx=sx,
        elbow=elbow, wrist=wrist, hx=hx, ankle=ankle, head=1 / p["headRatio"],
        knee=(crotch + ankle) / 2,
    )  # fmt: skip


def joints(p):
    """Head and tail of every bone, before height is applied."""
    m = layout(p)
    c, sh, w, chin, h = m["crotch"], m["shoulder"], m["w"], m["chin"], m["head"]
    span = sh - c
    z = [c + 0.1 * span, c + 0.38 * span, c + 0.66 * span, chin - 0.014 * w, chin + 0.05 * h]
    d = math.sqrt(0.5)
    wx, hand = m["wrist"], 0.038 * w
    tx, ty = wx + 0.018 * w, -0.025 * w
    out = {
        "root": ((0, 0, 0), (0, -0.1, 0)),
        "hips": ((0, 0, z[0]), (0, 0, z[1])),
        "spine": ((0, 0, z[1]), (0, 0, z[2])),
        "chest": ((0, 0, z[2]), (0, 0, z[3])),
        "neck": ((0, 0, z[3]), (0, 0, z[4])),
        "head": ((0, 0, z[4]), (0, 0, 1)),
        "leftEye": ((0.2 * h, -0.3 * h, chin + 0.36 * h), (0.2 * h, -0.4 * h, chin + 0.36 * h)),
        "leftShoulder": ((0.018 * w, 0, sh), (m["sx"], 0, sh)),
        "leftUpperArm": ((m["sx"], 0, sh), (m["elbow"], 0, sh)),
        "leftLowerArm": ((m["elbow"], 0, sh), (wx, 0, sh)),
        "leftHand": ((wx, 0, sh), (wx + hand, 0, sh)),
        "leftThumbMetacarpal": ((tx, ty, sh), (tx + 0.022 * w * d, ty - 0.022 * w * d, sh)),
        "leftThumbProximal": (
            (tx + 0.022 * w * d, ty - 0.022 * w * d, sh),
            (tx + 0.048 * w * d, ty - 0.048 * w * d, sh),
        ),
        "leftMiddleProximal": ((wx + hand, 0, sh), (wx + 0.06 * w, 0, sh)),
        "leftMiddleIntermediate": ((wx + 0.06 * w, 0, sh), (wx + 0.086 * w, 0, sh)),
        "leftUpperLeg": ((m["hx"], 0, c + 0.01), (m["hx"], 0, m["knee"])),
        "leftLowerLeg": ((m["hx"], 0, m["knee"]), (m["hx"], 0, m["ankle"])),
        "leftFoot": ((m["hx"], 0, m["ankle"]), (m["hx"], -0.05 * w, 0.018 * w)),
        "leftToes": ((m["hx"], -0.05 * w, 0.018 * w), (m["hx"], -0.085 * w, 0.018 * w)),
    }  # fmt: skip
    for name, ends in list(out.items()):
        if name.startswith("left"):
            out[flip(name)] = tuple((-x, y, z) for x, y, z in ends)
    return out


class Cage:
    def __init__(self):
        self.points, self.weights, self.labels = [], [], {}
        self.faces, self.charts, self.uv, self.material = [], [], [], []

    def point(self, xyz, weight, label=None):
        self.points.append(tuple(map(float, xyz)))
        self.weights.append(weight)
        if label:
            self.labels[label] = len(self.points) - 1
        return len(self.points) - 1

    def face(self, loop, chart, uv, material=0, turn=False):
        if turn:
            loop, uv = loop[::-1], uv[::-1]
        self.faces.append(tuple(loop))
        self.charts.append(chart)
        self.uv.append([tuple(map(float, x)) for x in uv])
        self.material.append(material)

    def tube(self, rings, chart, seam=0, skip=(), wear=(), turn=False):
        """Quads between consecutive rings. UV cells count columns from the seam."""
        n = len(rings[0])
        for r, (low, high) in enumerate(zip(rings, rings[1:])):
            for i in range(n):
                if (r, i) in skip:
                    continue
                j, u = (i + 1) % n, (i - seam) % n
                self.face(
                    [low[i], low[j], high[j], high[i]],
                    chart,
                    [(u, r), (u + 1, r), (u + 1, r + 1), (u, r + 1)],
                    int(r in wear),
                    turn,
                )

    def cap(self, loop, chart, bulge, weight, turn=False, label=None):
        """Close a ring with an all-quad grid. The loop starts at a grid corner."""
        m = len(loop) // 4
        path = [(i, 0) for i in range(m)] + [(m, i) for i in range(m)]
        path += [(i, m) for i in range(m, 0, -1)] + [(0, i) for i in range(m, 0, -1)]
        grid = dict(zip(path, loop))
        P = self.points
        for j in range(1, m):
            for i in range(1, m):
                u, v = i / m, j / m
                xyz = []
                for a in range(3):
                    g = lambda x, y: P[grid[x, y]][a]  # noqa: E731
                    xyz.append(
                        (1 - v) * g(i, 0) + v * g(i, m) + (1 - u) * g(0, j) + u * g(m, j)
                        - (1 - u) * (1 - v) * g(0, 0) - u * (1 - v) * g(m, 0)
                        - (1 - u) * v * g(0, m) - u * v * g(m, m)
                        + bulge[a] * 16 * u * (1 - u) * v * (1 - v)
                    )  # fmt: skip
                center = label if 2 * i == 2 * j == m else None
                grid[i, j] = self.point(xyz, weight, center)
        for j in range(m):
            for i in range(m):
                cells = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                self.face([grid[c] for c in cells], chart, cells, 0, turn)


def _torso(cage, m, p):
    c, sh, w, g, chin, h = (m[k] for k in ("crotch", "shoulder", "w", "g", "chin", "head"))
    span, hip, wide = sh - c, p["hipWidth"], p["shoulderWidth"]
    arm = 0.036 * g
    # z, half width, half depth, y offset, forward tilt, weights
    body = [
        (c + 0.05 * span, 0.087 * g * hip, 0.064 * g, 0, 0, {"hips": 1}),
        (c + 0.24 * span, 0.087 * g * hip, 0.066 * g, 0, 0, {"hips": 1}),
        (c + 0.44 * span, 0.077 * g, 0.059 * g, 0, 0, {"hips": 0.4, "spine": 0.6}),
        (c + 0.64 * span, 0.074 * g, 0.056 * g, 0, 0, {"spine": 0.5, "chest": 0.5}),
        (sh - arm, 0.072 * w * wide, 0.052 * g, 0, 0, {"chest": 1}),
        (sh, 0.068 * w * wide, 0.05 * g, 0, 0, {"chest": 1}),
        (sh + 0.85 * arm, 0.05 * w * wide, 0.04 * g, 0, 0, {"chest": 1}),
        (chin - 0.008 * w, 0.035 * w, 0.033 * w, 0, 0, {"chest": 0.4, "neck": 0.6}),
    ]  # fmt: skip
    head = [
        (0.055, 0.034 * w / h, 0.032 * w / h, 0, 0, {"neck": 0.5, "head": 0.5}),
        (0.02, 0.20, 0.19, -0.02, 0.02, {"head": 1}),
        (0.08, 0.34, 0.31, -0.02, 0.01, {"head": 1}),
        (0.20, 0.43, 0.385, -0.01, 0, {"head": 1}),
        (0.34, 0.465, 0.42, 0, 0, {"head": 1}),
        (0.48, 0.47, 0.435, 0.01, 0, {"head": 1}),
        (0.63, 0.445, 0.42, 0.015, 0, {"head": 1}),
        (0.78, 0.375, 0.355, 0.02, 0, {"head": 1}),
        (0.91, 0.25, 0.24, 0.02, 0, {"head": 1}),
    ]
    body += [
        (chin + v * h, a * h, b * h, y * h, t * h, x) for v, a, b, y, t, x in head
    ]
    first_head = len(body) - len(head)
    rings = []
    for r, (z, a, b, y, tilt, weight) in enumerate(body):
        ring = []
        for i in range(N):
            if r == 5 and i in (4, 12):
                ring.append(None)  # Inside the arm openings
                continue
            j = min(i, N - i)
            s, t = math.sin(j * math.pi / 8), math.cos(j * math.pi / 8)
            if j in (0, 8):
                s = 0.0
            x = a * s**0.92
            share = dict(weight)
            side = "left" if i < 8 else "right"
            if r == 0 and s:
                share = {"hips": 1 - 0.45 * s, side + "UpperLeg": 0.45 * s}
            if 4 <= r <= 6 and j in (3, 4, 5):
                share = {"chest": 0.45, side + "Shoulder": 0.3, side + "UpperArm": 0.25}
            part = ("torso", r) if r < first_head else ("head", r - first_head)
            ring.append(
                cage.point(
                    (x if i < 8 else -x, y - b * t, z - tilt * t), share, (*part, i)
                )
            )
        rings.append(ring)
    holes = {(r, i) for r in (4, 5) for i in (3, 4, 11, 12)}
    cage.tube(rings[: first_head + 1], "torso", 8, holes, range(6))
    cage.tube(rings[first_head:], "head", 8)
    top = rings[-1]
    cage.cap(top[2:] + top[:2], "crown", (0, 0, 0.09 * h), {"head": 1}, label=("top",))
    return rings


def _limbs(cage, m, rings, crotch, side):
    s = 1 if side == "left" else -1
    turn = s < 0
    w, g, k = m["w"], m["g"], m["k"]

    def b(**weights):
        return {side + name: value for name, value in weights.items()}

    def column(i):
        return i if s > 0 else (N - i) % N

    def ring(spec, name, r, n, start, place, weight):
        out = []
        for j in range(n):
            a = math.radians(start + 360 / n * j)
            x, y, z = place(math.cos(a), math.sin(a), *spec)
            share = weight(x, y, z) if callable(weight) else weight
            out.append(cage.point((s * x, y, z), share, (side + name, r, j)))
        return out

    # Leg: outer half of the pelvis ring plus the crotch line.
    top = [rings[0][column(i)] for i in range(9)] + crotch[::-1]
    knee, ankle, c, hx = m["knee"], m["ankle"], m["crotch"], m["hx"]
    bend = min(0.018 * k, (c - knee) * 0.25)

    def tread(x, y, z):
        toe = min(1, max(0, (-y / w - 0.03) / 0.035))
        return b(Foot=1 - toe, Toes=toe) if toe else b(Foot=1)

    leg = [
        (c - 0.024 * k, 0.045 * g, 0.049 * g, 0, dict(hips=0.2) | b(UpperLeg=0.8)),
        ((c - 0.024 * k + knee + bend) / 2, 0.043 * g, 0.045 * g, 0, b(UpperLeg=1)),
        (knee + bend, 0.039 * g, 0.041 * g, 0, b(UpperLeg=0.85, LowerLeg=0.15)),
        (knee, 0.038 * g, 0.04 * g, 0, b(UpperLeg=0.5, LowerLeg=0.5)),
        (knee - bend, 0.037 * g, 0.039 * g, 0, b(UpperLeg=0.15, LowerLeg=0.85)),
        ((knee + ankle) / 2 - 0.006, 0.035 * g, 0.036 * g, 0, b(LowerLeg=1)),
        (ankle, 0.032 * g, 0.035 * g, -0.002 * w, b(LowerLeg=0.5, Foot=0.5)),
        (0.034 * w, 0.041 * w, 0.056 * w, -0.018 * w, tread),
        (0.015 * w, 0.046 * w, 0.069 * w, -0.026 * w, tread),
        (0.0, 0.039 * w, 0.061 * w, -0.026 * w, tread),
    ]
    legs = [top]
    for r, (z, a, d, y, weight) in enumerate(leg):
        a = min(a, hx - 0.002)
        # The first rings drop on the inside, leaving room for the crotch line.
        spec = (hx, y, z, a, d, (0.014, 0.005)[r] * k if r < 2 else 0)
        # Loop runs front, outside, back, inside. Column 4 is outermost.
        place = lambda u, v, cx, cy, z, a, d, t: (cx + a * u, cy + d * v, z + t * u)  # noqa: E731
        legs.append(ring(spec, "Leg", r, 12, -120, place, weight))
    # Rings run downward, so quads are wound the other way around.
    cage.tube(legs[:7], side + "Leg", 10, wear=(0, 1), turn=not turn)
    cage.tube(legs[6:], side + "Foot", 10, turn=not turn)
    sole = legs[-1]
    sole = sole[3:] + sole[:3]
    cage.cap(sole, side + "Sole", (0, 0, 0), b(Foot=1), turn=not turn)

    # Arm: eight points around the opening left in the torso.
    hole = [(4, 3), (4, 4), (4, 5), (5, 5), (6, 5), (6, 4), (6, 3), (5, 3)]
    arms = [[rings[r][column(i)] for r, i in hole]]
    sh, sx, el, wr = m["shoulder"], m["sx"], m["elbow"], m["wrist"]
    bend = min(0.02 * k, (el - sx) * 0.3)
    arm = [
        (sx + 0.014 * w, 0.034 * g, 0.034 * g, b(Shoulder=0.2, UpperArm=0.8)),
        (el - bend, 0.031 * g, 0.031 * g, b(UpperArm=0.85, LowerArm=0.15)),
        (el, 0.03 * g, 0.03 * g, b(UpperArm=0.5, LowerArm=0.5)),
        (el + bend, 0.029 * g, 0.029 * g, b(UpperArm=0.15, LowerArm=0.85)),
        (wr - 0.018 * w, 0.026 * g, 0.026 * g, b(LowerArm=1)),
        (wr, 0.025 * g, 0.023 * g, b(LowerArm=0.5, Hand=0.5)),
        (wr + 0.012 * w, 0.032 * w, 0.026 * w, b(Hand=1)),
        (wr + 0.038 * w, 0.038 * w, 0.028 * w, b(Hand=0.6, MiddleProximal=0.4)),
        (wr + 0.06 * w, 0.036 * w, 0.025 * w, b(MiddleProximal=0.5, MiddleIntermediate=0.5)),
        (wr + 0.077 * w, 0.027 * w, 0.018 * w, b(MiddleIntermediate=1)),
    ]  # fmt: skip
    place = lambda u, v, x, a, d: (x, a * u, sh + d * v)  # noqa: E731
    for r, (x, a, d, weight) in enumerate(arm):
        arms.append(ring((x, a, d), "Arm", r, 8, 225, place, weight))
    thumb_row = 7  # Between the two palm rings
    cage.tube(arms[:7], side + "Arm", 1, wear=(0, 1), turn=turn)
    holes = {(thumb_row - 6, 6), (thumb_row - 6, 7)}
    cage.tube(arms[6:], side + "Hand", 1, holes, turn=turn)
    bulge = (s * 0.007 * w, 0, 0)
    cage.cap(arms[-1], side + "Tip", bulge, b(MiddleIntermediate=1), turn=turn)

    # Thumb: grows from the front of the palm, 45 degrees between left and forward.
    low, high = arms[thumb_row], arms[thumb_row + 1]
    thumbs = [[low[0], high[0], high[7], high[6], low[6], low[7]]]
    d = math.sqrt(0.5)
    ox, oy = wr + 0.018 * w, -0.025 * w
    for r, (t, size, weight) in enumerate(
        [
            (0.022, 0.0155, b(ThumbMetacarpal=0.5, ThumbProximal=0.5)),
            (0.04, 0.0125, b(ThumbProximal=1)),
        ]
    ):
        loop = []
        for j, a in enumerate((225, 315, 0, 45, 135, 180)):
            u, v = (size * w * f(math.radians(a)) for f in (math.cos, math.sin))
            x, y = ox + t * w * d + u * d, oy - t * w * d + u * d
            loop.append(cage.point((s * x, y, sh + v), weight, (side + "Thumb", r, j)))
        thumbs.append(loop)
    cage.tube(thumbs, side + "Thumb", 0, turn=turn)
    e = thumbs[-1]
    for y, loop in enumerate(([e[0], e[1], e[2], e[5]], [e[5], e[2], e[3], e[4]])):
        cells = [(0, y), (1, y), (1, y + 1), (0, y + 1)]
        cage.face(loop, side + "ThumbTip", cells, 0, turn)


def cage(p):
    m = layout(p)
    result = Cage()
    rings = _torso(result, m, p)
    depth, z = 0.064 * m["g"], m["crotch"] - 0.012 * m["k"]
    crotch = [
        result.point((0, y * depth, z + dz * m["k"]), {"hips": 1}, ("crotch", i))
        for i, (y, dz) in enumerate(((-0.72, 0.012), (0, 0), (0.72, 0.012)))
    ]
    for side in ("left", "right"):
        _limbs(result, m, rings, crotch, side)
    return result


class Subdivision:
    """One Catmull-Clark step on a closed quad mesh, reused for positions and weights."""

    def __init__(self, count, faces):
        self.count, self.edges, self.faces = count, {}, []
        sides = {}
        for f, loop in enumerate(faces):
            for a, b in zip(loop, loop[1:] + loop[:1]):
                key = (min(a, b), max(a, b))
                self.edges.setdefault(key, len(self.edges))
                sides.setdefault(key, []).append(f)
        if any(len(s) != 2 for s in sides.values()):
            raise RuntimeError("Base cage is not closed")
        self.source, self.sides = faces, sides
        self.around = [([], []) for _ in range(count)]
        for (a, b), fs in sides.items():
            self.around[a][0].append(b)
            self.around[b][0].append(a)
        for f, loop in enumerate(faces):
            for v in loop:
                self.around[v][1].append(f)
        e0, f0 = count, count + len(self.edges)
        for f, loop in enumerate(faces):
            edge = [
                e0 + self.edges[min(a, b), max(a, b)]
                for a, b in zip(loop, loop[1:] + loop[:1])
            ]
            for i in range(4):
                self.faces.append((loop[i], edge[i], f0 + f, edge[i - 1]))

    def centers(self, values):
        return [_mean([values[v] for v in loop]) for loop in self.source]

    def corners(self, values, centers):
        out = []
        for v, (near, faces) in enumerate(self.around):
            n = len(near)
            ring = _mean([values[x] for x in near])
            face = _mean([centers[f] for f in faces])
            # (F + 2R + (n-3)P) / n, with R the mean edge midpoint
            out.append(
                tuple(
                    (f + r + (n - 2) * p) / n for f, r, p in zip(face, ring, values[v])
                )
            )
        return out

    def apply(self, values):
        centers = self.centers(values)
        edges = [
            _mean([values[a], values[b], *(centers[f] for f in self.sides[a, b])])
            for a, b in self.edges
        ]
        return self.corners(values, centers) + edges + centers


def _mean(rows):
    return tuple(sum(x) / len(rows) for x in zip(*rows))


def _fit(sub, targets):
    """Inflate the cage so its smoothed corners land on the designed surface."""
    points = targets
    for _ in range(4):
        smooth = sub.corners(points, sub.centers(points))
        points = [
            tuple(p + 0.8 * (t - s) for p, t, s in zip(*rows))
            for rows in zip(points, targets, smooth)
        ]
    return points


@lru_cache(maxsize=1)
def _uv():
    """Fixed atlas. Chart sizes follow the default body, then never change."""
    base = cage(parameters())
    charts = {}
    for f, chart in enumerate(base.charts):
        charts.setdefault(chart, []).append(f)
    size, grid = {}, {}
    for chart, faces in charts.items():
        cols = max(u for f in faces for u, _ in base.uv[f])
        rows = int(max(v for f in faces for _, v in base.uv[f]))
        across, along = [[] for _ in range(rows)], [[] for _ in range(rows)]
        for f in faces:
            cells = dict(zip(base.uv[f], base.faces[f]))
            (u0, v0), (u1, v1) = min(cells), max(cells)
            P = [base.points[cells[x]] for x in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
            row = int(v0)
            across[row] += [math.dist(P[0], P[1]), math.dist(P[3], P[2])]
            along[row] += [math.dist(P[0], P[3]), math.dist(P[1], P[2])]
        steps = [0.0]
        for row in along:
            steps.append(steps[-1] + sum(row) / len(row))
        width = cols * max(sum(row) / len(row) for row in across)
        size[chart], grid[chart] = (width, steps[-1]), (cols, steps)
    margin, place = 0.012, {}
    order = sorted(size, key=lambda c: (-size[c][1], c))

    def shelves(limit):
        x = y = tall = 0.0
        for chart in order:
            a, b = size[chart][0] + margin, size[chart][1] + margin
            if x and x + a > limit:
                x, y, tall = 0.0, y + tall, 0.0
            place[chart] = (x + margin / 2, y + margin / 2)
            x, tall = x + a, max(tall, b)
        return y + tall

    limit = max(a for a, _ in size.values()) + margin
    while shelves(limit) > limit:
        limit *= 1.01
    out = []
    for f, chart in enumerate(base.charts):
        (cols, steps), (x, y), width = grid[chart], place[chart], size[chart][0]
        out.append(
            [((x + u / cols * width) / limit, (y + steps[int(v)]) / limit) for u, v in base.uv[f]]
        )
    return out


def _corner_uv(uv):
    out = []
    for loop in uv:
        mid = _mean(loop)
        edge = [_mean([a, b]) for a, b in zip(loop, loop[1:] + loop[:1])]
        out += [(loop[i], edge[i], mid, edge[i - 1]) for i in range(4)]
    return out


def topology(faces):
    return hashlib.sha256(json.dumps(faces, separators=(",", ":")).encode()).hexdigest()


def colors(values=None):
    """Hex colors of skin and basewear."""
    result = {k: v["default"] for k, v in STANDARD["colors"].items()}
    for key, value in (values or {}).items():
        if key not in result:
            raise ValueError(f"Unknown body color: {key}. Choose from {', '.join(result)}")
        if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"{key} must be a color like #fbe0cf")
        result[key] = value.lower()
    return result


def build(values=None, paints=None):
    """Mesh, weights, UVs, joints and mounts, ready to be placed in a scene."""
    p = parameters(values)
    base = cage(p)
    sub = Subdivision(len(base.points), base.faces)
    fitted = _fit(sub, base.points)
    points = sub.apply(fitted)
    names = [b["name"] for b in bones() if b["deform"]]
    table = sub.apply([tuple(w.get(n, 0.0) for n in names) for w in base.weights])
    weights = []
    for row in table:
        top = sorted(((v, n) for v, n in zip(row, names) if v > 0.004), reverse=True)
        top = top[: STANDARD["limits"]["maxInfluences"]]
        total = sum(v for v, _ in top)
        weights.append({n: v / total for v, n in top})
    low = min(z for _, _, z in points)
    high = max(z for _, _, z in points)
    scale = p["height"]

    def world(xyz):
        # Smoothing leaves the extremes a hair off. Land them exactly on sole and crown.
        x, y, z = xyz
        return (x * scale, y * scale, (z - low) / (high - low) * scale)

    points = [world(x) for x in points]
    skeleton = {
        name: tuple(tuple(v * scale for v in xyz) for xyz in ends)
        for name, ends in joints(p).items()
    }
    normals = [[0.0] * 3 for _ in points]
    for a, b, c, d in sub.faces:
        u = [points[c][i] - points[a][i] for i in range(3)]
        v = [points[d][i] - points[b][i] for i in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        for vertex in (a, b, c, d):
            for i in range(3):
                normals[vertex][i] += n[i]
    anchors = {}
    for mount in STANDARD["mounts"]:
        index = base.labels[tuple(mount["at"])]
        size = math.hypot(*normals[index])
        spot, out = points[index], tuple(v / size for v in normals[index])
        anchors[mount["name"]] = dict(bone=mount["bone"], location=spot, normal=out)
        if flip(mount["name"]) != mount["name"]:
            anchors[flip(mount["name"])] = dict(
                bone=flip(mount["bone"]),
                location=(-spot[0], *spot[1:]),
                normal=(-out[0], *out[1:]),
            )
    return dict(
        standard=f"{STANDARD['id']}@{STANDARD['version']}",
        parameters=p,
        colors=colors(paints),
        points=points,
        faces=sub.faces,
        uv=_corner_uv(_uv()),
        material=[x for x in base.material for _ in range(4)],
        materials=MATERIALS,
        weights=weights,
        bones=[dict(b, head=skeleton[b["name"]][0], tail=skeleton[b["name"]][1]) for b in bones()],
        mounts=anchors,
        topology=topology(sub.faces),
    )  # fmt: skip
