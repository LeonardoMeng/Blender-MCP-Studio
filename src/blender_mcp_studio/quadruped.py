"""Four-legged bodies: one skeleton for cats, dogs and animals built like them, in any proportions.

The bones have the names of the matching bones of the human skeleton, because they are the same bones:
a front leg is Shoulder, UpperArm, LowerArm, Hand and Fingers, a hind leg UpperLeg, LowerLeg, Foot
and Toes. That way weights, mounts, checks and export work for both. Only plain Python here, the
worker makes the skin.
"""

import json
import math
from pathlib import Path
import re
import tempfile
import time

from . import background

STANDARD = json.loads(Path(__file__).with_name("quadruped.json").read_text(encoding="utf-8"))
WORKER = Path(__file__).with_name("_blender_animal.py").resolve()
KINDS = tuple(STANDARD["bodies"])
MOTIONS = STANDARD["motions"]
TAIL = 7  # Bones in the tail
CENTER = [("root", None), ("hips", "root"), ("spine", "hips"), ("chest", "spine"), ("neck", "chest"), ("head", "neck")]
LEFT = [
    ("Ear", "head"), ("Shoulder", "chest"), ("UpperArm", "Shoulder"), ("LowerArm", "UpperArm"), ("Hand", "LowerArm"),
    ("Fingers", "Hand"), ("UpperLeg", "hips"), ("LowerLeg", "UpperLeg"), ("Foot", "LowerLeg"), ("Toes", "Foot"),
]  # fmt: skip
# Mount, bone it follows, place to look at in the head or trunk, direction from there to the surface
MOUNTS = {
    "hair": "head", "face": "head", "mouth": "head", "leftEar": "head", "rightEar": "head", "leftTopEar": "leftEar",
    "rightTopEar": "rightEar", "neck": "neck", "back": "chest", "tail": "tail1",
}  # fmt: skip


def is_animal(standard):
    return (standard or "").startswith(STANDARD["id"] + "/")


def bones():
    """Name and parent of every bone, parents first."""
    rows = list(CENTER)
    for side in ("left", "right"):
        rows += [(side + n, p if p in ("head", "chest", "hips") else side + p) for n, p in LEFT]
    return rows + [(f"tail{i + 1}", f"tail{i}" if i else "hips") for i in range(TAIL)]


def parameters(kind, values=None):
    out = {k: float(v) for k, v in STANDARD["bodies"][kind].items()}
    for key, value in (values or {}).items():
        if key not in out:
            raise ValueError(f"Unknown parameter {key} for a {kind}. There are {', '.join(out)}")
        low, high = (STANDARD["parameters"][key][k] for k in ("min", "max"))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{key} must be a number from {low} to {high}")
        out[key] = float(value)
    if out["backHeight"] - out["legLength"] < 0.12:
        raise ValueError("backHeight has to be at least 0.12 more than legLength, or there is no room for the trunk")
    if out["bodyLength"] < 0.8 * out["stance"]:
        raise ValueError("bodyLength has to be at least 0.8 times stance, because the legs start inside the trunk")
    return out


def measures(p):
    """Heights and places along the body, for a height of 1."""
    back, elbow, long = p["backHeight"], p["legLength"], p["bodyLength"]
    deep, front, hind = back - elbow, -p["stance"] / 2, p["stance"] / 2
    chest, rump = -0.53 * long, 0.47 * long
    # The trunk has to reach over both pairs of legs
    chest, rump = min(chest, front - 0.12 * deep), max(rump, hind - 0.05)
    size = p["headSize"]
    return dict(
        back=back, elbow=elbow, deep=deep, front=front, hind=hind, chest=chest, rump=rump, size=size,
        skull=(0.0, front - p["headForward"], 1 - size / 2), leg=p["legWidth"], wide=p["bodyWidth"] / 2,
        side=max(0.55 * p["legWidth"], p["bodyWidth"] / 2 - 0.55 * p["legWidth"]),
    )  # fmt: skip


def joints(p):
    """Start and end of every bone, for a height of 1."""
    m = measures(p)
    back, elbow, deep, front, hind, leg, size, x = (m[k] for k in ("back", "elbow", "deep", "front", "hind", "leg", "size", "side"))
    _, sy, sz = m["skull"]
    hip = back - 0.32 * deep
    hy = min(hind - 0.06 * hip, m["rump"] - 0.3 * deep)
    ny = front - 0.05 * deep  # Where the neck starts
    way = hy - ny
    neck, base = (0, ny, back - 0.26 * deep), (0, sy + 0.3 * size, sz - 0.05 * size)
    out = {
        "root": ((0, 0, 0), (0, -0.1, 0)),
        "hips": ((0, hy, hip), (0, hy - 0.28 * way, hip + 0.03 * deep)),
        "spine": ((0, hy - 0.28 * way, hip + 0.03 * deep), (0, hy - 0.62 * way, back - 0.28 * deep)),
        "chest": ((0, hy - 0.62 * way, back - 0.28 * deep), neck),
        "neck": (neck, base),
        "head": (base, (0, sy, 1)),
    }
    floor = 0.36 * leg  # Height of the joint above the ball of the paw
    wrist, hock = floor + 0.2 * elbow, floor + 0.27 * hip
    shoulder, bend = (x, front - 0.2 * deep, elbow + 0.32 * deep), (x, front + 0.12 * deep, elbow)
    ankle, thigh = (x, hind + 0.12 * leg + 0.02 * hip, hock), (x, hy, hip)
    flat = [b - a for a, b in zip(thigh, ankle)]
    away = math.hypot(*flat)
    # The knee stands forward, with both bones a little longer than half the way
    lift = math.sqrt((0.57 * away) ** 2 - (0.5 * away) ** 2)
    knee = (x, (thigh[1] + ankle[1]) / 2 + lift * flat[2] / away, (thigh[2] + ankle[2]) / 2 - lift * flat[1] / away)
    fore, rear = (x, front - 0.1 * leg, floor), (x, hind - 0.1 * leg, floor)
    out |= {
        "leftEar": ((0.3 * size, sy + 0.08 * size, sz + 0.33 * size), (0.38 * size, sy + 0.08 * size, sz + 0.62 * size)),
        "leftShoulder": ((0.7 * x, front + 0.14 * deep, back - 0.12 * deep), shoulder),
        "leftUpperArm": (shoulder, bend),
        "leftLowerArm": (bend, (x, front + 0.12 * leg, wrist)),
        "leftHand": ((x, front + 0.12 * leg, wrist), fore),
        "leftFingers": (fore, (x, front - 0.75 * leg, floor)),
        "leftUpperLeg": (thigh, knee),
        "leftLowerLeg": (knee, ankle),
        "leftFoot": (ankle, rear),
        "leftToes": (rear, (x, hind - 0.75 * leg, floor)),
    }
    for name, ends in list(out.items()):
        if name.startswith("left"):
            out["right" + name[4:]] = tuple((-a, b, c) for a, b, c in ends)
    spot, piece = (0.0, m["rump"] - 0.1 * deep, back - 0.16 * deep), p["tailLength"] / TAIL
    for i in range(TAIL):
        a = math.radians(p["tailAngle"] + p["tailCurl"] * i / (TAIL - 1))
        end = (0.0, spot[1] + piece * math.cos(a), spot[2] + piece * math.sin(a))
        out[f"tail{i + 1}"] = (spot, end)
        spot = end
    low = min(end[2] for n, end_ in out.items() if n.startswith("tail") for end in end_)
    if low < p["tailWidth"] / 2:
        raise ValueError("The tail reaches into the floor. Make tailLength smaller, or tailAngle or tailCurl larger")
    return out


def colors(values=None):
    values = values or {}
    if set(values) - {"skin"}:
        raise ValueError("An animal has one body color, called skin. Paint everything else with shape_character")
    color = values.get("skin", STANDARD["color"])
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("skin must be a color like #c9a27e")
    return dict(skin=color.lower())


def mounts(p):
    """Where to look for the surface: a place inside and the direction out."""
    m, j = measures(p), joints(p)
    x, y, z = m["skull"]
    size, deep = m["size"], m["deep"]
    ear = (0.3 * size, y + 0.08 * size, z + 0.2 * size)
    out = {
        "hair": ((x, y, z), (0, 0, 1)),
        "face": ((x, y, z + 0.12 * size), (0, -1, 0)),
        "mouth": ((x, y, z - 0.2 * size), (0, -1, 0)),
        "leftEar": ((x, y, z), (1, 0, 0)),
        "leftTopEar": (ear, (0.25, 0, 1)),
        "neck": (tuple((a + b) / 2 for a, b in zip(*j["neck"])), (0, -1, -0.4)),
        "back": ((0, m["front"] + 0.2 * deep, m["back"] - 0.3 * deep), (0, 0, 1)),
        "tail": ((0, m["rump"] - 0.3 * deep, m["back"] - 0.2 * deep), (0, 1, 0.2)),
    }
    for name in ("leftEar", "leftTopEar"):
        (a, b, c), (u, v, w) = out[name]
        out["right" + name[4:]] = ((-a, b, c), (-u, v, w))
    return {n: dict(bone=MOUNTS[n], start=a, out=b) for n, (a, b) in out.items()}


def plan(kind, values=None, paints=None, visible=True):
    """Everything the worker needs, in metres."""
    p = parameters(kind, values)
    tall = p["height"]
    big = lambda v: tuple(tall * a for a in v)  # noqa: E731
    m, ends = measures(p), joints(p)
    keep = ("wide", "leg", "size", "back", "elbow", "deep", "front", "hind", "chest", "rump")
    return dict(
        standard=f"{STANDARD['id']}/{kind}@{STANDARD['version']}",
        kind=kind,
        parameters=p,
        colors=colors(paints),
        visible=visible,
        bones=[dict(name=n, parent=q, head=big(ends[n][0]), tail=big(ends[n][1]), deform=n != "root") for n, q in bones()],
        measures={k: m[k] * tall for k in keep} | dict(skull=big(m["skull"]), muzzle=p["muzzle"] * m["size"] * tall, tail=p["tailWidth"] * tall),
        mounts={n: r | dict(start=big(r["start"])) for n, r in mounts(p).items()},
    )  # fmt: skip


def build(target, kind, values=None, paints=None, *, visible=True, binary=None):
    """Write a new .blend. An existing file is never replaced."""
    data = plan(kind, values, paints, visible)
    with tempfile.TemporaryDirectory(prefix="studio-animal-") as tmp:
        work = Path(tmp).resolve()
        source, made, report = work / "request.json", work / "made.blend", work / "out.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        args = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python-exit-code", "7"]
        args += ["--python", str(WORKER), "--", "build", str(source), str(made), str(report)]
        background._run(binary, args, work, lambda: True, time.monotonic() + 120)
        result = json.loads(report.read_text(encoding="utf-8"))
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(made.read_bytes())
    return dict(
        height=data["parameters"]["height"], standard=data["standard"], parameters=data["parameters"], colors=data["colors"],
        bones=len(data["bones"]), mounts=sorted(data["mounts"]),
    ) | result  # fmt: skip
