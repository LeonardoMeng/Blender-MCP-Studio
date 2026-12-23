# SPDX-License-Identifier: MIT
"""What a shaping script can use inside Blender. shaping_guide.md describes it for the client.

Metres, Z up, floor at 0, the character faces -Y and its left is +X. Shapes are made in the pose of the
reference, with the arms lowered, and stored in the T pose of the skeleton.
"""

import json
import math

import bpy
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt
from mathutils.kdtree import KDTree
import numpy as np

from _blender_body import PAWS, crown, head_size, is_animal, linear, shape as evaluated, turned
from _blender_outer import OUTLINE

ZONES = ("cap", "bangs", "left", "right", "back", "tails")


NEAR = 0.06  # Difference of a color that still counts as background


class ScriptError(ValueError):
    """Something the script can correct."""


def rgb(text):
    if not isinstance(text, str) or len(text) != 7 or text[0] != "#":
        raise ScriptError(f"Write colors like '#4c599e', not {text!r}")
    return np.array([int(text[i : i + 2], 16) for i in (1, 3, 5)], dtype=np.float32) / 255


def curve(points, steps=8, closed=False):
    """A smooth way through all points, any number of columns."""
    p = np.asarray(points, float)
    n = len(p)
    if n < 3:
        return p
    out = []
    for i in range(n if closed else n - 1):
        near = [(i + k) % n if closed else min(max(i + k, 0), n - 1) for k in (-1, 0, 1, 2)]
        a, b, c, d = p[near]
        t = (np.arange(steps) / steps)[:, None]
        out.append(b + t * ((c - a) + t * ((2 * a - 5 * b + 4 * c - d) + t * (3 * (b - c) + d - a))) / 2)
    return np.concatenate(out if closed else [*out, p[-1:]])


def along(values, count):
    """Spread a number or a list of numbers over count places."""
    v = np.atleast_1d(np.asarray(values, float))
    return np.interp(np.linspace(0, 1, count), np.linspace(0, 1, len(v)), v) if len(v) > 1 else np.full(count, v[0])


def even(path, count):
    """The same way with evenly spaced points."""
    p = np.asarray(path, float)
    far = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    if far[-1] <= 0:
        raise ScriptError("A path needs at least two different points")
    spots = np.linspace(0, far[-1], count)
    return np.stack([np.interp(spots, far, p[:, k]) for k in range(p.shape[1])], axis=1)


def flood(near):
    """The part of a mask that hangs together with the border of the picture."""
    out = np.zeros_like(near)
    out[0], out[-1], out[:, 0], out[:, -1] = near[0], near[-1], near[:, 0], near[:, -1]
    while True:
        more = out.copy()
        for axis in (0, 1):
            for step in (1, -1):
                # Runs of the mask are filled in one go by carrying the last start along the axis.
                a, m = (np.flip(more, axis), np.flip(near, axis)) if step < 0 else (more, near)
                a, m = (a.T, m.T) if axis == 0 else (a, m)
                count = np.arange(m.shape[1])
                wall = np.maximum.accumulate(np.where(m, -1, count), axis=1)
                seed = np.maximum.accumulate(np.where(a & m, count, -1), axis=1)
                filled = m & (seed > wall)
                filled = filled.T if axis == 0 else filled
                more |= np.flip(filled, axis) if step < 0 else filled
        if (more == out).all():
            return out
        out = more


class Canvas:
    """A picture to paint on. Places are given in the units of box, with y running down."""

    def __init__(self, kit, box, view, size, color, behind=None):
        x0, y0, x1, y1 = map(float, box)
        if x1 <= x0 or y1 <= y0:
            raise ScriptError("A canvas box is (left, top, right, bottom)")
        size = int(min(max(size, 16), 4096))
        self.kit, self.box, self.view = kit, (x0, y0, x1, y1), view
        self.zoom = size / max(x1 - x0, y1 - y0)
        self.wide, self.tall = (max(4, round(v * self.zoom)) for v in (x1 - x0, y1 - y0))
        self.x = (x0 + (np.arange(self.wide) + 0.5) * (x1 - x0) / self.wide).astype(np.float32)
        self.y = (y0 + (np.arange(self.tall) + 0.5) * (y1 - y0) / self.tall).astype(np.float32)
        self.pixels = np.ones((self.tall, self.wide, 3), np.float32)
        self.made, self.color, self.behind = None, color, behind
        self.fill(color)

    def _color(self, color, x, y, sideways=False):
        """One color, or a run of colors [(place, color), ...] down the picture or across it."""
        if isinstance(color, str):
            return rgb(color)
        stops = sorted(color, key=lambda s: s[0])
        spots, paints = [float(s[0]) for s in stops], np.array([rgb(s[1]) for s in stops])
        place = x if sideways else y
        return np.stack([np.interp(place, spots, paints[:, k]) for k in range(3)], axis=-1).astype(np.float32)

    def fill(self, color, sideways=False):
        x, y = np.meshgrid(self.x, self.y)
        self.pixels[:] = self._color(color, x, y, sideways)
        return self

    def _window(self, points, pad):
        low, high = points.min(0) - pad, points.max(0) + pad
        a, b = np.searchsorted(self.x, [low[0], high[0]])
        c, d = np.searchsorted(self.y, [low[1], high[1]])
        return (slice(c, d), slice(a, b)), *np.meshgrid(self.x[a:b], self.y[c:d])

    def _lay(self, window, x, y, cover, color, sideways=False):
        if cover.size:
            paint, cover = self._color(color, x, y, sideways), cover[..., None].astype(np.float32)
            self.pixels[window] += (paint - self.pixels[window]) * cover

    def _cover(self, inside, soft):
        """Distance inside an edge as coverage, one pixel wide or as soft as wanted."""
        width = max(1 / self.zoom, soft)
        return np.clip(inside / width + 0.5, 0, 1)

    def area(self, points, color=None, smooth=False, edge=None, width=1.0, soft=0.0, alpha=1.0, sideways=False):
        """A filled outline. smooth curves through the points, edge draws the outline too."""
        p = np.asarray(points, float)
        p = curve(p, 6, closed=True) if smooth else p
        if len(p) < 3:
            raise ScriptError("An area needs 3 or more points")
        window, x, y = self._window(p, soft + width + 2 / self.zoom)
        if not x.size:
            return self
        near, inside = np.full(x.shape, np.inf, np.float32), np.zeros(x.shape, bool)
        for (ax, ay), (bx, by) in zip(p, np.roll(p, -1, axis=0)):
            dx, dy = bx - ax, by - ay
            size = dx * dx + dy * dy
            if size < 1e-12:
                continue
            t = np.clip(((x - ax) * dx + (y - ay) * dy) / size, 0, 1)
            near = np.minimum(near, (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2)
            if ay != by:
                inside ^= ((ay > y) != (by > y)) & (x < ax + (y - ay) * dx / dy)
        away = np.sqrt(near)
        if color is not None:
            self._lay(window, x, y, self._cover(np.where(inside, away, -away), soft) * alpha, color, sideways)
        if edge:
            self._lay(window, x, y, self._cover(width / 2 - away, 0) * alpha, edge)
        return self

    def oval(self, x, y, rx, ry, color=None, turn=0.0, **look):
        a, r = np.linspace(0, 2 * np.pi, 48, endpoint=False), math.radians(turn)
        u, v = rx * np.cos(a), ry * np.sin(a)
        spots = np.stack([x + u * math.cos(r) - v * math.sin(r), y + u * math.sin(r) + v * math.cos(r)], axis=1)
        return self.area(spots, color, **look)

    def line(self, points, width, color, smooth=True, taper=False, soft=0.0, alpha=1.0):
        """width is one number, or a list along the line. taper makes both ends pointed."""
        p = np.asarray(points, float)
        p = curve(p) if smooth else p
        half = along(width, len(p)) / 2
        if taper:
            half = half * np.sin(np.pi * np.linspace(0.04, 0.96, len(p))) ** 0.6
        window, x, y = self._window(p, half.max() + soft + 2 / self.zoom)
        if not x.size:
            return self
        best = np.full(x.shape, -np.inf, np.float32)
        for (ax, ay), (bx, by), a, b in zip(p, p[1:], half, half[1:]):
            dx, dy = bx - ax, by - ay
            size = dx * dx + dy * dy
            if size < 1e-12:
                continue
            t = np.clip(((x - ax) * dx + (y - ay) * dy) / size, 0, 1)
            best = np.maximum(best, a + (b - a) * t - np.hypot(x - ax - t * dx, y - ay - t * dy))
        self._lay(window, x, y, self._cover(best, soft) * alpha, color)
        return self

    def picture(self, points=None, alpha=1.0, soft=0.0):
        """Copy the reference picture, everywhere or inside an outline. Needs a canvas with a view."""
        if not self.view:
            raise ScriptError("Only a canvas with a view knows its place in the reference picture")
        source = self.kit.picture(self.view)
        tall, wide = source.shape[:2]
        rows = np.clip(self.y - 0.5, 0, tall - 1.001)
        columns = np.clip(self.x - 0.5, 0, wide - 1.001)
        r, c = rows.astype(int), columns.astype(int)
        fr, fc = (rows - r)[:, None, None], (columns - c)[None, :, None]
        get = lambda i, j: source[np.ix_(i, j)]  # noqa: E731
        seen = (get(r, c) * (1 - fc) + get(r, c + 1) * fc) * (1 - fr) + (get(r + 1, c) * (1 - fc) + get(r + 1, c + 1) * fc) * fr
        cover = np.ones((self.tall, self.wide), np.float32)
        if points is not None:
            mask = Canvas(self.kit, self.box, None, max(self.wide, self.tall), "#000000")
            cover = mask.area(points, "#ffffff", soft=soft).pixels[..., 0]
        self.pixels += (seen.astype(np.float32) - self.pixels) * (cover * alpha)[..., None]
        return self

    def other(self):
        """Paint for the side that the view does not see: behind, or the first color without what was drawn."""
        if self.behind is None:
            self.behind = Canvas(self.kit, self.box, self.view, 256, self.color)
        return self.behind

    def away(self, shape):
        """Which faces look away from the view."""
        axis, sign = dict(front=(1, 1), back=(1, -1)).get(self.view) or (0, -self.kit.sight("side")["sign"])
        out = []
        for f in shape.faces:
            p = shape.points[list(f)]
            q = np.roll(p, -1, axis=0)
            normal = np.cross(p - p[0], q - p[0]).sum(0)
            out.append(normal[axis] * sign > 0.05 * np.linalg.norm(normal))
        return np.array(out)

    def uv(self, points):
        """Where each point lies on this canvas, seen from its view."""
        x, y = self.kit.pixel(self.view, points)
        x0, y0, x1, y1 = self.box
        return np.clip(np.stack([(x - x0) / (x1 - x0), 1 - (y - y0) / (y1 - y0)], axis=1), 0, 1)

    def image(self, name):
        if self.made is None:
            self.made = bpy.data.images.new(name, self.wide, self.tall, alpha=False)
            flat = np.ones((self.tall, self.wide, 4), np.float32)
            flat[..., :3] = np.clip(self.pixels[::-1], 0, 1)
            self.made.pixels.foreach_set(flat.ravel())
            self.made.pack()
        return self.made


class Shape:
    """Points, faces and a place on the paint for every face corner."""

    def __init__(self, points, faces, uv=None, lines=()):
        self.points = np.asarray(points, float).reshape(-1, 3)
        self.faces = [tuple(int(v) for v in f) for f in faces]
        if uv is None:
            uv = np.zeros((len(self.points), 2))
        if isinstance(uv, np.ndarray) or len(uv) != len(self.faces) or np.ndim(uv[0]) != 2:
            table = np.asarray(uv, float).reshape(-1, 2)
            uv = [[tuple(table[v]) for v in f] for f in self.faces]
        self.uv, self.lines = list(uv), [np.asarray(x, float) for x in lines]
        self.weights = None

    def __add__(self, other):
        n = len(self.points)
        out = Shape(
            np.concatenate([self.points, other.points]),
            self.faces + [tuple(v + n for v in f) for f in other.faces], None, self.lines + other.lines,
        )  # fmt: skip
        out.uv = self.uv + other.uv
        if self.weights and other.weights:
            out.weights = self.weights + other.weights
        return out

    __radd__ = lambda self, other: self if other == 0 else NotImplemented  # noqa: E731  so that sum() works

    def _with(self, points, lines, turned=False):
        out = Shape(points, [f[::-1] for f in self.faces] if turned else self.faces, None, lines)
        out.uv = [list(u)[::-1] for u in self.uv] if turned else list(self.uv)
        out.weights = self.weights
        return out

    def only(self, keep):
        """Some of the faces. All points stay, so that both halves fit together."""
        chosen = [i for i, k in enumerate(keep) if k]
        out = Shape(self.points, [self.faces[i] for i in chosen], None, self.lines)
        out.uv, out.weights = [self.uv[i] for i in chosen], self.weights
        return out

    def move(self, x=0, y=0, z=0):
        way = np.array([x, y, z], float)
        return self._with(self.points + way, [p + way for p in self.lines])

    def scale(self, x, y=None, z=None, about=(0, 0, 0)):
        by, home = np.array([x, x if y is None else y, x if z is None else z], float), np.asarray(about, float)
        put = lambda p: (p - home) * by + home  # noqa: E731
        return self._with(put(self.points), [put(p) for p in self.lines], np.prod(by) < 0)

    def turn(self, axis, degrees, about=(0, 0, 0)):
        a, home = math.radians(degrees), np.asarray(about, float)
        i, j = dict(x=(1, 2), y=(2, 0), z=(0, 1))[axis.lower()]
        m = np.eye(3)
        m[i, i] = m[j, j] = math.cos(a)
        m[i, j], m[j, i] = -math.sin(a), math.sin(a)
        put = lambda p: (p - home) @ m.T + home  # noqa: E731
        return self._with(put(self.points), [put(p) for p in self.lines])

    def bend(self, change):
        """Move every point with a function that gets and returns an array of points."""
        return self._with(np.asarray(change(self.points.copy()), float), [np.asarray(change(p.copy()), float) for p in self.lines])

    def mirror(self):
        """The same on the other side of the body."""
        out = self.scale(-1, 1, 1)
        if self.weights:
            swap = lambda n: n.replace("left", "right", 1) if n.startswith("left") else n.replace("right", "left", 1) if n.startswith("right") else n  # noqa: E731
            out.weights = [{swap(b): w for b, w in row.items()} for row in self.weights]
        return out


def grid(points, wrap=False, caps=False, thick=0.0, flip=False):
    """A surface through rows of points, points[row][column]. wrap joins the last column to the first.

    The paint runs across the columns and down the rows. The front side is where the normals of a
    ring point outwards when it runs against the clock seen from above and the rows go upwards.
    """
    p = np.asarray(points, float)
    if p.ndim != 3 or p.shape[2] != 3 or min(p.shape[:2]) < 2:
        raise ScriptError("A grid needs 2 or more rows with the same number of 3D points")
    rows, columns = p.shape[:2]
    faces, uv, last = [], [], columns if wrap else columns - 1
    v = lambda i: 1 - i / (rows - 1)  # noqa: E731
    for i in range(rows - 1):
        for j in range(last):
            k = (j + 1) % columns
            loop = [i * columns + j, i * columns + k, (i + 1) * columns + k, (i + 1) * columns + j]
            spots = [(j / last, v(i)), ((j + 1) / last, v(i)), ((j + 1) / last, v(i + 1)), (j / last, v(i + 1))]
            faces.append(loop[::-1] if flip else loop)
            uv.append(spots[::-1] if flip else spots)
    flat = p.reshape(-1, 3)
    if wrap and caps:
        for i, back in ((0, True), (rows - 1, False)):
            loop = [i * columns + j for j in range(columns)]
            loop = loop[::-1] if back != flip else loop
            faces.append(loop)
            uv.append([(0.5, v(i))] * columns)
    if thick:
        side = np.zeros_like(flat)
        for loop in faces:
            a, b, c, d = flat[loop[0]], flat[loop[1]], flat[loop[2]], flat[loop[3]]
            side[loop] += np.cross(c - a, d - b)
        side /= np.maximum(np.linalg.norm(side, axis=1), 1e-12)[:, None]
        n, first = len(flat), list(zip(faces, uv))
        flat = np.concatenate([flat, flat - side * thick])
        edges = {}
        for loop, spots in first:
            faces.append([x + n for x in loop[::-1]])
            uv.append(list(spots)[::-1])
            for k in range(len(loop)):
                edges[loop[k], loop[(k + 1) % len(loop)]] = spots[k], spots[(k + 1) % len(loop)]
        for (a, b), (ua, ub) in edges.items():
            if (b, a) not in edges:
                faces.append([b, a, a + n, b + n])
                uv.append([ub, ua, ua, ub])
    return Shape(flat, faces, uv)


def lathe(profile, sides=72, wave=None, caps=True, smooth=True):
    """Rings from bottom to top or top to bottom. A row is (z, rx, ry) or (z, rx, ry, x, y).

    wave(angle, share) may return a factor for the radius, for folds. The angle is 0 in front and
    grows towards the character's left, the share runs from 0 at the first row to 1 at the last.
    """
    rows = [(*r, 0, 0)[:5] if len(r) == 3 else tuple(r) for r in profile]
    rows = curve(rows, 4) if smooth else rows
    angle = np.arange(sides) / sides * 2 * np.pi
    out = []
    for i, (z, rx, ry, x, y) in enumerate(rows):
        k = np.ones(sides) if wave is None else np.array([wave(a, i / max(1, len(rows) - 1)) for a in angle], float)
        out.append(np.stack([x + rx * k * np.sin(angle), y - ry * k * np.cos(angle), np.full(sides, float(z))], axis=1))
    return grid(out, wrap=True, caps=caps, flip=rows[0][0] > rows[-1][0])


def tube(path, width, thick=None, facing=None, sides=20, steps=48, smooth=True):
    """A closed skin along a path: locks of hair, limbs, ribbons, ropes.

    width and thick are full sizes, one number or a list along the path, 0 at an end makes a tip.
    facing is the direction the thin side looks to, one vector or one per path point.
    The paint runs from the start of the path (top) to its end (bottom).
    """
    p = np.asarray(path, float)
    look = None if facing is None else np.asarray(facing, float)
    if look is not None and look.ndim == 1:
        look = np.tile(look, (len(p), 1))
    if look is not None and len(look) != len(p):
        raise ScriptError("facing is one vector, or one for each point of the path")
    rows = p if look is None else np.concatenate([p, look], axis=1)
    rows = curve(rows) if smooth else rows
    far = np.r_[0, np.cumsum(np.linalg.norm(np.diff(rows[:, :3], axis=0), axis=1))]
    if far[-1] <= 0:
        raise ScriptError("A path needs at least two different points")
    spots = np.linspace(0, far[-1], steps)
    rows = np.stack([np.interp(spots, far, rows[:, k]) for k in range(rows.shape[1])], axis=1)
    p = rows[:, :3]
    w, t = along(width, steps) / 2, along(width if thick is None else thick, steps) / 2
    ahead = np.gradient(p, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1), 1e-12)[:, None]
    if look is None:
        # Carry one direction along the path so that a round tube does not twist.
        out = np.cross(ahead[0], (1, 0, 0) if abs(ahead[0][0]) < 0.9 else (0, 1, 0))
        normal = []
        for a in ahead:
            out = out - a * (out @ a)
            out = out / max(np.linalg.norm(out), 1e-12)
            normal.append(out)
        normal = np.array(normal)
    else:
        normal = rows[:, 3:] - ahead * (rows[:, 3:] * ahead).sum(1)[:, None]
        size = np.linalg.norm(normal, axis=1)
        if size.min() < 1e-6:
            raise ScriptError("facing runs along the path. Choose a direction across it")
        normal /= size[:, None]
    across = np.cross(ahead, normal)
    a = np.arange(sides) / sides * 2 * np.pi
    t = t * np.sqrt(np.clip(w / max(0.3 * w.max(), 1e-9), 0, 1))  # A tip is pointed in both directions
    w, t = np.maximum(w, 1e-5), np.maximum(t, 1e-5)
    rings = p[:, None] + across[:, None] * (np.cos(a)[None, :, None] * w[:, None, None])
    rings = rings + normal[:, None] * (np.sin(a)[None, :, None] * t[:, None, None])
    made = grid(rings, wrap=True, caps=True, flip=True)
    made.lines = [p]
    return made


def frill(path, width, out, waves=20, depth=None, thick=0.0, closed=False, detail=10):
    """A gathered strip of cloth with a scalloped free edge: headdress, hem, cuff, collar, lace.

    It is sewn on along the path and width is how far it stands off in the direction out, one vector or
    one per path point. waves is the number of folds and depth how far they rise, by default a third
    of the width. The paint runs from the seam (top) to the free edge (bottom), see folds.
    """
    p, look = np.asarray(path, float), np.asarray(out, float)
    look = np.tile(look, (len(p), 1)) if look.ndim == 1 else look
    if p.ndim != 2 or len(p) < 2 or len(look) != len(p):
        raise ScriptError("frill needs a path, and out as one vector or one for each point of the path")
    rows = curve(np.c_[p, look, along(width, len(p))], closed=closed)
    rows = np.concatenate([rows, rows[:1]]) if closed else rows
    waves, detail = max(2, int(waves)), max(4, int(detail))
    count = waves * detail + 1
    far = np.r_[0, np.cumsum(np.linalg.norm(np.diff(rows[:, :3], axis=0), axis=1))]
    if far[-1] <= 0:
        raise ScriptError("A path needs at least two different points")
    rows = np.stack([np.interp(np.linspace(0, far[-1], count), far, rows[:, k]) for k in range(7)], axis=1)
    p, w = rows[:, :3], rows[:, 6]
    ahead = np.gradient(p, axis=0)
    if closed:
        ahead[0] = ahead[-1] = p[1] - p[-2]
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1), 1e-12)[:, None]
    look = rows[:, 3:6] - ahead * (rows[:, 3:6] * ahead).sum(1)[:, None]
    size = np.linalg.norm(look, axis=1)
    if size.min() < 1e-6:
        raise ScriptError("out runs along the path. Choose the direction in which the frill stands off")
    look /= size[:, None]
    over = np.cross(ahead, look)
    lobe = np.abs(np.sin(np.pi * waves * np.linspace(0, 1, count)))
    rise = w / 3 if depth is None else along(depth, count)
    points = []
    for t in np.linspace(0, 1, 9):
        reach = w * t * (1 - 0.22 * t * (1 - lobe))
        points.append(p + look * reach[:, None] + over * (rise * t**0.7 * (lobe - 0.5))[:, None])
    points = np.array(points)
    return grid(points[:, :-1], wrap=True, thick=thick) if closed else grid(points, thick=thick)


def ball(center, radii, square=2.0, rows=36, columns=64):
    """An ellipsoid. square above 2 makes it boxier, as for a chibi head."""
    r = np.broadcast_to(np.asarray(radii, float), 3)
    power = lambda v: np.sign(v) * np.abs(v) ** (2 / square)  # noqa: E731
    a, b = np.linspace(-np.pi / 2 + 0.03, np.pi / 2 - 0.03, rows), np.arange(columns) / columns * 2 * np.pi
    out = [
        np.stack(
            [r[0] * power(math.cos(q)) * power(np.sin(b)), -r[1] * power(math.cos(q)) * power(np.cos(b)),
             np.full(columns, r[2] * power(math.sin(q)))], axis=1,
        ) for q in a
    ]  # fmt: skip
    return grid(np.array(out) + np.asarray(center, float), wrap=True, caps=True)


def cushion(outline, thick, origin=(0, 0, 0), right=(1, 0, 0), up=(0, 0, 1), smooth=True, detail=28, flat=False):
    """A flat outline with a rounded front and back: fins, bows, petals, badges, aprons.

    The outline is a list of (u, v) and lies at origin + u * right + v * up. thick is the full depth in
    the middle. flat keeps the depth up to the edge. bend() then curves it around the body.
    """
    p = np.asarray(outline, float)
    p = curve(p, 6, closed=True) if smooth else p
    if ((p * np.roll(p[:, ::-1] * (1, -1), -1, axis=0)).sum()) < 0:
        p = p[::-1]
    low, high = p.min(0), p.max(0)
    step = (high - low).max() / detail

    def reach(q):
        """Distance to the outline, below 0 outside."""
        a, b = p, np.roll(p, -1, axis=0)
        d = b - a
        t = np.clip(((q[:, None] - a) * d).sum(2) / np.maximum((d * d).sum(1), 1e-18), 0, 1)
        away = np.linalg.norm(q[:, None] - a - t[..., None] * d, axis=2).min(1)
        x, y = q[:, None, 0], q[:, None, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            hit = ((a[:, 1] > y) != (b[:, 1] > y)) & (x < a[:, 0] + (y - a[:, 1]) * d[:, 0] / d[:, 1])
        return np.where(hit.sum(1) % 2, away, -away)

    gx, gy = np.meshgrid(np.arange(low[0], high[0], step), np.arange(low[1], high[1], step))
    inner = np.stack([gx.ravel(), gy.ravel()], axis=1)
    inner = inner[reach(inner) > 0.35 * step]
    spots = np.concatenate([p, inner])
    made = delaunay_2d_cdt([Vector(s) for s in spots], [], [list(range(len(p)))], 1, 1e-7)
    flatten, loops = np.array([tuple(v) for v in made[0]]), [list(f) for f in made[2]]
    away = np.maximum(reach(flatten), 0)
    away[away < 1e-6 * max(high - low)] = 0
    deep = max(away.max(), 1e-9)
    height = np.where(away > 0, 1.0, 0.6) if flat else np.sqrt(np.maximum(0, 1 - (1 - away / deep) ** 2))
    right, up, origin = (np.asarray(x, float) for x in (right, up, origin))
    out = np.cross(right, up)
    out /= max(np.linalg.norm(out), 1e-12)
    base = origin + flatten[:, :1] * right + flatten[:, 1:] * up
    lift = out * (height * thick / 2)[:, None]
    n = len(base)
    rim = {(a, b) for f in loops for a, b in zip(f, f[1:] + f[:1])}
    rim = [(a, b) for a, b in rim if (b, a) not in rim]
    uv = (flatten - low) / np.maximum(high - low, 1e-12)
    faces = loops + [[v + n for v in f[::-1]] for f in loops] + [[b, a, a + n, b + n] for a, b in rim]
    # The outline runs against the clock seen from the side that right x up points to.
    return Shape(np.concatenate([base + lift, base - lift]), faces, np.concatenate([uv, uv]))


def melt(shapes, cell, soft=4):
    """One closed skin around several shapes that overlap, with rounded seams.

    cell is the size of its faces in metres. soft is how often the surface is smoothed.
    """
    shapes = [shapes] if isinstance(shapes, Shape) else list(shapes)
    if not shapes or not all(isinstance(s, Shape) for s in shapes):
        raise ScriptError("melt needs a list of shapes")
    whole = sum(shapes)
    size = np.ptp(whole.points, axis=0)
    cell = float(cell)
    if not cell > 0 or np.prod(size / cell + 4) > 4e8:
        raise ScriptError(f"melt: cell has to be a length in metres that fits the shape, such as {size.max() / 150:.4f}")
    mesh = bpy.data.meshes.new("melt")
    mesh.from_pydata([tuple(p) for p in whole.points], [], whole.faces)
    obj = bpy.data.objects.new("melt", mesh)
    bpy.context.scene.collection.objects.link(obj)
    try:
        grown = obj.modifiers.new("melt", "REMESH")
        grown.mode, grown.voxel_size, grown.adaptivity = "VOXEL", cell, 0
        if soft:
            even_ = obj.modifiers.new("soft", "SMOOTH")
            even_.factor, even_.iterations = 0.5, int(soft)
        seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        made = seen.to_mesh()
        flat = np.empty(len(made.vertices) * 3, np.float32)
        made.vertices.foreach_get("co", flat)
        faces = [tuple(f.vertices) for f in made.polygons]
        seen.to_mesh_clear()
    finally:
        bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(mesh)
    if not faces:
        raise ScriptError("melt: nothing is left. The shapes have to be closed and thicker than cell")
    return Shape(flat.reshape(-1, 3), faces)


def lift(mesh):
    """Let no normal point down. Light comes from above nearly everywhere, and a face would turn grey towards the chin.

    Drawings have the shade in the paint already. Exported files keep these normals, so it works with any light.
    """
    flat = np.empty(len(mesh.loops) * 3, np.float32)
    mesh.corner_normals.foreach_get("vector", flat)
    normals = flat.reshape(-1, 3).astype(float)
    down = normals[:, 2] < 0
    if down.any():
        level = np.linalg.norm(normals[:, :2], axis=1)
        normals[down, 1] -= np.where(level < 0.05, 0.05, 0)[down]  # Straight down has no side, so it looks ahead
        normals[down, 2] = 0
        normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-9)[:, None]
        mesh.normals_split_custom_set(normals.tolist())


def stand(arms):
    """How far the arms hang in the pose of the reference, from the T pose."""
    return [("leftUpperArm", "Y", arms), ("rightUpperArm", "Y", -arms)] if arms else []


class Kit:
    """The object called studio in a script."""

    grid, lathe, tube, frill, ball, cushion, curve, melt = map(
        staticmethod, (grid, lathe, tube, frill, ball, cushion, curve, melt)
    )
    Shape = Shape

    def __init__(self, rig, body, sheet, mounts, arms=0):
        self.rig, self.guide, self.sheet, self.mounts, self.arms = rig, body, sheet, mounts, arms
        points, self._faces = evaluated(body, bpy.context.evaluated_depsgraph_get())
        self.head = head_size(rig, points)  # Metres from chin to crown
        self.height, self.animal = crown(rig, points), is_animal(body)
        self._homes = {n: np.array(o.matrix_world.translation) for n, o in mounts.items()}
        turned(rig, stand(arms))
        points, _ = evaluated(body, bpy.context.evaluated_depsgraph_get())
        self._points = np.array([tuple(p) for p in points])
        self._spots = {n: np.array(o.matrix_world.translation) for n, o in mounts.items()}
        world, back = rig.matrix_world, rig.matrix_world.inverted()
        self._ways = {
            b.name: np.array(world @ b.matrix @ b.bone.matrix_local.inverted() @ back) for b in rig.pose.bones
        }
        turned(rig, [])
        names = {g.index: g.name for g in body.vertex_groups}
        self._weights = [{names[g.group]: g.weight for g in v.groups if g.weight > 1e-4} for v in body.data.vertices]
        self._pictures, self._masks, self.touched, self.removed = {}, {}, [], []

    # Places

    def bone(self, name):
        """Start and end of a bone."""
        if name not in self.rig.data.bones:
            raise ScriptError(f"No bone {name}. There are {', '.join(b.name for b in self.rig.data.bones if not b.name.startswith('sway_'))}")
        bone, way = self.rig.data.bones[name], Matrix(self._ways[name]) @ self.rig.matrix_world
        return np.array(way @ bone.head_local), np.array(way @ bone.tail_local)

    def mount(self, name):
        if name not in self.mounts:
            raise ScriptError(f"No mount {name}. There are {', '.join(sorted(self.mounts))}")
        return self._spots[name].copy()

    def _rest(self, points, weights):
        """Back from the pose of the reference to the T pose, as the weights will carry it."""
        names = sorted({b for row in weights for b in row})
        table = np.array([[row.get(b, 0) for b in names] for row in weights])
        table /= np.maximum(table.sum(1, keepdims=True), 1e-9)
        ways = np.linalg.inv(np.einsum("vb,bij->vij", table, np.array([self._ways[b] for b in names])))
        return np.einsum("vij,vj->vi", ways, np.c_[points, np.ones(len(points))])[:, :3]

    def sight(self, view):
        if not self.sheet:
            raise ScriptError("This needs a reference. Give one with the call")
        found = next((v for v in self.sheet if v["view"] == view), None)
        if not found:
            raise ScriptError(f"The reference has no view {view!r}, only {', '.join(v['view'] for v in self.sheet)}")
        return found | dict(size=self.height / (found["floor"] - found["crown"]))

    def at(self, view, x, y):
        """Pixels of a view to metres: (X, Z) for front and back, (Y, Z) for side."""
        v = self.sight(view)
        return (np.asarray(x, float) - v["middle"]) * v["size"] * v["sign"], (v["floor"] - np.asarray(y, float)) * v["size"]

    def pixel(self, view, points):
        v, p = self.sight(view), np.asarray(points, float)
        return p[:, v["axis"]] * v["sign"] / v["size"] + v["middle"], v["floor"] - p[:, 2] / v["size"]

    def size(self, pixels, view="front"):
        """A length in pixels as metres."""
        return np.asarray(pixels, float) * self.sight(view)["size"]

    def picture(self, view):
        """The reference as rows of pixels from the top, red green blue from 0 to 1."""
        file = self.sight(view)["file"]
        if file not in self._pictures:
            image = bpy.data.images.load(file)
            wide, tall = image.size
            flat = np.empty(wide * tall * 4, np.float32)
            image.pixels.foreach_get(flat)
            bpy.data.images.remove(image)
            flat = flat.reshape(tall, wide, 4)[::-1]
            self._pictures[file] = flat[..., :3] * flat[..., 3:] + 1 - flat[..., 3:]
        return self._pictures[file]

    def color(self, view, x, y, around=1):
        """The middle color near a pixel of the reference, as '#rrggbb'."""
        p, x, y = self.picture(view), round(x), round(y)
        near = p[max(0, y - around) : y + around + 1, max(0, x - around) : x + around + 1].reshape(-1, 3)
        if not len(near):
            raise ScriptError("This pixel is outside the picture")
        return "#" + "".join(f"{round(float(v) * 255):02x}" for v in np.median(near, axis=0))

    def runs(self, view, y, color=None, near=0.12):
        """Where a row of pixels shows the character, or only one color: [(first x, last x), ...]."""
        v, p = self.sight(view), self.picture(view)
        x0, y0, x1, y1 = (max(0, b) for b in v["box"])
        if not y0 <= round(y) < min(y1, len(p)):
            raise ScriptError(f"Row {y} is outside the box of the {view} view")
        if color:
            row = np.abs(p[round(y), x0:x1] - rgb(color)).max(1) < near
        else:
            if view not in self._masks:
                part = p[y0:y1, x0:x1]
                rim = np.concatenate([part[0], part[-1], part[:, 0], part[:, -1]])
                self._masks[view] = ~flood(np.abs(part - np.median(rim, axis=0)).max(2) < NEAR)
            row = self._masks[view][round(y) - y0]
        edge = np.flatnonzero(np.diff(np.r_[0, row.astype(int), 0]))
        return [(int(a) + x0, int(b) + x0 - 1) for a, b in zip(edge[::2], edge[1::2]) if b - a > 1]

    def canvas(self, box=(0, 0, 1, 1), view=None, size=1024, color="#ffffff", behind=None):
        if view:
            self.sight(view)
        return Canvas(self, box, view, size, color, behind)

    def folds(self, waves, color, line, edge=None, size=2048):
        """Paint for a frill with as many waves: lines between the folds, and a line along the free edge."""
        waves = max(2, int(waves))
        c = Canvas(self, (0, 0, waves, 1), None, max(size, 48 * waves), color)
        for k in range(waves + 1):
            c.line([(k, 1), (k, 0.5), (k, 0.12)], [0.16, 0.08, 0.02], line, smooth=False)
            if k < waves:
                c.line([(k + 0.5, 0.05), (k + 0.5, 0.4)], [0.07, 0.01], line, smooth=False, alpha=0.6)
        return c.line([(0, 0.98), (waves, 0.98)], 0.06, edge, smooth=False) if edge else c

    @staticmethod
    def rgb(color):
        """'#rrggbb' as red, green and blue from 0 to 1."""
        return rgb(color)

    @staticmethod
    def mix(a, b, share):
        """From color a to color b, for one share from 0 to 1 per point. Colors may already differ per point."""
        a, b = (rgb(c) if isinstance(c, str) else np.asarray(c, float) for c in (a, b))
        t = np.clip(np.asarray(share, float), 0, 1)[..., None]
        return a + (b - a) * t

    def dye(self, shape, change, size=None):
        """Color a shape by place in space, without seams: change gets points and returns their colors.

        Returns the shape with a paint of its own, ready for the list of studio.part.
        """
        if not isinstance(shape, Shape) or not shape.faces:
            raise ScriptError("dye needs a shape")
        faces = []
        for f in shape.faces:  # Four corners each. Larger faces are cut, and a triangle uses its last corner twice
            faces += [f] if len(f) <= 4 else [(f[0], *f[i : i + 3]) for i in range(1, len(f) - 1, 2)]
        corners = np.array([(*f, f[-1]) if len(f) == 3 else f for f in faces])
        # Faces that are close in space lie close in the picture, so that small versions of it stay right
        middle = shape.points[corners].mean(1)
        place = ((middle - middle.min(0)) / max(1e-9, np.ptp(middle, axis=0).max()) * 255).astype(np.int64)
        code = sum(((place[:, k] >> bit) & 1) << (3 * bit + k) for bit in range(8) for k in range(3))
        order = np.argsort(code, kind="stable")
        side = math.ceil(math.sqrt(len(faces)))
        size = int(min(4096, max(1024, 6 * side)) if size is None else min(max(int(size), 64), 4096))
        cell = min(64, size // side)
        if cell < 3:
            raise ScriptError(f"dye: {len(faces)} faces are too many. Melt with a larger cell")
        canvas = Canvas(self, (0, 0, 1, 1), None, size, "#808080")
        u, v = np.meshgrid(np.linspace(0, 1, cell), np.linspace(0, 1, cell))
        share = np.stack([(1 - u) * (1 - v), u * (1 - v), u * v, (1 - u) * v], axis=-1)  # Row, column, corner
        spots = np.empty((len(faces), 4, 2))
        ends = np.array([(0.5, 0.5), (cell - 0.5, 0.5), (cell - 0.5, cell - 0.5), (0.5, cell - 0.5)])
        for start in range(0, len(faces), 1 << 14):
            chosen = order[start : start + (1 << 14)]
            points = np.einsum("rck,fkx->frcx", share, shape.points[corners[chosen]])
            colors = np.asarray(change(points.reshape(-1, 3)), float)
            if colors.shape != (points.size // 3, 3) or not np.isfinite(colors).all():
                raise ScriptError("dye: the function has to return red, green and blue from 0 to 1 for every point")
            colors = colors.reshape(points.shape)
            for k, index in enumerate(chosen, start):
                y, x = (k // side) * cell, (k % side) * cell
                canvas.pixels[y : y + cell, x : x + cell] = colors[k - start]
                spots[index] = (ends + (x, y)) / size
        spots[..., 1] = 1 - spots[..., 1]
        uv = [[tuple(spots[i][k]) for k in range(len(f))] for i, f in enumerate(faces)]
        out = Shape(shape.points, faces, uv, shape.lines)
        out.weights = shape.weights
        return out, canvas

    # Parts

    def skin(self, *bones):
        """The surface of the guide body that belongs to these bones, already with its weights."""
        known = {b for row in self._weights for b in row}
        wrong = [b for b in bones if b not in known]
        if wrong or not bones:
            raise ScriptError(f"Name bones of the body, not {wrong}. There are {', '.join(sorted(known))}")
        owner = [max(row, key=row.get) if row else None for row in self._weights]
        faces = [f for f in self._faces if sum(owner[v] in bones for v in f) * 2 >= len(f)]
        used = {v: i for i, v in enumerate(sorted({v for f in faces for v in f}))}
        out = Shape(self._points[list(used)], [[used[v] for v in f] for f in faces])
        out.weights = [self._weights[v] for v in used]
        return out

    def _nearest(self, points, bones):
        """Weights of the guide body around each point, only of the given bones."""
        rows = [{b: w for b, w in row.items() if not bones or b in bones} for row in self._weights]
        chosen = [i for i, row in enumerate(rows) if sum(row.values()) > 0.25]
        if not chosen:
            raise ScriptError(f"The body has no weights for {', '.join(bones)}")
        tree = KDTree(len(chosen))
        for i in chosen:
            tree.insert(self._points[i], i)
        tree.balance()
        out = []
        for p in points:
            total = {}
            for _, i, away in tree.find_n(p, 6):
                near = 1 / (away + 0.01 * self.head) ** 2
                for bone, w in rows[i].items():
                    if self.animal and abs(p[0]) > 0.02 * self.head and bone.startswith("right" if p[0] > 0 else "left"):
                        continue  # The legs of a four-legged body stand close together
                    total[bone] = total.get(bone, 0) + w * near
            out.append(total or rows[tree.find(p)[1]])
        return out

    def _even(self, shape, weights):
        """Soften how weights change along a skin. Thighs and shoulders of an animal are part of its trunk, so they would crease."""
        names = sorted({b for row in weights for b in row})
        table = np.array([[row.get(b, 0) for b in names] for row in weights])
        table /= np.maximum(table.sum(1, keepdims=True), 1e-9)
        pairs = np.array(sorted({(min(a, b), max(a, b)) for f in shape.faces for a, b in zip(f, f[1:] + f[:1])}))
        count = np.bincount(pairs.ravel(), minlength=len(table))[:, None]
        edge = np.median(np.linalg.norm(shape.points[pairs[:, 0]] - shape.points[pairs[:, 1]], axis=1))
        still = (count[:, 0] == 0) | (table[:, [any(n in pair for pair in PAWS.values()) for n in names]].sum(1) > 0.5)
        for _ in range(min(60, round((0.05 * self.height / max(edge, 1e-9)) ** 2))):
            total = np.zeros_like(table)
            for k in range(len(names)):
                total[:, k] = np.bincount(pairs[:, 0], table[pairs[:, 1], k], len(table)) + np.bincount(pairs[:, 1], table[pairs[:, 0], k], len(table))
            table = np.where(still[:, None], table, 0.5 * table + 0.5 * total / np.maximum(count, 1))
        return [{b: w for b, w in zip(names, row) if w > 1e-4} for row in table.tolist()]

    def _skirt(self, points, base, top):
        """Below the hips cloth hangs from them, and each side goes a little with its leg."""
        low = points[:, 2].min()
        wide = max(1e-6, np.abs(points[:, 0]).max())
        out = []
        for p, old in zip(points, base):
            t = min(1.0, max(0.0, (top - p[2]) / max(1e-6, top - low)))
            if not t:
                out.append(old)
                continue
            s = min(1.0, max(0.0, 0.5 + p[0] / wide))
            s, leg = s * s * (3 - 2 * s), 0.5 * t
            row = {"hips": 1 - leg, "leftUpperLeg": leg * s, "rightUpperLeg": leg * (1 - s)}
            mix = min(1.0, t * 5)
            total = sum(old.values()) or 1
            for bone, w in old.items():
                row[bone] = row.get(bone, 0) * mix + (1 - mix) * w / total
            for bone in set(row) - set(old):
                row[bone] *= mix
            out.append(row)
        return out

    def remove(self, name):
        self._drop(name)
        self.removed.append(name)

    def _drop(self, name):
        for obj in list(bpy.context.scene.objects):
            if obj.type == "MESH" and obj is not self.guide and (obj.get("studio_part") or "").lower() == name.lower():
                mesh = obj.data
                bpy.data.objects.remove(obj)
                if not mesh.users:
                    bpy.data.meshes.remove(mesh)

    def _material(self, name, paint):
        if isinstance(paint, (list, tuple)):
            canvas = Canvas(self, (0, 0, 1, 1), None, 256, "#ffffff")
            canvas.wide, canvas.x = 8, canvas.x[:8]
            canvas.pixels = np.ones((canvas.tall, 8, 3), np.float32)
            paint = canvas.fill(paint)
        item = bpy.data.materials.new(name)
        item.use_nodes = True
        nodes, links = item.node_tree.nodes, item.node_tree.links
        shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Roughness"].default_value = 0.9
        shader.inputs["Specular IOR Level"].default_value = 0.1
        if isinstance(paint, Canvas):
            picture = nodes.new("ShaderNodeTexImage")
            picture.image = paint.image(name)
            links.new(picture.outputs["Color"], shader.inputs["Base Color"])
            nodes.active = picture
            item.diffuse_color = (*np.clip(paint.pixels.mean((0, 1)), 0, 1) ** 2.2, 1)
        else:
            rgb(paint)
            shader.inputs["Base Color"].default_value = item.diffuse_color = linear(paint)
        return item

    def part(self, name, shape, paint="#c8c8c8", on=None, wear=None, hair=None, hang=False, outline=0.0, line="#262654", smooth=50, shaded=False):
        """Put a shape on the character. A part with the same name is replaced.

        shape may also be a list of (shape, paint). Choose one way to follow the body:
        on = a mount: rigid. hair = a zone: hair, that swings with the sway plugin.
        wear = "body" or a list of bones: bends with the body. hang also lets it fall from the hips.
        Undersides stay as light as the paint, as in a drawing. shaded leaves them to the light.
        """
        if not isinstance(name, str) or not name.strip() or len(name) > 40:
            raise ScriptError("Give each part a short name")
        if sum(x is not None for x in (on, wear, hair)) != 1:
            raise ScriptError(f"{name}: choose one of on, wear or hair")
        if hair is not None and hair not in ZONES:
            raise ScriptError(f"{name}: hair is one of {', '.join(ZONES)}")
        if hang and wear is None:
            raise ScriptError(f"{name}: hang needs wear")
        if self.animal and (hang or hair):
            raise ScriptError(f"{name}: hang and hair are made for people. For an animal use wear='body', or on= a mount")
        pieces = shape if isinstance(shape, list) else [(shape, paint)]
        pieces = [x if isinstance(x, tuple) else (x, paint) for x in pieces]
        materials, slots, index, whole, waiting = [], {}, [], None, []
        for piece, color in pieces:
            if not isinstance(piece, Shape):
                raise ScriptError(f"{name}: expected a shape, got {type(piece).__name__}")
            waiting.append((piece, color, False))
            if isinstance(color, Canvas) and color.view and piece.faces:
                away = color.away(piece)
                if away.any():
                    seen = piece.only(~away)
                    waiting[-1:] = [(seen, color, False)] if seen.faces else []
                    waiting.append((piece.only(away), color.other(), bool(seen.faces)))
        for piece, color, joined in waiting:
            key = id(color) if isinstance(color, Canvas) else str(color)
            if key not in slots:
                slots[key] = len(materials)
                materials.append(self._material(f"{name} {len(materials) + 1}" if len(waiting) > 1 else name, color))
            if isinstance(color, Canvas) and color.view:
                table, seen = color.uv(piece.points), piece
                piece = seen._with(seen.points, seen.lines)
                piece.uv = [[tuple(table[v]) for v in f] for f in piece.faces]
            index += [slots[key]] * len(piece.faces)
            if joined:  # The other half of the piece before, on the same points
                first = len(whole.points) - len(piece.points)
                whole.faces = whole.faces + [tuple(v + first for v in f) for f in piece.faces]
                whole.uv = whole.uv + piece.uv
            else:
                whole = piece if whole is None else whole + piece
        if whole is None or not whole.faces:
            raise ScriptError(f"{name}: there is nothing to show")
        if not np.isfinite(whole.points).all():
            raise ScriptError(f"{name}: some points are not numbers")
        self._drop(name)

        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(p) for p in whole.points], [], whole.faces)
        layer = mesh.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", np.array([x for loop in whole.uv for spot in loop for x in spot], np.float32))
        for item in materials:
            mesh.materials.append(item)
        mesh.polygons.foreach_set("material_index", index)
        if len(whole.points) != len(mesh.vertices):
            raise ScriptError(f"{name}: broken faces")
        mesh.validate(verbose=False)
        mesh.shade_smooth()
        if smooth < 180:
            mesh.set_sharp_from_angle(angle=math.radians(smooth))
        if not shaded:
            lift(mesh)
        obj = bpy.data.objects.new(name, mesh)
        self.guide.users_collection[0].objects.link(obj)
        obj["studio_part"], obj["studio_shaped"] = name, True
        if outline:
            self._outline(obj, float(outline), line)
        spot = on or ("hair" if hair else None)
        if spot:
            self.mount(spot)
            home, bone = self._homes[spot], self.mounts[spot].parent_bone
            back = lambda p: self._rest(p, [{bone: 1.0}] * len(p)) - home  # noqa: E731
            mesh.vertices.foreach_set("co", back(whole.points).astype(np.float32).ravel())
            mesh.update()
            obj.parent = self.mounts[spot]
            bpy.context.view_layer.update()
            obj.matrix_world = Matrix.Translation(home)
            obj["studio_role"], obj["studio_mount"], obj["studio_mirrored"], obj["studio_source"] = "part", spot, False, "[]"
            if hair:
                obj["studio_hair"] = hair
                paths = whole.lines or (self._paths(whole.points) if hair != "cap" else [])
                if hair in ("left", "right"):
                    side = [np.mean(p[:, 0]) * (1 if hair == "left" else -1) for p in paths]
                    if min(side, default=1) < 0:
                        raise ScriptError(f"{name}: hair='{hair}' is for the character's own {hair}. Make a part for each side")
                lines = [(back(even(p, 12)) / self.head).round(4).tolist() for p in paths]
                obj["studio_strands"] = json.dumps(lines)
        else:
            obj["studio_role"] = "made"
            points = whole.points
            if callable(wear):
                weights = [dict(row) for row in wear(points)]
            elif whole.weights and wear == "body":
                weights = whole.weights
            else:
                bones = None if wear == "body" else [wear] if isinstance(wear, str) else list(wear)
                for bone in bones or ():
                    self.bone(bone)
                weights = [{bones[0]: 1.0}] * len(points) if bones and len(bones) == 1 else self._nearest(points, bones)
                if self.animal and not (bones and len(bones) == 1):
                    weights = self._even(whole, weights)
            if hang:
                top = float(self.bone("hips")[0][2] + self.bone("hips")[1][2]) / 2 if hang is True else float(hang)
                weights = self._skirt(points, weights, top)
                obj["studio_hang"] = top
            weights = self._bind(obj, weights)
            mesh.vertices.foreach_set("co", self._rest(points, weights).astype(np.float32).ravel())
            mesh.update()
        self.touched.append(name)
        return obj

    def _paths(self, points):
        """Ways down a shell of hair, so that it can swing like locks."""
        home, top, low = self._spots["hair"], points[:, 2].max(), points[:, 2].min()
        angle = np.degrees(np.arctan2(points[:, 0] - home[0], points[:, 1] - home[1]))  # 0 behind
        spots, out = np.linspace(*np.percentile(angle, [5, 95]), 5), []
        for spot in spots:
            row = []
            for z in np.linspace(top, low, 12):
                near = points[(np.abs(points[:, 2] - z) < (top - low) / 11)]
                apart = np.abs(np.degrees(np.arctan2(near[:, 0] - home[0], near[:, 1] - home[1])) - spot)
                if len(near) and apart.min() < 25:
                    row.append([*near[apart <= apart.min() + 8].mean(0)[:2], z])
            if len(row) > 1:
                out.append(np.array(row))
        return out

    def _bind(self, obj, weights):
        groups, bound = {}, []
        if len(weights) != len(obj.data.vertices):
            raise ScriptError(f"{obj.name}: give weights for every point")
        for index, row in enumerate(weights):
            top = sorted(((w, b) for b, w in row.items() if w > 1e-4), reverse=True)[:4]
            total = sum(w for w, _ in top)
            if not total:
                raise ScriptError(f"{obj.name}: point {index} follows no bone")
            bound.append({bone: w / total for w, bone in top})
            for w, bone in top:
                if bone not in groups:
                    self.bone(bone)
                    groups[bone] = obj.vertex_groups.new(name=bone)
                groups[bone].add([index], w / total, "REPLACE")
        obj.parent = self.rig
        obj.matrix_parent_inverse = self.rig.matrix_world.inverted()
        obj.modifiers.new("Armature", "ARMATURE").object = self.rig
        return bound

    def _outline(self, obj, width, color):
        """A dark shell behind the part, as in a drawing. Exported as geometry."""
        name = f"{OUTLINE} {color}"
        item = bpy.data.materials.get(name)
        if not item:
            item = self._material(name, color)
            item.use_backface_culling = True
        obj.data.materials.append(item)
        shell = obj.modifiers.new(OUTLINE, "SOLIDIFY")
        shell.thickness, shell.offset, shell.use_rim = width, 1, False
        shell.use_flip_normals = True
        shell.material_offset = len(obj.data.materials)
