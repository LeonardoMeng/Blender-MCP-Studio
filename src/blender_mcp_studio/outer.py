"""Outer parts such as ears, tails and hair: shape them, attach them to mounts, check them.

Part coordinates are the same for every body: the origin is the mount, the axes are the character's
own (X its left, Y behind it, Z up) and one unit is the height of its head.
"""

import hashlib
import math
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import body, body_check, core, online, plugins, quadruped, starter, vrm

WORKER = Path(__file__).with_name("_blender_outer.py").resolve()
MOUNTS = tuple(dict.fromkeys([*(m["name"] for m in body.mounts()), *quadruped.MOUNTS]))
ON_HEAD = {m["name"] for m in body.mounts() if m["bone"] == "head"} | {"mouth"}
LIMBS = tuple(side + part for side in ("left", "right") for part in ("UpperArm", "LowerArm", "Hand", "Thumb", "Index", "Middle"))
RESERVED = {"body", "bodyrig", "eyes", "eyebrows", "face"}
# Checks of the chibi standard that also make sense for a body taken from a pack.
PACK_CHECKS = ("body", "bones", "hierarchy", "mounts", "deformation")
# Lengths are in head heights, shares are 0 to 1. Set to catch obvious faults, not to rate looks.
LIMITS = dict(gap=0.02, buried=0.9, crossing=0.01, lowest=-0.02, hair=0.6, bare=0.005)
SEGMENTS, STEPS = 12, 4
HANDS = ("leftGrip", "rightGrip")

Number = Annotated[float, Field(ge=-20, le=20, allow_inf_nan=False)]
Size = Annotated[float, Field(ge=0, le=20, allow_inf_nan=False)]
Point = tuple[Number, Number, Number]
Angle = Annotated[float, Field(ge=-360, le=360, allow_inf_nan=False)]
Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Tube(Shape):
    """A closed skin around a path: ears, horns, tails, strands of hair, handles."""

    type: Literal["tube"]
    points: list[Point] = Field(min_length=2, max_length=64)
    radii: list[Size | tuple[Size, Size]] = Field(
        description="One per point: a radius, or [along side, across side] for a flat shape. "
        "Only the first and last may be 0, which makes a tip"
    )
    side: Point = Field(
        default=(1.0, 0.0, 0.0), description="Direction of the first radius. Must not run along the path"
    )
    smooth: bool = Field(default=True, description="Curve through the points")
    color: Color = "#c8c8c8"


class Ball(Shape):
    type: Literal["ball"]
    center: Point = (0.0, 0.0, 0.0)
    radii: tuple[Size, Size, Size]
    color: Color = "#c8c8c8"


class Mesh(Shape):
    """Free geometry, for shapes that tubes and balls cannot make."""

    type: Literal["mesh"]
    vertices: list[Point] = Field(min_length=3, max_length=5000)
    faces: list[list[Annotated[int, Field(ge=0)]]] = Field(min_length=1, max_length=10000)
    color: Color = "#c8c8c8"


class Model(Shape):
    """A GLB in the asset root. Its own origin is the attachment point, axes as Blender shows them."""

    type: Literal["model"]
    file: str
    size: Annotated[float, Field(gt=0, le=20, allow_inf_nan=False)] = Field(
        description="Longest side in head heights"
    )
    turn: tuple[Angle, Angle, Angle] = Field(
        default=(0.0, 0.0, 0.0), description="Degrees around X, then Y, then Z, about its own origin"
    )
    move: Point = Field(
        default=(0.0, 0.0, 0.0),
        description="Shift in head heights after sizing and turning, e.g. to bring a handle to the palm",
    )


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        pattern=r"^\w[\w \-]{0,39}$",
        description="What it is, e.g. 'cat ear'. Later searches find it by this name",
    )
    mount: Literal[MOUNTS]
    mirror: bool = Field(default=False, description="Also make the opposite side, for a pair of ears")
    shapes: list[Annotated[Tube | Ball | Mesh | Model, Field(discriminator="type")]] = Field(
        min_length=1, max_length=64
    )


def _curve(rows):
    """Catmull-Rom through every row."""
    out = []
    for i in range(len(rows) - 1):
        a, b, c, d = (rows[min(max(k, 0), len(rows) - 1)] for k in (i - 1, i, i + 1, i + 2))
        for step in range(STEPS):
            t = step / STEPS
            out.append(
                [
                    (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t**2 + (3 * q - p - 3 * r + s) * t**3) / 2
                    for p, q, r, s in zip(a, b, c, d)
                ]
            )
    return out + [list(rows[-1])]


def _unit(v):
    size = math.hypot(*v)
    return [x / size for x in v] if size > 1e-9 else None


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def tube(shape):
    radii = [r if isinstance(r, tuple) else (r, r) for r in shape.radii]
    if len(radii) != len(shape.points):
        raise ValueError(f"Tube has {len(shape.points)} points but {len(radii)} radii")
    if any(min(r) <= 0 for r in radii[1:-1]) or any((r[0] > 0) != (r[1] > 0) for r in radii):
        raise ValueError("Tube radii must be above 0, except for a pointed first or last point")
    if any(math.dist(a, b) < 1e-6 for a, b in zip(shape.points, shape.points[1:])):
        raise ValueError("Tube repeats a point")
    rows = [[*p, *r] for p, r in zip(shape.points, radii)]
    rows = _curve(rows) if shape.smooth and len(rows) > 2 else rows
    side = _unit(shape.side)
    points, faces, rings = [], [], []
    for i, row in enumerate(rows):
        spot, tip = row[:3], i in (0, len(rows) - 1) and row[3] <= 0
        before, after = rows[max(i - 1, 0)][:3], rows[min(i + 1, len(rows) - 1)][:3]
        along = _unit([b - a for a, b in zip(before, after)])
        if not side or not along or abs(sum(a * b for a, b in zip(side, along))) > 0.98:
            raise ValueError("Tube side runs along the path. Choose a side across it")
        if tip:
            rings.append([len(points)])
            points.append(spot)
            continue
        dot = sum(a * b for a, b in zip(side, along))
        u = _unit([s - dot * a for s, a in zip(side, along)])
        v = _cross(along, u)
        # Curving through the radii may dip below 0 next to a tip.
        a, b = (max(r, 1e-3) for r in row[3:])
        rings.append(list(range(len(points), len(points) + SEGMENTS)))
        for j in range(SEGMENTS):
            c, s = (f(2 * math.pi * j / SEGMENTS) for f in (math.cos, math.sin))
            points.append([spot[k] + a * c * u[k] + b * s * v[k] for k in range(3)])
    for low, high in zip(rings, rings[1:]):
        for j in range(SEGMENTS):
            k = (j + 1) % SEGMENTS
            loop = [low[j % len(low)], low[k % len(low)], high[k % len(high)], high[j % len(high)]]
            loop = list(dict.fromkeys(loop))
            if len(loop) > 2:
                faces.append(loop)
    if len(rings[0]) > 1:
        faces.append(rings[0][::-1])
    if len(rings[-1]) > 1:
        faces.append(rings[-1])
    return points, faces


def ball(shape):
    if min(shape.radii) <= 0:
        raise ValueError("Ball radii must be above 0")
    rows, columns = 10, 16
    at = lambda x, y, z: [c + r * v for c, r, v in zip(shape.center, shape.radii, (x, y, z))]  # noqa: E731
    points, faces = [at(0, 0, -1)], []
    for i in range(1, rows):
        a = math.pi * i / rows
        for j in range(columns):
            b = 2 * math.pi * j / columns
            points.append(at(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), -math.cos(a)))
    points.append(at(0, 0, 1))
    spot = lambda i, j: 1 + (i - 1) * columns + j % columns  # noqa: E731
    for j in range(columns):
        faces.append([0, spot(1, j + 1), spot(1, j)])
        faces.append([len(points) - 1, spot(rows - 1, j), spot(rows - 1, j + 1)])
        for i in range(1, rows - 1):
            faces.append([spot(i, j), spot(i, j + 1), spot(i + 1, j + 1), spot(i + 1, j)])
    return points, faces


def geometry(shape):
    """Plain data for the worker."""
    if shape.type == "model":
        core.measure(shape.file)
        return dict(
            file=str(core.asset_path(shape.file)), size=shape.size, turn=shape.turn, move=shape.move,
            source=online.source_of(shape.file),
        )  # fmt: skip
    if shape.type == "mesh":
        points, faces = shape.vertices, shape.faces
        if any(len(f) < 3 or len(set(f)) != len(f) or max(f) >= len(points) for f in faces):
            raise ValueError("Each mesh face needs 3 or more different, existing vertices")
    else:
        points, faces = (tube if shape.type == "tube" else ball)(shape)
    return dict(points=points, faces=faces, color=shape.color.lower())


def attach_parts(character, parts, save_as, *, binary=None):
    """Attach parts to a copy. A part with the same name is replaced."""
    parts = [p if isinstance(p, Part) else Part.model_validate(p) for p in parts]
    names = [p.name.lower() for p in parts]
    if not parts or len(set(names)) != len(names) or RESERVED & set(names):
        raise ValueError("Give one or more parts with different names, not named like the body")
    rows = []
    for part in parts:
        if part.mirror and body.flip(part.mount) == part.mount:
            raise ValueError(f"{part.name}: {part.mount} has no opposite side to mirror to")
        shapes = []
        for index, shape in enumerate(part.shapes, 1):
            try:
                shapes.append(geometry(shape))
            except FileNotFoundError:
                raise ValueError(f"{part.name}, shape {index}: no such file in the asset root") from None
            except ValueError as error:
                raise ValueError(f"{part.name}, shape {index}: {error}") from None
        sides = [part.mount] + ([body.flip(part.mount)] if part.mirror else [])
        rows.append(dict(name=part.name, mounts=sides, shapes=shapes))
    path, target = starter._character(character, new=False), starter._character(save_as, new=True)
    result = starter._run("attach", dict(parts=rows), target, blend=path, binary=binary, worker=WORKER)
    if "missing" in result:
        if result["mounts"]:
            raise ValueError(f"This character has no mount {', '.join(result['missing'])}. There are {', '.join(result['mounts'])}")
        raise ValueError("This character has no mounts. Create it again with choose_body")
    if not result["sway"]:
        result.pop("sway")
    return dict(character=save_as, file=str(target)) | result


def _info(motion):
    return starter.DATA["motionInfo"].get(motion) or quadruped.MOTIONS.get(motion, {})


def judge(rows, hidden=False):
    """Problems to fix and warnings to look at, one per part and fault, each with a way to fix it.

    A hidden base body only stands in for free shapes, so touching it is worth a look but no fault.
    """
    problems, warnings = [], []

    def add(found, row, check, detail, fix, **more):
        item = dict(check=check, part=row["name"], detail=detail, fix=fix) | more
        if item not in found:  # Both sides of a pair usually share a fault
            found.append(item)

    moments = {}
    for row in rows:
        if row["bone"] != row["expectedBone"]:
            add(problems, row, "attachment", f"Does not follow {row['expectedBone']}", "Attach it again under the same name")
        for piece in row["floating"]:
            add(
                problems, row, "floating",
                f"One piece floats {piece['gap']:.2f} head heights off the nearest surface, centered at {piece['center']}",
                "Add move to the coordinates of this piece, then attach the part again under the same name", move=piece["move"],
            )  # fmt: skip
        if row["buried"] > LIMITS["buried"] and not hidden:
            add(
                problems, row, "buried", f"{row['buried']:.0%} of the vertices are buried in the body and hardly visible",
                "Move it outwards or make it larger, then attach it again under the same name",
            )  # fmt: skip
        for moment in row["moments"]:
            if moment["crossing"] > LIMITS["crossing"]:
                moments.setdefault((row["name"], "crossing"), []).append((moment["crossing"], row, moment))
            if moment["lowest"] < LIMITS["lowest"]:
                moments.setdefault((row["name"], "floor"), []).append((-moment["lowest"], row, moment))
    for (_, check), found in moments.items():
        # Test poses are extreme on purpose. The rest pose and real motions have to be clean.
        real = [x for x in found if x[2]["kind"] != "pose"]
        # A weapon has to fit the motions that are made for it. Others are played without it.
        meant = [x for x in real if x[2]["kind"] == "rest" or _info(x[2]["name"]).get("holds") == x[1]["mount"]]
        held = found[0][1]["mount"] in HANDS and real and not meant
        if found[0][1]["mount"] in HANDS and meant:
            real = meant
        lying = check == "floor" and all(_info(x[2]["name"]).get("lies") for x in real)
        size, row, moment = max(real or found, key=lambda x: x[0])
        where = {"rest": "Rest pose", "pose": f"Test pose {moment['name']}"}.get(
            moment["kind"], f"Motion {moment['name']}, frame {moment['frame']}"
        )
        if check == "crossing":
            detail = f"{where}: {size:.0%} of the faces pass through {', '.join(moment['bones'])}, at {moment['at']}"
            fix = "shorten, thin or move the section near that place, then attach the part again under the same name"
            if row["mount"] in ON_HEAD and moment["kind"] == "motion" and any(b.startswith(LIMBS) for b in moment["bones"]):
                fix = "apply this motion again with apply_motion first, which keeps the arms clear of parts on the head. If the fault remains, " + fix
        else:
            detail = f"{where}: {size:.2f} head heights below the floor"
            fix = "raise or shorten the lowest section, then attach the part again under the same name"
        places = list(dict.fromkeys(x[2]["name"] for x in real or found))
        if held:
            detail, fix = detail + ". This motion is not made for held items", "games usually put away or hide a held item during this motion. If it has to stay in the hand, shorten it or turn it"
        if real and lying:  # Someone who falls or rolls lies on hair and tail
            detail, fix = detail + ". The character lies down or rolls in this motion, so parts underneath sink into the floor", "usually hard to notice. Judge with preview_motion, and tell the user if it is obvious"
        unseen = hidden and check == "crossing"
        add(problems if real and not lying and not held and not unseen else warnings, row, check, detail, fix[0].upper() + fix[1:], where=places)
    return problems, warnings


def formed(rows):
    """Faults of free shapes that bend with the skeleton."""
    found, again = [], "Correct the script and run it again with shape_character"
    for row in rows:
        if row["unweighted"]:
            detail = f"{row['unweighted']} points follow no bone and stay behind when the character moves"
            found.append(dict(check="weights", part=row["name"], detail=detail, fix=again))
        if row["lowest"] < LIMITS["lowest"]:
            found.append(dict(check="floor", part=row["name"], detail=f"Rest pose: {-row['lowest']:.2f} head heights below the floor", fix=again))
    return found


def bald(found):
    """A warning when skin shows between the locks of a hairstyle. A bow or a tuft is no hairstyle."""
    if not found or found["covered"] < LIMITS["hair"] or found["bare"] < LIMITS["bare"]:
        return []
    spots = ", ".join(str(s["at"]) for s in found["spots"])
    return [
        dict(
            check="scalp", part=None,
            detail=f"Scalp shows between the hair, {found['bare']:.1%} of the area that should be covered, centered at {spots} (X towards the character's left, Y behind it, Z from 0 at the chin to 1 at the crown)",
            fix="Add a cap of the same color with make_hair, giving only color and cap. Existing locks stay. Ignore this if the hairstyle is meant to show scalp",
        )
    ]  # fmt: skip


def credits(data):
    """Everything from elsewhere in a character: body, parts and motions, each once."""
    return vrm.credits(starter.DATA["packs"], data["body"].get("standard"), data["parts"], data["motionSources"])


def check_character(character, *, binary=None):
    """Measure a copy of a character and draw it from four sides."""
    path = starter._character(character, new=False)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    preview = starter.characters_root().absolute() / "previews" / f"{character}-{digest[:12]}.png"
    request = dict(
        body=None,
        loops=True,
        maxInfluences=body.STANDARD["limits"]["maxInfluences"],
        poses={n: body.pose(n) for n in body.STANDARD["poses"]},
        mounts={m["name"]: m["bone"] for m in body.mounts()},
        # The file tells which body it holds
        animal=dict(
            maxInfluences=quadruped.STANDARD["limits"]["maxInfluences"], poses=quadruped.STANDARD["poses"], mounts=quadruped.MOUNTS
        ),
        gap=LIMITS["gap"],
        names=plugins.NAMES,
    )
    data = starter._run(
        "check", request, preview, blend=path, binary=binary, worker=WORKER, replace=True
    )
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("The character changed while it was checked. Check it again")
    standard = data["body"].get("standard") or ""
    if quadruped.is_animal(standard):
        report = body_check.evaluate(data["body"], checks=body_check.ANIMAL_CHECKS)
    elif standard.startswith("studio-"):
        report = body_check.evaluate(data["body"])
    else:
        report = body_check.evaluate(data["body"], checks=PACK_CHECKS, optional=("leftEye", "rightEye"))
    problems = []
    for row in report["checks"]:
        for detail in row["problems"]:
            fix = "The base body should not be changed. Create it again with choose_body, then attach parts and apply motions"
            problems.append(dict(check=row["check"], part=None, detail=detail, fix=fix))
    for row in plugins.judge(data["plugins"]):
        problems.append(dict(check=row["check"], part=None) | row)
    faults, warnings = judge(data["parts"], data["hidden"])
    problems += faults + formed(data["shaped"])
    warnings += bald(data["scalp"])
    for row, detail, fix in starter.handled(sorted(data["hands"], key=lambda r: -r["share"])):
        warnings.append(dict(check="hand", part=row["part"], detail=f"Motion {row['motion']}: {detail}", fix=fix, where=[row["motion"]]))
    return dict(
        character=character,
        file=str(path),
        sha256=digest,
        passed=not problems,
        problems=problems,
        warnings=warnings,
        parts=[
            {k: r[k] for k in ("name", "object", "mount", "vertices", "faces", "size")}
            for r in data["parts"]
        ],
        shaped=[{k: r[k] for k in ("name", "object", "faces")} for r in data["shaped"]],
        layout=data["layout"],
        triangles=data["triangles"],
        motions=data["motions"],
        faceMotion=data["faceMotion"],
        plugins=data["state"]["installed"],
        bodyChecks=[r["check"] for r in report["checks"]],
        skipped=report["skipped"],
        sources=credits(data),
        preview=str(preview),
    )
