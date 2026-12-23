"""Free shapes: a client writes a short script that makes the visible form, the skeleton stays fixed.

The script runs in a separate Blender that is locked in: no network, no other programs, and no files
but its own. A second Blender, which never runs the script, checks, saves and draws the result.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from . import background, hair, starter

WORKER = Path(__file__).with_name("_blender_shape.py").resolve()
GUIDE = Path(__file__).with_name("shaping_guide.md")
LOCK = Path("/usr/bin/sandbox-exec")
MAX_SCRIPT = 256 << 10
OFF = 0.03  # Share of the height that the chin may be off before it is worth mentioning

Pixel = Annotated[float, Field(ge=-20_000, le=20_000, allow_inf_nan=False)]
Box = tuple[int, int, int, int]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SheetView(Strict):
    """One view of the whole character. All places are in pixels from the top left corner."""

    view: Literal["front", "side", "back"]
    box: Box = Field(description="left, top, right, bottom around everything of this view, with a few pixels to spare")
    middle: Pixel = Field(description="X of the middle of the body. In the side view the middle of neck and trunk, for an animal the point midway between its front and hind paws")
    facing: Literal["left", "right"] = Field(default="left", description="Side view only: edge of the picture that the face looks to")
    file: str | None = Field(default=None, description="Only if this view is in another picture")
    crown: Pixel | None = Field(default=None, description="Only if different from the other views")
    floor: Pixel | None = Field(default=None, description="Only if different from the other views")


class Sheet(Strict):
    """A picture with one or more views of the character, as a drawing or a photo."""

    file: str = Field(description="Full path of a PNG, JPEG or WebP picture")
    crown: Pixel = Field(description="Y of the top of the skull: a little below the top of the hair, without ears or ahoge")
    chin: Pixel = Field(description="Y of the chin. For an animal the lower edge of the head in the side view")
    floor: Pixel = Field(description="Y of the soles")
    views: list[SheetView] = Field(min_length=1, max_length=3)


class Focus(Strict):
    """Look closer at one part of one view."""

    view: Literal["front", "side", "back"]
    box: Box


def sheet(reference):
    """Views for the worker, each complete in itself."""
    if reference is None:
        return []
    item = reference if isinstance(reference, Sheet) else Sheet.model_validate(reference)
    rows, seen = [], set()
    for view in item.views:
        left, top, right, bottom = view.box
        crown = item.crown if view.crown is None else view.crown
        floor = item.floor if view.floor is None else view.floor
        if view.view in seen:
            raise ValueError(f"Two references for the {view.view} view")
        if not (left + 8 <= right and top + 8 <= bottom and max(right - left, bottom - top) <= 8192):
            raise ValueError(f"{view.view}: box must be left, top, right, bottom")
        if floor - crown < 40:
            raise ValueError(f"{view.view}: floor must be at least 40 pixels below crown")
        seen.add(view.view)
        side = view.view == "side"
        rows.append(
            dict(
                view=view.view, file=str(hair.picture(view.file or item.file)), box=view.box, middle=view.middle,
                crown=crown, chin=item.chin + crown - item.crown, floor=floor, axis=int(side), sign=-1 if view.view == "back" or side and view.facing == "right" else 1,
            )
        )  # fmt: skip
    if not item.crown < item.chin < item.floor:
        raise ValueError("crown, chin and floor run from top to bottom")
    return rows


def scripts(text, files):
    rows = []
    for name in files or []:
        path = Path(name)
        if not path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".py" or path.is_symlink() or not path.is_file():
            raise ValueError(f"Give the full path of a .py file, not {name}")
        if path.stat().st_size > MAX_SCRIPT:
            raise ValueError(f"{path.name} is too long")
        rows.append((path.name, path.read_text(encoding="utf-8")))
    if text and text.strip():
        rows.append(("script", text))
    if not rows or sum(len(t) for _, t in rows) > MAX_SCRIPT:
        raise ValueError(f"Give a script of at most {MAX_SCRIPT >> 10} KiB, as text or as files")
    return rows


def profile(work, program):
    """Rules of the locked process. Paths are data here, so quote them."""
    quote = lambda p: json.dumps(str(p), ensure_ascii=False)  # noqa: E731
    app = next((p for p in program.parents if p.suffix == ".app"), program.parent)
    own = " ".join(f"(subpath {quote(p)})" for p in (work, app, WORKER.parent))
    return f"""(version 1)
(allow default)
(deny network*)
(deny mach-lookup)
(deny appleevent-send)
(deny lsopen)
(deny process-exec*)
(allow process-exec* (literal {quote(program)}))
(deny process-fork)
(deny signal)
(allow signal (target self))
(deny file-write*)
(allow file-write* (subpath {quote(work)}) (literal "/dev/null"))
(deny file-read-data (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var"))
(allow file-read-data {own})
"""


def _locked(program, args, work):
    """Program and arguments that keep a script inside its folder."""
    if sys.platform == "darwin" and LOCK.is_file():
        rules = work / "rules.sb"
        rules.write_text(profile(work, program), encoding="utf-8")
        return LOCK, ["-f", str(rules), str(program), *args]
    if os.getenv("STUDIO_UNLOCKED_SCRIPTS") == "1":
        return program, args
    raise ValueError(
        "Scripts can only be locked in on macOS. Nothing was run. A person who accepts that scripts of the "
        "client run with their own rights can set STUDIO_UNLOCKED_SCRIPTS=1 for this server"
    )


def _blender(mode, request, source, work, binary, timeout, locked=False):
    program = background.selected(binary)
    if not program:
        raise FileNotFoundError("Blender unavailable")
    program = Path(program).resolve()
    asked, made, report = work / f"{mode}.json", work / f"{mode}.blend", work / f"{mode}.out.json"
    asked.write_text(json.dumps(request), encoding="utf-8")
    args = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode", str(source)]
    args += ["--python-exit-code", "7", "--python", str(WORKER), "--", mode, str(asked), str(made), str(report)]
    program, args = _locked(program, args, work) if locked else (program, args)
    background._run(str(program), args, work, lambda: True, time.monotonic() + timeout)
    return json.loads(report.read_text(encoding="utf-8")), made


def _proportions(reference, layout):
    """The guide has to be as tall in heads as the drawing, or nothing will fit."""
    if reference is None or not layout:
        return []
    item = reference if isinstance(reference, Sheet) else Sheet.model_validate(reference)
    want = (item.floor - item.chin) / (item.floor - item.crown)
    if abs(want - layout["chin"]) <= OFF:
        return []
    if layout.get("animal"):
        return [
            f"The head of the skeleton is {1 - layout['chin']:.2f} of the height, in the reference {1 - want:.2f}. Start again with "
            f"choose_body and headSize {1 - want:.2f}, then run the scripts on the new body"
        ]
    return [
        f"The chin of the skeleton is at {layout['chin']:.2f} of the height, in the reference at {want:.2f}. Start again with "
        f"choose_body and headRatio {1 / max(0.01, 1 - want):.2f}, then run the scripts on the new body"
    ]


def shape_character(character, save_as=None, script=None, files=None, reference=None, arms=0, focus=None, *, binary=None):
    """Run a shaping script on a copy. Without save_as nothing is kept but the picture."""
    rows, code = sheet(reference), scripts(script, files)
    path = starter._character(character, new=False)
    target = starter._character(save_as, new=True) if save_as else None
    request = dict(sheet=rows, arms=_arms(arms), focus=_focus(focus, rows), scripts=code, keep=bool(target))
    return _work(path, target, save_as or character, request, reference, binary)


def compare_character(character, reference=None, arms=0, focus=None, *, binary=None):
    """See the whole character next to its reference. Changes nothing."""
    rows = sheet(reference)
    path = starter._character(character, new=False)
    request = dict(sheet=rows, arms=_arms(arms), focus=_focus(focus, rows), scripts=None)
    return _work(path, None, character, request, reference, binary)


def _arms(degrees):
    if not 0 <= degrees <= 85:
        raise ValueError("arms is how far the arms hang below the T pose, from 0 to 85 degrees")
    return degrees


def _focus(focus, rows):
    if focus is None:
        return None
    item = focus if isinstance(focus, Focus) else Focus.model_validate(focus)
    left, top, right, bottom = item.box
    if item.view not in {r["view"] for r in rows}:
        raise ValueError(f"The reference has no {item.view} view to look at")
    if left + 8 > right or top + 8 > bottom:
        raise ValueError("focus: box must be left, top, right, bottom")
    return item.model_dump()


def _work(path, target, name, request, reference, binary):
    if path.stat().st_size > background.MAX_INPUT:
        raise ValueError("Character file exceeds the size limit")
    with tempfile.TemporaryDirectory(prefix="studio-shape-") as tmp:
        work = Path(tmp).resolve()
        source, ran = work / "input.blend", {}
        shutil.copyfile(path, source)
        for row in request["sheet"]:
            # The locked process cannot read the folder of the user, so give it a copy.
            copy = work / f"{hashlib.sha256(row['file'].encode()).hexdigest()[:12]}{Path(row['file']).suffix.lower()}"
            if not copy.exists():
                shutil.copyfile(row["file"], copy)
            row["file"] = str(copy)
        if request["scripts"]:
            try:
                ran, source = _blender("run", request, source, work, binary, 180, locked=True)
            except TimeoutError:
                raise ValueError("The script ran for more than 3 minutes and was stopped. Nothing was written") from None
            if "error" in ran:
                said = f"\nIt printed:\n{ran['said']}" if ran.get("said") else ""
                raise ValueError(f"{ran['error']}. Nothing was written{said}")
            if ran.get("only"):
                if not request["focus"]:
                    return dict(character=name, saved=False, said=ran["said"])
                source = work / "input.blend"
        mode = "finish" if request["scripts"] and not ran.get("only") else "compare"
        done, made = _blender(mode, request | dict(scripts=None), source, work, binary, 240)
        picture = work / "picture.png"
        data = picture.read_bytes() if picture.is_file() else None
        places = work / "places.png"
        near = places.read_bytes() if places.is_file() else None
        result = dict(character=name)
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            with made.open("rb") as stream, target.open("xb") as out:
                shutil.copyfileobj(stream, out)
            result["file"] = str(target)
        elif request["scripts"]:
            result["saved"] = False
    touched = ran.get("touched", [])
    parts = done["parts"]
    result |= {k: ran[k] for k in ("touched", "removed", "said") if ran.get(k)}
    result["parts"] = [p for p in parts if p["name"] in touched] if touched else parts
    others = [p["name"] for p in parts if p not in result["parts"]]
    result |= dict(otherParts=others) if others else {}
    result["triangles"] = sum(p["triangles"] for p in parts)
    if done["sway"]:
        result["sway"] = done["sway"]
    result |= dict(views=done.get("views", []), differences=[_words(d) for d in done.get("differences", [])], notes=_proportions(reference, done["layout"]) + _notes(parts, done))
    if data:
        for key, kind, content in (("preview", "shape", data), ("closeups", "places", near)):
            if content:
                file = starter.characters_root().absolute() / "previews" / f"{name}-{kind}-{hashlib.sha256(content).hexdigest()[:12]}.png"
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
                result[key] = str(file)
    return result


def _words(spot):
    """One difference as a sentence that says what is seen, and which part to correct."""
    part = spot["part"] or "the model"
    said = dict(
        color=f"The picture shows {spot.get('picture')} here, the model {spot.get('model')}. In front is {part}: is it in the way, too large, or painted wrong?",
        missing=f"The picture has something of {spot.get('picture')} here, the model nothing" + (f". {spot['part']} has this color nearby: is it in the wrong place or too small?" if spot["part"] else ""),
        extra=f"{part} reaches where the picture is empty",
        plainer=f"The picture has lines, folds or a pattern here, {part} is plain",
        busier=f"{part} has lines or shapes here that the picture does not have",
        drawing=f"Lines and forms of {part} run differently from the picture",
    )[spot["kind"]]
    return dict(number=spot["number"], view=spot["view"], box=spot["box"], part=spot["part"], kind=spot["kind"], detail=said)


def _notes(parts, done):
    found = []
    for part in parts:
        if part["unweighted"]:
            found.append(f"{part['name']}: {part['unweighted']} points follow no bone and will stay behind")
        if part["low"][2] < -0.01 * done["layout"]["height"]:
            found.append(f"{part['name']} reaches below the floor")
    if not done["hidden"] and any(p["follows"] == "body" for p in parts):
        found.append("The base body is visible under the shapes. If they replace it, start with choose_body and visible false")
    return found


def shaping_guide():
    return GUIDE.read_text(encoding="utf-8")
