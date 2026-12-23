"""Hair from a description by zones, as closed meshes. Shared by the package and the workers, no Blender.

Lengths are in head heights. The origin lies below the head at the height of the chin, X is the
character's left, Y points behind it and Z is up, so the chin is at 0 and the crown at 1. Angles go
around the head: 0 is the face, 90 the left side, 180 the back.

A cap covers the scalp under everything else, so gaps between locks show hair and never skin. Each
lock is a closed piece with its own middle line, which is where a chain of bones can go later.
"""

import math
import random

LENGTHS = ("brow", "eyes", "nose", "mouth", "chin", "neck", "shoulder", "chest", "waist", "hips", "knees")
ZONES = ("cap", "bangs", "left", "right", "back", "tails")
MIDDLE = 0.5  # Height where hair leaves the skull and starts to hang
ARC = math.pi / 360  # Way per degree on a skull of half a head height
ROOT = 9  # Degrees from the crown where locks begin
COLUMNS = 8
BACK = 98  # Side hair ends and back hair begins around here
OVERLAP = 1.18  # Locks are this much wider than their share, so they close
WAVE = 0.72  # Length of one wave of curly hair
CLEAR = 0.035  # Way kept from neck, shoulders and back


def smooth(x, low=0.0, high=1.0):
    t = min(1, max(0, (x - low) / (high - low)))
    return t * t * (3 - 2 * t)


def mix(a, b, t):
    return a + (b - a) * t


def along(rows, x):
    """Straight lines through sorted (x, y) rows."""
    for (a, p), (b, q) in zip(rows, rows[1:]):
        if x <= b:
            return mix(p, q, min(1, max(0, (x - a) / (b - a)))) if b > a else q
    return rows[-1][1]


def merge(old, changes):
    """New description from a stored one. Zones change field by field, and None removes a zone."""
    out = {k: dict(v) if isinstance(v, dict) else v for k, v in (old or {}).items()}
    for name, value in changes.items():
        if isinstance(value, dict):
            # A right side that so far mirrored the left one starts from it.
            start = out.get(name) or (out.get("left") if name == "right" and name not in out else None)
            out[name] = dict(start or {}) | value
        else:
            out[name] = value
    return out


def full(spec, defaults):
    """Every zone with all its fields. Without a right side the left one is mirrored."""
    out = dict(color=spec.get("color", defaults["color"]), guessed=spec.get("guessed", []))
    out["cap"] = defaults["cap"] | (spec.get("cap") or {})
    for name in ("bangs", "left", "right", "back", "tails"):
        value = spec.get(name, spec.get("left") if name == "right" else None)
        out[name] = None if value is None else defaults[name] | value
    return out


class Field:
    """What the hair lies on, measured by the worker.

    skull[i][j] is the distance from the middle of the head at 5 degree steps around and down from
    the crown. girth[i][k] is the distance from the axis at 5 degree steps and heights k / 40.
    front and back[m][k] are the first and last Y of the body at x = xs[m] and height zs[k], from
    top to bottom, or None. marks gives the height of each word in LENGTHS.
    """

    def __init__(self, depth, skull, girth, xs, zs, front, back, marks):
        self.depth, self.skull, self.girth, self.marks = depth, skull, girth, marks
        self.xs, self.zs = xs, zs
        # Hair falls, so whatever pushes it out higher up still counts further down.
        self.front, self.back = self._fallen(front, min), self._fallen(back, max)

    def _fallen(self, rows, pick):
        out = []
        for m in range(len(rows)):
            line, worst = [], None
            for k in range(len(self.zs)):
                near = [rows[n][k] for n in range(max(0, m - 1), min(len(rows), m + 2))]
                near = [v for v in [worst, *near] if v is not None]
                worst = pick(near) if near else None
                line.append(worst)
            out.append(line)
        return out

    def _grid(self, rows, around, step):
        a, k = (around / 5) % len(rows), min(max(step, 0), len(rows[0]) - 1.001)
        i, j, n = int(a), int(k), len(rows)
        low, high = rows[i % n], rows[(i + 1) % n]
        return mix(mix(low[j], low[j + 1], k - j), mix(high[j], high[j + 1], k - j), a - i)

    def body(self, x, z, behind):
        """How far the body reaches at this height or above, or None."""
        if not self.zs or z > self.zs[0]:
            return None
        m = round((x - self.xs[0]) / (self.xs[1] - self.xs[0]))
        k = min(len(self.zs) - 1, max(0, round((self.zs[0] - z) / (self.zs[0] - self.zs[1]))))
        return (self.back if behind else self.front)[m][k] if 0 <= m < len(self.xs) else None

    def reach(self, around, down):
        """Distance of the skull from its axis, and the height, for a way down from the crown."""
        if down <= 90:
            r, t = self._grid(self.skull, around, down / 5), math.radians(down)
            return r * math.sin(t), MIDDLE + r * math.cos(t)
        return self._grid(self.girth, around, MIDDLE * 40), MIDDLE - (down - 90) * ARC

    def spot(self, around, down, off, hug=False):
        """Point at a way down from the crown and a distance off the skull."""
        a = math.radians(around)
        if down <= 90:
            r, t = self._grid(self.skull, around, down / 5) + off, math.radians(down)
            flat, z = r * math.sin(t), MIDDLE + r * math.cos(t)
        else:
            z = MIDDLE - (down - 90) * ARC
            here = self._grid(self.girth, around, max(z, 0) * 40) + off
            flat = here if hug else max(here, self._grid(self.girth, around, MIDDLE * 40) + off)
        return [flat * math.sin(a), self.depth - flat * math.cos(a), z]

    def down(self, around, z, off):
        """The way down from the crown that ends at this height."""
        if z <= MIDDLE:
            return 90 + (MIDDLE - z) / ARC
        low, high = 0.0, 90.0
        for _ in range(24):
            half = (low + high) / 2
            low, high = (half, high) if self.spot(around, half, off)[2] > z else (low, half)
        return low

    def edge(self, x, z, off):
        """Angle on the left side where the hair outline is this far from the middle."""
        best = min(range(20, 91), key=lambda a: abs(self.spot(a, self.down(a, z, off), off)[0] - x))
        return float(best)

    def height(self, length):
        return self.marks[length] if isinstance(length, str) else 1 - length


def tidy(points, faces):
    """Drop collapsed faces and unused points after neighbours meet in a tip or a pole."""
    seen, place, out, rows = {}, [], [], []
    for p in points:
        key = tuple(round(v, 6) for v in p)
        if key not in seen:
            seen[key] = len(out)
            out.append(list(p))
        place.append(seen[key])
    for face in faces:
        loop = [place[v] for v in face]
        loop = [v for i, v in enumerate(loop) if v != loop[i - 1]]
        if len(set(loop)) == len(loop) > 2:
            rows.append(loop)
    return out, rows


def shell(outer, inner):
    """Closed piece between two grids of the same size. Rows run down, columns to the left side."""
    rows, columns = len(outer), len(outer[0])
    points = [p for grid in (outer, inner) for row in grid for p in row]
    at = lambda side, i, j: side * rows * columns + i * columns + j  # noqa: E731
    faces = []
    for i in range(rows - 1):
        for j in range(columns - 1):
            faces.append([at(0, i, j), at(0, i + 1, j), at(0, i + 1, j + 1), at(0, i, j + 1)])
            faces.append([at(1, i, j), at(1, i, j + 1), at(1, i + 1, j + 1), at(1, i + 1, j)])
        last = columns - 1
        faces.append([at(0, i, 0), at(1, i, 0), at(1, i + 1, 0), at(0, i + 1, 0)])
        faces.append([at(0, i, last), at(0, i + 1, last), at(1, i + 1, last), at(1, i, last)])
    for j in range(columns - 1):
        faces.append([at(0, 0, j), at(0, 0, j + 1), at(1, 0, j + 1), at(1, 0, j)])
        faces.append([at(0, rows - 1, j), at(1, rows - 1, j), at(1, rows - 1, j + 1), at(0, rows - 1, j + 1)])
    return points, faces


def cap(field, spec, opening):
    """Closed skin over the scalp, thin at the hairline."""
    top = spec["hairline"]
    line = [(0, top), (max(opening - 28, 5), top - 0.02), (opening + 4, 0.5), (opening + 16, 0.24), (125, 0.1), (180, 0.08)]
    thick = max(0.02, 0.6 * spec["volume"]) if spec["covered"] else max(0.02, spec["volume"])
    around, rows = 72, 22
    outer, inner = [], []
    for i in range(rows + 1):
        outer.append([])
        inner.append([])
        for j in range(around):
            a = 360 * j / around - 180
            end = field.down(a, along(line, abs(a)), 0.01)
            way = end * i / rows
            groove = 0
            if spec["part"] is not None and way < end:
                # A furrow from the crown to the hairline
                side = math.radians(a - 40 * spec["part"]) * math.sin(math.radians(min(way, 90))) * 0.5
                groove = 0.6 * math.exp(-((side / 0.035) ** 2)) * (math.cos(math.radians(a)) > 0) * smooth(way, 5, 15)
            # Full height at the crown, where locks only begin, and lower where they lie on top
            full_ = mix(0.95 * spec["volume"], thick, smooth(way, 8, 42))
            off = mix(0.004, full_ * (1 - groove), smooth(end - way, 0, 16))
            outer[-1].append(field.spot(a, way, off, hug=True))
            inner[-1].append(field.spot(a, way, -0.03, hug=True))
    points = [p for grid in (outer, inner) for row in grid for p in row]
    at = lambda side, i, j: side * (rows + 1) * around + i * around + j % around  # noqa: E731
    faces = []
    for j in range(around):
        for i in range(rows):
            faces.append([at(0, i, j), at(0, i + 1, j), at(0, i + 1, j + 1), at(0, i, j + 1)])
            faces.append([at(1, i, j), at(1, i, j + 1), at(1, i + 1, j + 1), at(1, i + 1, j)])
        faces.append([at(0, rows, j), at(1, rows, j), at(1, rows, j + 1), at(0, rows, j + 1)])
    return tidy(points, faces)


def tufts(field, spec):
    """Short pointed locks that stand up all over the head and lean towards the nape."""
    dice, pieces, size = random.Random(5), [], 0.12 + 0.3 * spec["spikes"]
    for down, count in ((12, 4), (36, 8), (60, 12)):
        for i in range(count):
            around = 360 * (i + 0.5 * (down == 36) + dice.uniform(-0.2, 0.2)) / count
            if down == 60 and math.cos(math.radians(around)) > 0.35:
                continue  # Bangs fall here
            long = size * dice.uniform(0.75, 1.1)
            path = [
                field.spot(around, down + 34 * q**1.4, spec["volume"] * 0.3 + long * q, hug=True)
                for q in (0, 0.25, 0.5, 0.75, 1)
            ]
            wide = 0.5 * math.sin(math.radians(down + 12)) * math.pi / count * 1.5
            radii = [wide * v for v in (1, 0.95, 0.7, 0.38, 0)]
            pieces.append((*tube(path, radii), path))
    return pieces


def pushed(field, path, behind, room):
    """Way to move each point of a falling lock in Y so that it passes the body."""
    need = []
    for x, y, z in path:
        found = field.body(x, z - 0.06, behind)
        # The head turns and nods, which moves hair further the lower it hangs.
        keep = room + min(0.1, 0.15 * max(0, -z))
        gap = 0 if found is None else (found + keep - y if behind else y - found + keep)
        need.append(max(0, gap))
    # Lean out before the shoulder instead of stepping over it.
    count, wide = len(need), max(1, len(need) // 8)
    lead = [max(need[max(0, i - wide) : i + wide + 1]) for i in range(count)]
    soft = [sum(lead[max(0, i - wide) : i + wide + 1]) / len(lead[max(0, i - wide) : i + wide + 1]) for i in range(count)]
    return [max(a, b) * (1 if behind else -1) for a, b in zip(soft, need)]


def lock(field, look, start, end, stop, base, dice, under, deep, layer, bend=None):
    """One lock between two angles. Returns points, faces and its middle line.

    bend maps an angle at the tip and the share of the way to the angle there.
    """
    middle, half = (start + end) / 2, (end - start) / 2
    volume = look["volume"] + 0.03 * layer
    finish = field.down(middle, stop, volume)
    finish = max(finish, ROOT + 12)
    rows = 14 + math.ceil((finish - ROOT) * ARC / (0.035 if look["curl"] else 0.05))
    width = 2 * math.radians(half) * 0.55
    # The pointed part of a lock grows with its width.
    tip = min(max(1.5 * width, 0.1), 0.6 * (finish - ROOT) * ARC)
    bulge = min(0.045, 0.25 * width)
    phase, reach = dice.uniform(-1, 1) * (1 + 2 * look["messy"]), []
    lean = dice.uniform(-1, 1) * look["messy"]
    for i in range(rows + 1):
        q = i / rows
        way = mix(ROOT, finish, q)
        left = (1 - q) * (finish - ROOT) * ARC  # What is still to go
        slim = 1 - look["sharp"] ** 0.5 * (1 - min(1, left / tip) ** 0.5)
        at = bend(middle, q) if bend else middle
        at += lean * half * 0.7 * q * q
        hanging = max(0, (way - 62) * ARC)
        wave = 2 * math.pi * hanging / WAVE + phase
        loose = look["curl"] * smooth(hanging, 0, 0.35)
        off = mix(base, volume, smooth(way, 25, 88)) * smooth(way, ROOT - 26, ROOT + 26) - deep
        off += loose * 0.045 * math.sin(wave + 1.3)
        off += look["flare"] * 0.45 * smooth(hanging, 0, 1.4)
        curve = max(0, 1 - left / min(0.42, 0.6 * (finish - ROOT) * ARC))
        off += look["flip"] * 0.2 * curve**2 * (1 if look["flip"] > 0 else min(1, volume / 0.12 + 0.5))
        reach.append((way, at, slim, off, loose * 0.075 * math.cos(wave), smooth(way, 30, 75)))
    outer, inner, line = [], [], []
    for way, at, slim, off, aside, ridge in reach:
        outer.append([])
        inner.append([])
        # On the head a lock is filled down to the cap. Below it, only as thick as itself.
        fill = smooth(way, 88, 108)
        for j in range(COLUMNS + 1):
            u = -1 + 2 * j / COLUMNS
            a = at + u * half * slim * OVERLAP
            round_ = math.sqrt(max(0, 1 - u * u))
            high = off + bulge * ridge * (round_ - 0.45) * (0.35 + 0.65 * slim)
            low = mix(min(high - 0.008, under * 0.7), high - 0.01 - 0.6 * bulge * round_ * slim, fill)
            for grid, value in ((outer, high), (inner, low)):
                x, y, z = field.spot(a, way, value)
                turn = math.radians(a)
                grid[-1].append([x + aside * math.cos(turn), y + aside * math.sin(turn), z])
        line.append(outer[-1][COLUMNS // 2])
    behind = look["behind"]
    if field.zs and stop < field.zs[0]:
        for j in range(COLUMNS + 1):
            moves = pushed(field, [row[j] for row in inner if row], behind, CLEAR)
            if not any(moves):
                continue
            for i, move in enumerate(moves):
                outer[i][j][1] += move
                inner[i][j][1] += move
    return (*shell(outer, inner), [list(row[COLUMNS // 2]) for row in outer])


def zone(field, look, start, end, base, under, seed, bend=None, lined=True):
    """Locks side by side, in one or more layers. Upper layers are shorter and stand out more.

    A lining of shorter, wide locks closes the view between the tips.
    """
    dice, pieces = random.Random(seed), []
    bottom = field.height(look["length"])
    if lined and look["sharp"] > 0.15:
        count = look["locks"] + 1
        size = (end - start) / count
        short = bottom + min(0.4 * size * math.pi / 180 * look["sharp"], 0.3 * (1 - bottom))
        plain = look | dict(sharp=0.3 * look["sharp"], messy=0, volume=max(0.02, look["volume"] - 0.03))
        for i in range(count):
            a = start + i * size
            slope = look.get("slope", 0) * 0.3 * (i + 0.5) / count
            pieces.append(lock(field, plain, a, a + size, short - slope, base, dice, under, 0.012, 0))
    for layer in range(look["layers"]):
        count = look["locks"] + (layer % 2 if look["locks"] > 1 else 0)
        stop = bottom + layer * 0.24 * (1.02 - bottom)
        sizes = [1 + 0.5 * look["messy"] * dice.uniform(-1, 1) for _ in range(count)]
        edges, total = [start], sum(sizes)
        for size in sizes:
            edges.append(edges[-1] + (end - start) * size / total)
        # Uneven locks are shorter. The longest one still ends where it was asked to.
        lacks = [dice.random() for _ in range(count)]
        for i in range(count):
            here = stop + look["messy"] * 0.2 * (lacks[i] - min(lacks)) * min(1, 1.1 - bottom)
            slope = look.get("slope", 0) * 0.3 * (abs((edges[i] + edges[i + 1]) / 2 - start) / (end - start))
            deep = 0.012 * ((i + layer) % 2)
            pieces.append(
                lock(field, look, edges[i], edges[i + 1], here - slope, base, dice, under, deep, layer, bend)
            )
    return pieces


def bangs(field, look, opening, base, under):
    """Fringe over the forehead: straight down, swept to one side, or open at a part."""
    edge = opening + 7
    if look["part"] is None:
        turn = 26 * look["sweep"]
        bend = lambda a, q: a + turn * (q * q - 0.35)  # noqa: E731
        return zone(field, look, -edge, edge, base, under, 11, bend, False)
    middle, gap = 40 * look["part"], 4 + 24 * abs(look["sweep"])
    pieces = []
    for side in (1, -1):
        low, high = sorted((middle + side * gap, side * edge))
        if (side * edge - middle) * side <= gap + 5:
            continue
        share = (high - low) / (2 * edge)
        one = look | dict(locks=max(1, round(look["locks"] * share)))
        # Locks start together at the part and spread on their way down.
        bend = lambda a, q: middle + (a - middle) * mix(0.25, 1, smooth(q, 0.1, 0.95))  # noqa: E731, B023
        pieces += zone(field, one, low, high, base, under, 11 + side, bend, False)
    return pieces


def tube(path, radii, turn=0.0, sides=10, flat=1.0):
    """Closed round skin along a path, for tails. Ends in a point where the radius is 0."""
    rings, points, faces = [], [], []
    normal = None
    for i, (p, r) in enumerate(zip(path, radii)):
        a, b = path[max(i - 1, 0)], path[min(i + 1, len(path) - 1)]
        way = [y - x for x, y in zip(a, b)]
        size = math.hypot(*way) or 1
        way = [v / size for v in way]
        if normal is None:
            normal = [0, 0, 1] if abs(way[2]) < 0.8 else [1, 0, 0]
        dot = sum(a * b for a, b in zip(normal, way))
        normal = [n - dot * w for n, w in zip(normal, way)]
        size = math.hypot(*normal) or 1
        normal = [v / size for v in normal]
        other = [
            way[1] * normal[2] - way[2] * normal[1],
            way[2] * normal[0] - way[0] * normal[2],
            way[0] * normal[1] - way[1] * normal[0],
        ]
        if r <= 0:
            rings.append([len(points)] * sides)
            points.append(list(p))
            continue
        rings.append(list(range(len(points), len(points) + sides)))
        for j in range(sides):
            c, s = math.cos(turn + 2 * math.pi * j / sides) * r, math.sin(turn + 2 * math.pi * j / sides) * r * flat
            points.append([p[k] + c * normal[k] + s * other[k] for k in range(3)])
    for low, high in zip(rings, rings[1:]):
        for j in range(sides):
            k = (j + 1) % sides
            loop = list(dict.fromkeys([low[j], low[k], high[k], high[j]]))
            if len(loop) > 2:
                faces.append(loop)
    if len(set(rings[0])) > 1:
        faces.append(rings[0][::-1])
    if len(set(rings[-1])) > 1:
        faces.append(rings[-1])
    return points, faces


def curve(rows, steps=8):
    """Catmull-Rom through every row."""
    out = []
    for i in range(len(rows) - 1):
        a, b, c, d = (rows[min(max(k, 0), len(rows) - 1)] for k in (i - 1, i, i + 1, i + 2))
        for step in range(steps):
            t = step / steps
            out.append([
                (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t**2 + (3 * q - p - 3 * r + s) * t**3) / 2
                for p, q, r, s in zip(a, b, c, d)
            ])  # fmt: skip
    return out + [list(rows[-1])]


def tail(field, look, side, volume):
    """A tied bundle of locks that leaves the head, bends over and falls. Returns pieces and ties."""
    around = 180 - side * look["around"]
    thick = look["thickness"] / 2
    height = {"high": 0.82, "middle": 0.55, "low": 0.25}.get(look["height"], look["height"])
    down = field.down(around, height, volume)
    root, out = field.spot(around, down, volume - 0.02, hug=True), field.spot(around, down, volume + 1, hug=True)
    away = [b - a for a, b in zip(root, out)]
    size = math.hypot(*away)
    away = [v / size for v in away]
    flat = math.hypot(away[0], away[1]) or 1
    level = [away[0] / flat, away[1] / flat]
    end = min(field.height(look["length"]), height - 0.12)
    widest = math.hypot(*field.spot(around, 90, volume)[:2])
    start = math.hypot(root[0], root[1])
    # Horizontal way from the axis where the tail falls, clear of the hair on the head
    fall = max(widest + thick * 0.6, start + thick * 0.8) + 0.25 * look["lift"]
    ways = [
        [*root],
        [root[0] + away[0] * 0.06, root[1] + away[1] * 0.06, root[2] + away[2] * 0.06],
        [level[0] * mix(start, fall, 0.75), field.depth * 0.3 + level[1] * mix(start, fall, 0.75),
         root[2] + away[2] * 0.06 + 0.02 + 0.4 * look["lift"]],
    ]  # fmt: skip
    crest = ways[-1][2]
    for share in (0.22, 0.45, 0.7, 1):
        spread = fall * (1 + 0.06 * math.sin(math.pi * share)) + 0.45 * look["flare"] * share * smooth(crest - end, 0, 1.6)
        ways.append([level[0] * spread, field.depth * 0.3 + level[1] * spread, mix(crest, end, share)])
    path = curve(ways, 7 if crest - end < 1.2 else 11)
    long, total = [0.0], 0.0
    for a, b in zip(path, path[1:]):
        total += math.dist(a, b)
        long.append(total)
    tie = math.dist(ways[0], ways[1])
    moves = pushed(field, path, look["behind"], thick * 0.85 + CLEAR)
    path = [[x, y + m, z] for (x, y, z), m in zip(path, moves)]
    dice, pieces, count = random.Random(31), [], look["locks"]
    for i in range(count):
        turn = 2 * math.pi * i / count + 0.4
        short = 0.16 * total * (dice.uniform(0, 1) * (0.3 + look["messy"]) if i else 0)
        phase = 0.35 * i + dice.uniform(0, 3) * look["messy"]
        rows, radii = [], []
        for (x, y, z), way in zip(path, long):
            if way > total - short + 1e-6:
                break
            q = way / (total - short)
            belly = along([(0, 0.42), (tie / total, 0.3), (tie / total + 0.16, 0.92), (0.5, 1), (1, 0.8)], q)
            slim = 1 - look["sharp"] * (1 - min(1, (1 - q) / 0.5) ** 0.7)
            r = thick * belly * (slim if q < 1 else 0)
            ring = r * (0.5 if count > 1 else 0) * smooth(q, 0, 0.2)
            hang = max(0, way - tie)
            wave = 2 * math.pi * hang / WAVE + phase
            loose = look["curl"] * smooth(hang, 0, 0.4) * 0.09
            flick = look["flip"] * 0.22 * smooth(q, 0.6, 1) ** 1.5
            c, s = math.cos(turn) * ring + loose * math.cos(wave), math.sin(turn) * ring + loose * math.sin(wave) + flick
            rows.append([x - level[1] * c + level[0] * s, y + level[0] * c + level[1] * s, z])
            radii.append(r * (0.72 if count > 1 else 1))
        if look["sharp"] < 0.15 or radii[-1] > 0:
            radii[-1] = max(radii[-1], 0) if look["sharp"] >= 0.15 else radii[-2] * 0.5
        else:
            radii[-1] = 0
        pieces.append((*tube(rows, radii, turn), rows))
    middle = [mix(a, b, 0.85) for a, b in zip(ways[0], ways[1])]
    ring = [[m + a * d for m, a in zip(middle, away)] for d in (-0.035, -0.02, 0.02, 0.035)]
    size = thick * 0.5 + 0.02
    return pieces, tube(ring, [size * 0.7, size, size, size * 0.7], sides=16)


def build(field, hair):
    """Zone name to dict(pieces=[(points, faces, middle line)], ties=[(points, faces)])."""
    volume, out = hair["cap"]["volume"], {}
    locks = {n: hair.get(n) for n in ("bangs", "left", "right", "back")}
    eyes, opening = field.marks["eyes"], hair["cap"]["opening"]
    wide = [z["volume"] for z in (locks["left"], locks["right"]) if z] or [volume]
    edge = field.edge(opening, eyes, max(wide))
    under = max(0.02, 0.6 * volume)
    part = locks["bangs"]["part"] if locks["bangs"] else hair["cap"]["part"]
    spec = hair["cap"] | dict(covered=any(locks.values()), part=part)
    out["cap"] = dict(pieces=[(*cap(field, spec, edge), [])], ties=[])
    if spec["spikes"]:
        out["cap"]["pieces"] += tufts(field, spec)
    if locks["bangs"]:
        look = locks["bangs"] | dict(behind=False)
        out["bangs"] = dict(pieces=bangs(field, look, edge, volume, under), ties=[])
    for name, sign in (("left", 1), ("right", -1)):
        if locks[name]:
            look = locks[name] | dict(behind=False)
            # Locks overlap their borders, but the hair should begin exactly beside the face.
            half = (BACK + 8 - edge) / 2 / look["locks"]
            first = edge + (OVERLAP - 1) * half
            out[name] = dict(pieces=zone(field, look, first, BACK + 8, volume, under, 21), ties=[])
            if sign < 0:
                out[name]["pieces"] = [mirror(p) for p in out[name]["pieces"]]
    if locks["back"]:
        first = BACK if locks["left"] or locks["right"] else BACK - 14
        look = locks["back"] | dict(behind=True)
        out["back"] = dict(pieces=zone(field, look, first, 360 - first, volume, under, 41), ties=[])
    if hair.get("tails"):
        look = hair["tails"] | dict(behind=True)
        rows = [tail(field, look, side, volume) for side in ((1, -1) if look["count"] == 2 else (0,))]
        out["tails"] = dict(pieces=[p for r in rows for p in r[0]], ties=[r[1] for r in rows] if look["tie"] else [])
    return out


def mirror(piece):
    points, faces, line = piece
    turn = lambda rows: [[-x, y, z] for x, y, z in rows]  # noqa: E731
    return turn(points), [f[::-1] for f in faces], turn(line)
