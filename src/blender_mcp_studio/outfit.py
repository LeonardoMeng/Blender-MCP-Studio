"""Clothes for the chibi body: which body faces each garment covers and how far it stands off.

A garment is a shell over body faces that takes over their weights, so sleeves bend with the arms.
Body topology never changes, so faces are chosen once here, whatever the body's parameters are.
Lengths are in head heights.
"""

from . import body

SIDES = ("left", "right")
FULL = (0, 99)
# Rows of body.cage. Torso: 1 hips, 2 waist, 5 armpit, 7 neck. Arm: 0 shoulder, 3 elbow, 6 wrist.
# Leg: 1 top, 4 knee, 6 mid shin. Foot goes on from there: 1 ankle, 3 floor.
SLEEVES = dict(sleeveless=0, short=2, long=5.5)
WAIST, HIPS = 2, 1  # Torso rows where the skirt starts, and from where it falls freely
OPTIONS = dict(
    top=(*SLEEVES, "none"),
    bottom=("skirt", "shorts", "pants", "none"),
    socks=("ankle", "knee", "none"),
    shoes=("shoes", "none"),
)


def _ramp(x, a, b, low, high):
    """low up to a, high from b on, straight in between."""
    return low + (high - low) * min(1, max(0, (x - a) / (b - a)))


def _top(length, _):
    end = SLEEVES[length]
    areas = {"torso": (1, 6.5)} | ({s + "Arm": (0, end) for s in SIDES} if end else {})

    def away(chart, row):
        if chart == "torso":
            return _ramp(row, 1, 2.5, 0.075, 0.04) if row < 5 else _ramp(row, 5, 6.5, 0.04, 0.03)
        return _ramp(row, 0.5, end, 0.035, 0.055)

    return areas, away


def _bottom(kind, _):
    end = 2.5 if kind == "shorts" else 6
    areas = {"torso": (0, WAIST)} | {s + "Leg": (0, end) for s in SIDES}
    if kind == "pants":
        areas |= {s + "Foot": (0, 0.5) for s in SIDES}
    return areas, lambda chart, row: 0.025 if chart == "torso" else _ramp(row, 1, end, 0.025, 0.045)


def _socks(length, options):
    leg = {s + "Leg": (4.5, 6) for s in SIDES} if length == "knee" else {}
    if options["shoes"] == "none":
        foot = {s + "Foot": (0 if leg else 0.5, 99) for s in SIDES} | {s + "Sole": FULL for s in SIDES}
    else:  # Ends inside the shoe, where the two would only get in each other's way
        foot = {s + "Foot": (0 if leg else 0.5, 1.5) for s in SIDES}
    return leg | foot, lambda chart, row: 0.014


def _shoes(*_):
    areas = {s + "Foot": (1, 99) for s in SIDES} | {s + "Sole": FULL for s in SIDES}
    return areas, lambda chart, row: 0.035


MAKERS = dict(top=_top, bottom=_bottom, socks=_socks, shoes=_shoes)


def _surface():
    """Chart, rows and corners of every face of the finished body."""
    base = body.cage(body.parameters())
    sub = body.Subdivision(len(base.points), base.faces)
    corners = body._corner_uv(base.uv)
    return [(base.charts[i // 4], loop, corners[i]) for i, loop in enumerate(sub.faces)]


def shell(surface, areas, away):
    """Covered faces and, per vertex, how far the cloth stands off."""
    faces, gaps = [], {}
    for chart, loop, corners in surface:
        rows = [v for _, v in corners]
        low, high = areas.get(chart, (1, 0))
        if not low <= sum(rows) / 4 <= high:
            continue
        faces.append(list(loop))
        for vertex, row in zip(loop, rows):
            gaps.setdefault(vertex, []).append(away(chart, row))
    return dict(faces=faces, away={str(v): sum(g) / len(g) for v, g in gaps.items()})


def _loops(surface):
    """Body vertices around the waist and the hips, starting at the back."""
    out = {}
    for name, wanted in (("waist", WAIST), ("hips", HIPS)):
        found = {}
        for chart, loop, corners in surface:
            if chart == "torso":
                found |= {u % body.N: v for v, (u, row) in zip(loop, corners) if row == wanted}
        out[name] = [found[u] for u in sorted(found)]
    return out


def build(options):
    """Plain data for the worker: one shell per garment, and body rings for a skirt."""
    if all(options[name] == "none" for name in MAKERS):
        raise ValueError("Every garment is none. Choose at least one")
    surface, out = _surface(), {}
    for name, make in MAKERS.items():
        kind = options[name]
        if kind == "none":
            continue
        out[name] = dict(color=options[name + "Color"])
        if kind == "skirt":
            out[name]["skirt"] = _loops(surface)
        else:
            out[name] |= shell(surface, *make(kind, options))
    return out
