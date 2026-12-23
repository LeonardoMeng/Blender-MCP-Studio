"""Stylized face for a smooth head: flat outlines per expression, without Blender.

Outlines lie in the front view. X is the character's left, Z is up from the chin, and one unit is the
height of the head. The worker lays them on the head surface. Every expression has the same
vertices, so the differences become shape keys.
"""

import math

EYE = (0.2, 0.36)  # Same place as the eye bones of the chibi body
COLUMNS, ROWS = 14, 6
NEUTRAL = dict(close=(0, 0), brow=0, tilt=0, width=0.06, curve=0.012, low=0, up=0)
# close: how far the lids go, per eye. The eyes only ever move along the way to closed, so an
# expression with close c is fully shut by adding blink at 1 - c.
EXPRESSIONS = {
    "blink": dict(close=(1, 1)),
    "blinkLeft": dict(close=(1, 0)),
    "blinkRight": dict(close=(0, 1)),
    "happy": dict(close=(0.25, 0.25), brow=0.025, width=0.1, curve=0.035, low=0.07),
    "angry": dict(close=(0.25, 0.25), brow=-0.035, tilt=-0.45, width=0.06, curve=-0.025),
    "sad": dict(close=(0.35, 0.35), brow=0.015, tilt=0.4, width=0.045, curve=-0.022),
    "surprised": dict(close=(-0.12, -0.12), brow=0.055, width=0.035, curve=0, low=0.045, up=0.03),
}
MATERIALS = ("eyeWhite", "eyeColor", "pupil", "lineColor", "mouthColor", "blushColor")
WHITE, IRIS, PUPIL, LINE, MOUTH, BLUSH = range(6)


def _strip(center, top, bottom):
    """Grid between two outlines given as height over u from -1 to 1. Never thinner than a hair."""
    x, half = center
    out = []
    for i in range(COLUMNS + 1):
        u = -math.cos(math.pi * i / COLUMNS)
        a, b = bottom(u), top(u)
        if b - a < 0.003:
            a, b = (a + b) / 2 - 0.0015, (a + b) / 2 + 0.0015
        out += [(x + half * u, a + (b - a) * j / ROWS) for j in range(ROWS + 1)]
    return out


def _round(u):
    return math.sqrt(max(0, 1 - u * u))


def _oval(x, z, a, b):
    return _strip((x, a), lambda u: z + b * _round(u), lambda u: z - b * _round(u))


def _eye(side, close):
    x, z = side * EYE[0], EYE[1]
    lid = lambda px: z - 0.045 - 0.02 * (1 - ((px - x) / 0.09) ** 2)  # noqa: E731

    def shut(points, middle, keep):
        """Move points towards the closed lid line, keeping this share of their thickness."""
        out = []
        for px, pz in points:
            goal = lid(px) + keep * (pz - middle(px))
            out.append((px, pz + close * (goal - pz)))
        return out

    flat = lambda px: z  # noqa: E731
    arc = lambda px: z + 0.112 * _round((px - x) / 0.0951)  # noqa: E731
    lash = _strip(
        (x, 0.095), lambda u: arc(x + 0.095 * u) + 0.011, lambda u: arc(x + 0.095 * u) - 0.007
    )
    return [
        (0, WHITE, shut(_oval(x, z, 0.085, 0.112), flat, 0.02)),
        (1, IRIS, shut(_oval(x, z - 0.005, 0.066, 0.098), flat, 0.02)),
        (2, PUPIL, shut(_oval(x, z - 0.01, 0.034, 0.056), flat, 0.02)),
        # The light falls from one side, so highlights are not mirrored.
        (3, WHITE, shut(_oval(x + 0.022, z + 0.045, 0.018, 0.024), flat, 0.02)),
        (4, LINE, shut(lash, arc, 1)),
    ]


def layers(name=None, blush=False):
    """(height above the skin, material, points) for one expression, or the neutral face."""
    p = NEUTRAL | (EXPRESSIONS[name] if name else {})
    out = []
    for side, close in zip((1, -1), p["close"]):
        out += _eye(side, close)
        x, z = side * EYE[0], EYE[1] + 0.175 + p["brow"]
        # tilt is the slope from the outer end up to the inner end
        line = lambda u: z - side * u * p["tilt"] * 0.075 + 0.016 * (1 - u * u)  # noqa: B023, E731
        out.append((0, LINE, _strip((x, 0.075), lambda u: line(u) + 0.01, lambda u: line(u) - 0.01)))
    line = lambda u: 0.13 + p["curve"] * u * u  # noqa: E731
    top = lambda u: line(u) + 0.006 + p["up"] * _round(u)  # noqa: E731
    bottom = lambda u: line(u) - 0.006 - p["low"] * _round(u)  # noqa: E731
    out.append((0, MOUTH, _strip((0, p["width"]), top, bottom)))
    if blush:  # Below the outer end of the eyes, clear of every mouth
        out += [(0, BLUSH, _oval(side * 0.285, 0.185, 0.055, 0.03)) for side in (1, -1)]
    return out


def build(blush=False):
    """Plain data for the worker: one flat mesh and its outlines per expression."""
    base, faces, material, lift, eyes = layers(None, blush), [], [], [], dict(left=[], right=[])
    for index, (level, paint, points) in enumerate(base):
        start = len(lift)
        lift += [level] * len(points)
        for i in range(COLUMNS):
            for j in range(ROWS):
                a = start + i * (ROWS + 1) + j
                faces.append((a, a + ROWS + 1, a + ROWS + 2, a + 1))
                material.append(paint)
        if paint == WHITE and level == 0:
            eyes["left" if index == 0 else "right"] = [start, len(lift)]
    flat = lambda name: [p for _, _, points in layers(name, blush) for p in points]  # noqa: E731
    return dict(
        points=flat(None),
        faces=faces,
        material=material,
        materials=MATERIALS if blush else MATERIALS[:BLUSH],
        lift=lift,
        eyes=eyes,
        keys={name: flat(name) for name in EXPRESSIONS},
        close={name: max(p["close"]) for name, p in EXPRESSIONS.items()},
    )
