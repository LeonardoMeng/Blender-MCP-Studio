# SPDX-License-Identifier: MIT
"""Names the places where a model differs from its reference, so that a client need not find them by eye.

Mean values hide what people see at once, such as an eye behind a lock of hair. This finds connected areas
with a wrong outline or color, and areas whose drawing differs, and tells which part of the model is there.
It only points at places. It does not change match and color, which stay comparable with earlier results.
"""

import bpy
import numpy as np

ACROSS = 100  # Cells along the taller side of a view
COLOR = 0.15  # Mean difference of red, green and blue that is seen at once
LEAST = 8  # Cells. Smaller spots are edges that lie a little apart
LINES = 0.045  # Contrast of drawn lines, folds and prints
HEAD = 2  # Faces and hair decide whether a character is recognised


def cells(picture, step):
    """Mean of each cell. Cuts off what does not fill one."""
    h, w = (v // step for v in picture.shape[:2])
    return picture[: h * step, : w * step].reshape(h, step, w, step, -1).mean((1, 3))


def shifted(values, y, x, empty):
    out = np.full_like(values, empty)
    h, w = values.shape[:2]
    out[max(0, y) : h + min(0, y), max(0, x) : w + min(0, x)] = values[max(0, -y) : h + min(0, -y), max(0, -x) : w + min(0, -x)]
    return out


NEAR = [(y, x) for y in (-1, 0, 1) for x in (-1, 0, 1)]


def lacking(one, other):
    """How far each cell is from the closest color around the same place in the other picture."""
    return np.min([np.abs(one - shifted(other, y, x, 9)).mean(2) for y, x in NEAR], axis=0)


def thick(mask):
    """Without thin rims, which only are outlines that lie a little apart."""
    small = np.min([shifted(mask, y, x, False) for y, x in NEAR], axis=0)
    return mask & np.max([shifted(small, y, x, False) for y, x in NEAR], axis=0)


def groups(mask):
    """Connected cells as lists of (row, column)."""
    left, out = {tuple(int(i) for i in c) for c in np.argwhere(mask)}, []
    while left:
        waiting, found = [left.pop()], []
        while waiting:
            y, x = waiting.pop()
            found.append((y, x))
            for b, a in NEAR:
                if (y + b, x + a) in left:
                    left.remove((y + b, x + a))
                    waiting.append((y + b, x + a))
        out.append(found)
    return out


def text(color):
    return "#" + "".join(f"{round(float(np.clip(v, 0, 1)) * 255):02x}" for v in color)


def fine(gray, cover, step):
    """Lines and folds without the slow change of color."""
    size = 4 * step + 1
    kernel = np.ones(size) / size
    blur = lambda p: np.apply_along_axis(np.convolve, 0, np.apply_along_axis(np.convolve, 1, p, kernel, "same"), kernel, "same")  # noqa: E731
    return np.where(cover, gray - blur(gray * cover) / np.maximum(blur(cover.astype(float)), 1e-3), 0)


def alike(a, b, reach):
    """Best agreement of two drawings when one may move a little, from -1 to 1."""
    best, inner = -1.0, a[reach:-reach, reach:-reach]
    one = inner - inner.mean()
    for y in range(-reach, reach + 1, 2):
        for x in range(-reach, reach + 1, 2):
            two = b[reach + y : b.shape[0] - reach + y, reach + x : b.shape[1] - reach + x]
            two = two - two.mean()
            best = max(best, float((one * two).sum() / max(1e-9, np.sqrt((one**2).sum() * (two**2).sum()))))
    return best


def find(drawn, seen, want, have, ground, chin, part_at):
    """Places in pixels of these pictures, worst first. part_at tells the part in front at a pixel."""
    step = max(3, round(max(drawn.shape[:2]) / ACROSS))
    full = [cells(m[..., None].astype(np.float32), step)[..., 0] for m in (want, have)]
    inside = [f > 0.6 for f in full]
    mean = [cells(p * m[..., None], step) / np.maximum(f, 1e-3)[..., None] for p, m, f in zip((drawn, seen), (want, have), full)]
    both = inside[0] & inside[1]
    apart = np.maximum(lacking(*mean), lacking(*mean[::-1])) * both
    found = []

    def add(kind, area, strength):
        rows, columns = np.array([c[0] for c in area]), np.array([c[1] for c in area])
        parts = []
        if kind != "missing":  # Ask where the model shows its usual color of this area, not on the odd edge
            shades = mean[1][rows, columns]
            usual = np.argsort(np.abs(shades - np.median(shades, axis=0)).sum(1), kind="stable")[: max(9, len(area) // 2)]
            chosen = usual[:: max(1, len(usual) // 12)]
            parts = [p for i in chosen if (p := part_at((columns[i] + 0.5) * step, (rows[i] + 0.5) * step))]
        else:  # The part may only lie elsewhere, so look for its color nearby
            wanted = np.median(mean[0][rows, columns], axis=0)
            like = np.argwhere(inside[1] & (np.abs(mean[1] - wanted).max(2) < 0.1))
            far = np.hypot(like[:, 0] - rows.mean(), like[:, 1] - columns.mean())
            reach = max(np.ptp(rows), np.ptp(columns)) + 6
            parts = [p for i in np.argsort(far, kind="stable")[:9] if far[i] < reach and (p := part_at((like[i, 1] + 0.5) * step, (like[i, 0] + 0.5) * step))]
        item = dict(
            kind=kind, part=max(set(parts), key=parts.count) if parts else None,
            box=[int(columns.min() * step), int(rows.min() * step), int((columns.max() + 1) * step), int((rows.max() + 1) * step)],
            score=strength * len(area) * (HEAD if (rows.mean() + 0.5) * step < chin else 1),
        )  # fmt: skip
        if kind != "extra":
            item["picture"] = text(np.median(mean[0][rows, columns], axis=0))
        if kind != "missing":
            item["model"] = text(np.median(mean[1][rows, columns], axis=0))
        found.append(item)

    for kind, mask, strength in (
        ("color", apart > COLOR, apart), ("missing", thick(inside[0] & ~(full[1] > 0.4)), None), ("extra", thick(inside[1] & ~(full[0] > 0.4)), None),
    ):  # fmt: skip
        for area in groups(mask):
            hole = kind == "missing" and np.abs(np.median([mean[0][c] for c in area], axis=0) - ground).max() < 0.03
            if len(area) >= LEAST and not hole:  # A ring of hair encloses some of the background
                add(kind, area, float(np.mean([strength[c] for c in area])) if strength is not None else 0.4)

    # Same color and outline, but another drawing: a pattern, folds, or the way a frill is made.
    gray = [fine(p.mean(2), m, step) for p, m in ((drawn, want), (seen, have))]
    size, reach, tiles = 7 * step, max(2, step // 2), []
    for top in range(0, drawn.shape[0] - size, size // 2):
        for left in range(0, drawn.shape[1] - size, size // 2):
            spot = slice(top, top + size), slice(left, left + size)
            if min(want[spot].mean(), have[spot].mean()) < 0.75 or cells(apart[..., None], 1)[top // step : (top + size) // step, left // step : (left + size) // step].max() > COLOR:
                continue
            a, b = gray[0][spot], gray[1][spot]
            strong = a.std(), b.std()
            if max(strong) < LINES:
                continue
            same = alike(a, b, reach)
            if same > 0.45:
                continue
            kind = "plainer" if strong[1] < 0.45 * strong[0] else "busier" if strong[0] < 0.45 * strong[1] else "drawing"
            tiles.append((max(strong) * (1 - same) * (HEAD if top + size / 2 < chin else 1), kind, left, top))
    taken = []
    for score, kind, left, top in sorted(tiles, reverse=True):
        if len(taken) < 4 and all(max(abs(left - a), abs(top - b)) >= size for a, b in taken):
            taken.append((left, top))
            found.append(dict(kind=kind, part=part_at(left + size / 2, top + size / 2), box=[left, top, left + size, top + size], score=score * 49))
    return sorted(found, key=lambda f: -f["score"])


class Parts:
    """Which visible part is in front at a pixel of an orthographic picture."""

    def __init__(self, place, size, scale):
        self.place, self.size, self.zoom = place, size, scale / max(size)
        self.graph = bpy.context.evaluated_depsgraph_get()

    def __call__(self, x, y):
        wide, tall = self.size
        start = self.place @ type(self.place.translation)(((x - wide / 2) * self.zoom, (tall / 2 - y) * self.zoom, 0))
        ahead = -self.place.to_3x3().col[2].normalized()
        for _ in range(24):
            hit, spot, _, index, obj, _ = bpy.context.scene.ray_cast(self.graph, start, ahead)
            if not hit:
                return None
            mesh = obj.evaluated_get(self.graph).data
            slot = mesh.polygons[index].material_index if index < len(mesh.polygons) else 0
            line = slot < len(mesh.materials) and mesh.materials[slot] and mesh.materials[slot].name.startswith("Studio outline")
            if obj.get("studio_part") and not obj.hide_render and not line:
                return obj["studio_part"]
            start = spot + ahead * 1e-4
        return None
