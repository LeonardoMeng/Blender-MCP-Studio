"""Hairstyles described zone by zone, and their comparison with reference pictures.

The client never has to name a style. It says for each zone what it sees, in lengths of the body
and the head, and strands.py turns that into closed locks over a cap that hides the scalp.
"""

import hashlib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import core, starter, strands

WORKER = Path(__file__).with_name("_blender_hair.py").resolve()
PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_PICTURE = 32 << 20
# Share of the hair in the reference that a zone may be off before it is worth another round.
LIMITS = dict(zone=0.05, scale=(40, 4000))

Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Signed = Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
Volume = Annotated[float, Field(ge=0.02, le=0.5, allow_inf_nan=False)]
Length = (
    Literal[strands.LENGTHS] | Annotated[float, Field(ge=0.05, le=5, allow_inf_nan=False)]
)


class Zone(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cap(Zone):
    """The hair close to the skull. Every hairstyle has it, and it hides the scalp."""

    volume: Volume = Field(default=0.08, description="How far hair stands off the top of the skull")
    hairline: Annotated[float, Field(ge=0.6, le=0.98)] = Field(
        default=0.8, description="Height of the hairline on the forehead: chin 0, crown 1"
    )
    opening: Annotated[float, Field(ge=0.15, le=0.5)] = Field(
        default=0.36,
        description="Seen from the front at eye height, from the middle of the face to where side "
        "hair begins. Small when hair covers the cheeks",
    )
    part: Signed | None = Field(
        default=None, description="A visible part without bangs: -1 its right, 0 middle, 1 its left"
    )
    spikes: Share = Field(default=0, description="Pointed tufts standing up all over the head. 0 none, 1 long")


class Locks(Zone):
    length: Length = Field(
        default="chin",
        description="Where the tips end: a place on the body, or head heights below the crown (chin is 1)",
    )
    locks: Annotated[int, Field(ge=1, le=16)] = Field(
        default=5, description="How many locks side by side. Fewer means thicker"
    )
    volume: Volume = Field(
        default=0.1, description="How far this zone stands off the head at its widest, which sets the outline"
    )
    sharp: Share = Field(default=0.8, description="0 cut straight with a blunt hem, 1 long pointed tips")
    curl: Share = Field(default=0, description="0 straight, 0.4 wavy, 1 strong waves")
    flip: Signed = Field(default=0, description="Tips: -1 curve in to the neck, 1 stand out")
    flare: Signed = Field(default=0, description="Whole outline of long hair: -1 narrows downwards, 1 widens")
    messy: Share = Field(default=0.2, description="0 all locks alike, 1 very uneven")
    layers: Annotated[int, Field(ge=1, le=3)] = Field(
        default=1, description="Rows of locks above each other. 2 or 3 for layered or spiky hair"
    )


class Bangs(Locks):
    length: Length = "brow"
    volume: Volume = 0.09
    part: Signed | None = Field(
        default=None,
        description="Where bangs open: -1 its right, 0 middle, 1 its left. null when they fall straight",
    )
    sweep: Signed = Field(
        default=0,
        description="Without part: tips lean to its left (1) or right (-1). With part: how wide they open",
    )


class Side(Locks):
    """Hair in front of the ear, from the cheek to the back hair. Falls in front of the shoulder."""

    locks: Annotated[int, Field(ge=1, le=16)] = 2
    slope: Signed = Field(default=0, description="1 longer towards the back, -1 longer at the cheek")


class Back(Locks):
    """Hair behind the ears. Falls behind the shoulders."""

    locks: Annotated[int, Field(ge=1, le=16)] = 7
    volume: Volume = 0.12


class Tails(Locks):
    """One ponytail or a pair of twin tails, tied and falling behind the shoulders."""

    count: Literal[1, 2] = Field(default=1, description="1 ponytail at the back, 2 twin tails")
    height: Literal["high", "middle", "low"] | Annotated[float, Field(ge=0.1, le=0.95)] = Field(
        default="high", description="Where it is tied: a word, or chin 0 to crown 1"
    )
    around: Annotated[float, Field(ge=20, le=110)] = Field(
        default=75, description="Twin tails only: degrees from the middle of the back. 90 is the side"
    )
    length: Length = "shoulder"
    locks: Annotated[int, Field(ge=1, le=16)] = 4
    thickness: Annotated[float, Field(ge=0.06, le=1)] = Field(default=0.3, description="Widest, in head heights")
    lift: Share = Field(default=0.2, description="How far it arcs up and away before it falls")
    tie: Color | None = Field(default="#c0394b", description="Color of the band. null for none")


class Hair(Zone):
    """Give only the zones to change. Zones left out stay as they are, null removes one."""

    color: Color = "#6b4a3a"
    cap: Cap = Field(default_factory=Cap)
    bangs: Bangs | None = None
    left: Side | None = Field(default=None, description="The character's left side")
    right: Side | None = Field(
        default=None, description="Only when it differs. Left out, it mirrors the left side"
    )
    back: Back | None = None
    tails: Tails | None = None
    guessed: list[Literal[strands.ZONES]] = Field(
        default_factory=list, description="Zones that no picture shows, so their shape is your guess"
    )


ZONES = dict(cap=Cap, bangs=Bangs, left=Side, right=Side, back=Back, tails=Tails)
Box = tuple[
    Annotated[int, Field(ge=0)], Annotated[int, Field(ge=0)],
    Annotated[int, Field(ge=1)], Annotated[int, Field(ge=1)],
]  # fmt: skip
Paints = Annotated[list[Color], Field(min_length=1, max_length=8)]


class View(Zone):
    """One view of the character in a picture. All places are in pixels from the top left corner."""

    view: Literal["front", "left", "right", "back"] = Field(
        description="left: the side view that looks to the left edge of the picture, which shows its left side"
    )
    file: str = Field(description="Full path of a PNG, JPEG or WebP picture, or its name in the asset root")
    box: Box = Field(description="left, top, right, bottom around the head and all hair of this view")
    top: float = Field(description="Y of the top of the hair on the skull, without ears, ahoge or spikes")
    chin: float = Field(description="Y of the chin. Same as in the front view if hidden")
    hair: Paints = Field(description="Hair colors: base, shadow and light, read from the picture")
    other: Paints = Field(description="Colors in the box that are not hair: skin, eyes, clothes, lines")
    background: Color = Field(default="#ffffff", description="Color behind the character")
    ignore: list[Box] = Field(
        default_factory=list, max_length=12, description="Boxes over things in hair color: animal ears, bows, tail"
    )


def defaults():
    """Fields of every zone, for a description that leaves most of them out."""
    return dict(color=Hair().color) | {n: kind().model_dump(mode="json") for n, kind in ZONES.items()}


def picture(name):
    """A picture that the client may point to. It is only read, inside the background Blender."""
    path = Path(name)
    path = path if path.is_absolute() else core.asset_path(name)
    if ".." in path.parts or path.suffix.lower() not in PICTURES:
        raise ValueError("Give the full path of a PNG, JPEG or WebP picture")
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"No such picture: {name}")
    core.fetched(path)
    if path.stat().st_size > MAX_PICTURE:
        raise ValueError("The picture is larger than 32 MiB")
    return path


def views(reference):
    rows, seen = [], set()
    for view in reference:
        view = view if isinstance(view, View) else View.model_validate(view)
        left, top, right, bottom = view.box
        size = view.chin - view.top
        if view.view in seen:
            raise ValueError(f"Two references for the {view.view} view")
        if not (left < right and top < bottom and left + 8 < right):
            raise ValueError(f"{view.view}: box must be left, top, right, bottom")
        if not LIMITS["scale"][0] <= size <= LIMITS["scale"][1] or not top <= view.top < bottom:
            raise ValueError(f"{view.view}: top must lie in the box, and chin at least 40 pixels below it")
        if set(map(str.lower, view.hair)) & {c.lower() for c in (*view.other, view.background)}:
            raise ValueError(f"{view.view}: the same color cannot be hair and something else")
        seen.add(view.view)
        rows.append(view.model_dump() | dict(file=str(picture(view.file))))
    return rows


def _unseen(rows):
    seen = {r["view"] for r in rows}
    out = []
    if not seen & {"left", "right"}:
        out.append("No side view was compared: depth, side and back outline are a guess")
    if "back" not in seen:
        out.append("No back view was compared: the back is a guess")
    if "front" not in seen:
        out.append("No front view was compared: bangs and width are a guess")
    return out


def _judged(result):
    """Turn the measured shares into zones to redo, worst first."""
    for row in result["views"]:
        redo = [
            dict(zone=name, **{k: round(v, 3) for k, v in part.items()})
            for name, part in row.pop("zones").items()
            if part["missing"] + part["extra"] > LIMITS["zone"]
        ]
        row["redo"] = sorted(redo, key=lambda r: -r["missing"] - r["extra"])
        row["match"] = round(row["match"], 3)
    return result


def make_hair(character, hair, save_as, reference=None, *, binary=None):
    """Make or change the hair of a copy. Other parts and motions stay."""
    hair = hair if isinstance(hair, Hair) else Hair.model_validate(hair)
    changes = hair.model_dump(mode="json", exclude_unset=True)
    if changes.get("cap", {}) is None:
        raise ValueError("The cap hides the scalp and cannot be removed")
    rows = views(reference or [])
    path, target = starter._character(character, new=False), starter._character(save_as, new=True)
    request = dict(changes=changes, defaults=defaults(), views=rows)
    result = _drawn("make", request, path, target, save_as, binary)
    result = dict(character=save_as, file=str(target)) | result
    if not result["sway"]:
        result.pop("sway")
    guessed = [f"Tell the user that this zone is a guess: {n}" for n in result["hair"]["guessed"]]
    return result | dict(notes=guessed + (_unseen(rows) if rows else []))


def compare_hair(character, reference, *, binary=None):
    """Compare the hair of a character with a picture. Changes nothing."""
    rows = views(reference)
    if not rows:
        raise ValueError("Give at least one view of the reference")
    path = starter._character(character, new=False)
    request = dict(changes=None, defaults=defaults(), views=rows)
    return dict(character=character) | _drawn("compare", request, path, None, character, binary) | dict(notes=_unseen(rows))


def _drawn(mode, request, path, target, name, binary):
    """The worker leaves a picture next to the file it makes. Publish both or neither."""
    sheet = {}

    def accept(result):
        if "problem" in result:
            raise ValueError(result["problem"])

    result = starter._run(
        mode, request, target, blend=path, binary=binary, worker=WORKER, accept=accept, extra=("view.png", sheet)
    )
    accept(result)
    if "missing" in result:
        raise ValueError("This character has no mounts. Create it again with choose_body")
    digest = hashlib.sha256(sheet["data"]).hexdigest()
    preview = starter.characters_root().absolute() / "previews" / f"{name}-hair-{digest[:12]}.png"
    preview.parent.mkdir(parents=True, exist_ok=True)
    preview.write_bytes(sheet["data"])
    return _judged(result) | dict(preview=str(preview))
