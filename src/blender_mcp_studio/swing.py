"""How chains of points swing behind a moving character. Shared with the workers, no Blender.

A chain hangs from one point that follows the body. Every further point is pulled towards the place
it would have if nothing swung, but it has weight, so it arrives late and passes that place a little.
Points and vectors are tuples in head heights, times in seconds.
"""

import math

STEPS = 3  # Moves per frame
LOOPS = 6  # A loop is played this often at most until it repeats itself
SETTLED = 0.002
EASE = 0.2  # Share of its length that contact moves a segment in one step, so that nothing jumps
FOLLOW = 0.25  # Share of its swing that a segment passes on to the next one, which keeps chains round
# stiff: swings per second when let go, at the root and the tip. drag: 1 stops without passing.
# hang: how much gravity keeps the hair upright when the head tilts. limit: degrees away from the
# place without swing. joint: degrees between two segments. drift: idle movement per segment,
# sideways and to the back. room: way kept from the body.
KINDS = dict(
    hair=dict(stiff=(2.4, 1.4), drag=0.35, hang=0.8, limit=55, joint=28, drift=(0.035, 0.025), room=0.09),
    tails=dict(stiff=(2.0, 1.1), drag=0.5, hang=0.8, limit=65, joint=28, drift=(0.05, 0.035), room=0.09),
    tail=dict(stiff=(3.0, 1.8), drag=0.5, hang=0.0, limit=50, joint=28, drift=(0.0, 0.0), room=0.04),
    part=dict(stiff=(2.0, 1.2), drag=0.5, hang=0.6, limit=55, joint=28, drift=(0.05, 0.03), room=0.04),
    skirt=dict(stiff=(3.2, 2.4), drag=0.5, hang=0.0, limit=40, joint=60, drift=(0.0, 0.0), room=0.08),
)  # fmt: skip
AMOUNT = dict(little=(1.5, 0.5), normal=(1.0, 1.0), much=(0.85, 1.8))  # Stiffness, idle movement
# An animal moves its tail by itself: share of its length, seconds per swing
WAG = dict(none=(0.0, 2.4), gentle=(0.6, 2.4), wag=(0.8, 0.7))


def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def mix(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def scaled(a, size):
    now = math.sqrt(dot(a, a))
    return (a[0] * size / now, a[1] * size / now, a[2] * size / now) if now > 1e-9 else (0.0, 0.0, -size)


def bounded(way, goal, size, limit):
    """The direction of way with this length, at most limit radians away from goal."""
    way, goal = scaled(way, size), scaled(goal, size)
    cos = max(-1.0, min(1.0, dot(way, goal) / size**2))
    if cos >= math.cos(limit):
        return way
    side = add(way, goal, -cos)
    if dot(side, side) < 1e-12:
        return goal
    return add(scaled(goal, size * math.cos(limit)), scaled(side, size * math.sin(limit)))


def drift(kind, amount, wag, size, seconds, looped):
    """Idle movement as a function of time, chain and segment. It repeats with the loop."""
    more, every = AMOUNT[amount][1], 2.8
    across, along = (more * v for v in KINDS[kind]["drift"])
    if kind == "tail":
        across, every = WAG[wag]
        across /= size
    turns = max(1, round(seconds / every)) / seconds if looped else 1 / every
    # A short loop would force slow air to move fast, so it moves less instead.
    calm = min(1.0, 1 / (turns * every))

    def at(time, chain, index):
        phase = 2 * math.pi * turns * time - 0.45 * index + (0 if kind == "tail" else 0.9 * chain)
        return (across * calm * math.sin(phase), along * calm * math.sin(phase + 1.1), 0.0)

    return at


def simulate(frames, fps, kind, *, amount="normal", wag="gentle", chain=0, looped=True, push=None):
    """Places of all points on every frame.

    frames holds per frame the root and the vector of every segment without swing. A loop is given
    without its repeated last frame. push(frame, index, point) moves a point out of the body. The
    index counts points, and halves are the middle of a segment.
    """
    look, count, size = KINDS[kind], len(frames), len(frames[0][1])
    first, last = (v * AMOUNT[amount][0] * 2 * math.pi for v in look["stiff"])
    pull = [first + (last - first) * i / max(1, size - 1) for i in range(size)]
    long = [math.sqrt(dot(v, v)) for v in frames[0][1]]
    idle = drift(kind, amount, wag, size, count / fps, looped)
    ease = [EASE * v for v in long]
    limit, joint, dt = math.radians(look["limit"]), math.radians(look["joint"]), 1 / fps / STEPS

    def rest(frame):
        out = [frame[0]]
        for way in frame[1]:
            out.append(add(out[-1], way))
        return out

    points = rest(frames[0])
    speed = [(0.0, 0.0, 0.0)] * (size + 1)

    def advance(index, before):
        now = frames[index]
        for step in range(1, STEPS + 1):
            t = step / STEPS
            root = mix(before[0], now[0], t)
            old, points[0], swung = list(points), root, (0.0, 0.0, 0.0)
            for i in range(size):
                way = mix(before[1][i], now[1][i], t)
                goal = add(add(way, idle((index - 1 + t) / fps, chain, i), long[i]), swung, FOLLOW * long[i])
                goal = scaled(goal, long[i])
                w, here = pull[i], old[i + 1]
                force = add(tuple(w * w * v for v in sub(add(points[i], goal), here)), speed[i + 1], -2 * look["drag"] * w)
                spot = add(here, add(speed[i + 1], force, dt), dt)
                spot = bounded(sub(spot, points[i]), way, long[i], limit)
                spot = add(points[i], bounded(spot, add(way, swung, long[i]), long[i], joint))
                if push:
                    middle, free = mix(points[i], spot, 0.5), spot
                    spot = add(spot, sub(push(index, i + 0.5, middle), middle), 1.5)
                    away = sub(push(index, i + 1, spot), free)
                    if dot(away, away) > ease[i] ** 2:
                        away = scaled(away, ease[i])
                    spot = add(points[i], scaled(sub(add(free, away), points[i]), long[i]))
                points[i + 1] = spot
                speed[i + 1] = tuple(v / dt for v in sub(spot, here))
                swung = tuple(v / long[i] for v in sub(sub(spot, points[i]), way))

    if not looped:
        for _ in range(int(fps)):  # Comes to rest before the motion starts
            advance(0, frames[0])
        out = []
        for index in range(count):
            advance(index, frames[max(0, index - 1)])
            out.append(list(points))
        return out
    earlier, out = None, None
    for _ in range(LOOPS):
        earlier, out = out, []
        for index in range(count):
            advance(index, frames[index - 1])
            out.append(list(points))
        if earlier and max(math.dist(p, q) for a, b in zip(out, earlier) for p, q in zip(a, b)) < SETTLED:
            return out
    # Contacts may keep it from repeating. Pass over into the loop before, whose end leads to this start.
    return [[mix(a, b, i / count) for a, b in zip(new, old)] for i, (new, old) in enumerate(zip(out, earlier))]
