"""Foot sliding, from how the parts of each foot that touch the floor move. Plain Python only.

It is used by the server and inside Blender, so it must not import the package or bpy.
"""

import math
from statistics import median

SHORTEST = 3  # Steps. A shorter touch is a foot brushing past, not a foot that carries weight.


def ground(steps):
    """How far the floor moves per frame below a character that walks on the spot.

    Each step maps a side to the horizontal move of its touching points, or to None in the air.
    A character that stands has a floor that does not move.
    """
    moves = [m for step in steps for m in step.values() if m]
    return tuple(median(m[i] for m in moves) for i in (0, 1)) if moves else (0.0, 0.0)


def contacts(steps, speed):
    """Every touch of a foot, with the longest distance it slides over that floor and when."""
    out = []
    for side in sorted({s for step in steps for s in step}):
        start, places = None, []
        for index, step in enumerate([*steps, {}]):
            move = step.get(side)
            if move:
                if start is None:
                    start, places = index, [(0.0, 0.0)]
                x, y = places[-1]
                places.append((x + move[0] - speed[0], y + move[1] - speed[1]))
            elif start is not None:
                if index - start >= SHORTEST:
                    ways = [
                        (math.dist(a, b), i, j) for j, b in enumerate(places) for i, a in enumerate(places[:j])
                    ]
                    slide = max(ways)[0]
                    # Where nearly all of it happens, in the fewest frames.
                    _, i, j = min((w for w in ways if w[0] >= 0.95 * slide), key=lambda w: w[2] - w[1])
                    out.append(
                        dict(side=side, start=start, end=index, slide=slide, slides=[start + i, start + j])
                    )
                start = None
    return sorted(out, key=lambda c: (c["start"], c["side"]))
