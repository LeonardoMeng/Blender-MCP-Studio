"""See one motion of a character as a row of moments, with what the numbers say about it."""

import hashlib

from pathlib import Path

from . import footing, outer, starter

WORKER = Path(__file__).with_name("_blender_preview.py").resolve()
FOCUS = ("body", "feet", "head", "leftHand", "rightHand")
# Shares of the body height. The realistic walks slide 0.03 while the foot rolls, which looks right.
PAWS = {s + e: f"The {s} {e.lower()} paw" for e in ("Front", "Hind") for s in ("left", "right")}
LIMITS = dict(slide=0.045, hover=0.01)


def _spans(frames):
    out = []
    for frame in frames:
        if out and frame == out[-1][1] + 1:
            out[-1][1] = frame
        else:
            out.append([frame, frame])
    return out


def judge(data):
    """What to look at, worst part of each fault first, with the arguments for a closer look."""
    found, (first, final) = [], data["range"]

    def add(check, part, start, end, focus, detail, fix):
        start, end = max(first, start - 2), min(final, end + 2)
        look = dict(start=start, end=end, focus=focus)
        found.append(dict(check=check, part=part, detail=detail, fix=fix, look=look))

    groups = {}
    for hit in data["hits"]:
        limit = outer.LIMITS["crossing"] if hit["part"] else data.get("crossing") or starter.LIMITS["crossingFaces"]
        if hit["share"] > limit:
            groups.setdefault(hit["part"], {})[hit["frame"]] = hit
    for part, hits in groups.items():
        worst = max(hits.values(), key=lambda h: h["share"])
        spans = _spans(sorted(hits))
        span = next(s for s in spans if s[0] <= worst["frame"] <= s[1])
        near = [b for b in worst["bones"] if b in FOCUS]
        where = ", ".join(f"{a} to {b}" for a, b in spans[:4]) + (" and more" if len(spans) > 4 else "")
        where = f"in frames {where}, worst in frame {worst['frame']}"
        if part:
            detail = f"{worst['share']:.0%} of the faces of {part} pass through {', '.join(worst['bones'])} {where}"
            fix = "Shorten, thin or move the section nearby, then make the part again under the same name with the tool that made it"
        else:
            detail = f"Body parts {' and '.join(worst['bones'])} pass through each other {where}"
            fix = "Apply this motion again with apply_motion, which opens arms and legs where it can. If the fault remains, tell the user"
        add("crossing", part, *span, near[0] if near else "body", detail, fix)
    if data["plays"] == "face":
        return found
    for row, detail, fix in starter.handled(data.get("hands", [])):
        add("hand", row["part"], row["frame"], row["frame"], row["hand"], detail, fix)
    names = PAWS if data.get("animal") else dict(left="The left foot", right="The right foot")
    touches = footing.contacts(data["steps"], data["speed"])
    for side, name in names.items():
        slides = [t for t in touches if t["side"] == side]
        worst = max(slides, key=lambda t: t["slide"], default=None)
        if worst and worst["slide"] > LIMITS["slide"] and not data.get("slides"):
            start, end = (first + v for v in worst["slides"])
            add(
                "sliding", None, start, end, "feet",
                f"{name} slides by {worst['slide']:.1%} of the body height while on the floor, mainly in frames {start} to {end}",
                "Apply this motion again with apply_motion, which locks feet on the floor. If the fault remains, judge from the colored ruler under the feet whether it is noticeable, and tell the user",
            )  # fmt: skip
        if data["lowest"][side] > LIMITS["hover"]:
            add(
                "hover", None, first, final, "feet",
                f"{name} never touches the floor in the whole motion, at its lowest it is {data['lowest'][side]:.1%} of the body height above it",
                "Apply this motion again with apply_motion, which brings the feet to the floor. If the fault remains, judge from the picture whether it is noticeable, and tell the user",
            )  # fmt: skip
    return found


def preview_motion(character, motion=None, start=None, end=None, focus=None, *, binary=None):
    """Draw up to eight moments of one motion and measure every frame. The character stays as it is."""
    if focus is not None and focus not in FOCUS:
        raise ValueError(f"Choose a focus from {', '.join(FOCUS)}")
    path = starter._character(character, new=False)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    request = dict(
        motion=motion, start=start, end=end, focus=focus,
        limits=dict(part=outer.LIMITS["crossing"], body=starter.LIMITS["crossingFaces"]),
    )  # fmt: skip
    # The same request on the same file gives the same picture, so it may replace it.
    key = hashlib.sha256(repr((digest, motion, start, end, focus)).encode()).hexdigest()
    target = starter.characters_root().absolute() / "previews" / f"{character}-motion-{key[:12]}.png"
    data = starter._run("preview", request, target, blend=path, binary=binary, worker=WORKER, replace=True)
    if "range" in data and "missing" in data:
        raise ValueError(f"Give start and end within frames {data['range'][0]} to {data['range'][1]}, start first")
    if "missing" in data:
        names = [*data["missing"]["body"], *data["missing"]["face"]]
        if not names:
            raise ValueError(f"{character} has no motion yet. Use apply_motion first")
        raise ValueError(f"Choose a motion of {character}: {', '.join(names)}")
    rows = dict(
        body=["front", "left", "back", "feet from the left"],
        feet=["front", "left", "back"],
    ).get(data["focus"], ["front", "right" if data["focus"] == "rightHand" else "left", "back"])
    return dict(
        character=character,
        motion=data["motion"],
        plays=data["plays"],
        loop=data["loop"],
        available=[*data["available"]["body"], *data["available"]["face"]],
        range=data["range"],
        fps=data["fps"],
        focus=data["focus"],
        columns=data["frames"],
        rows=rows,
        walking=sum(v * v for v in data["speed"]) ** 0.5 > 0.002,
        slide=max((t["slide"] for t in footing.contacts(data["steps"], data["speed"])), default=0),
        findings=judge(data),
        preview=str(target),
    )
