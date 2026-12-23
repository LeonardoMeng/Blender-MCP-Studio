"""Export a character for use outside Blender: GLB with its motions, or a VRM 1.0 avatar.

The worker loads its own file again and compares it with the character, so a file is only written
when it still shows the same thing.
"""

import re
from pathlib import Path

from . import core, starter

WORKER = Path(__file__).with_name("_blender_export.py").resolve()
FORMATS = ("glb", "vrm")
SAME = 0.002  # Share of the body height that a point may be off after loading the file again
VRM_TERMS = (
    "Only the author may use the avatar, no commercial use, no changes, no redistribution. These are the "
    "strictest VRM terms. Tell the user, who can loosen them in a VRM editor"
)


def exports_root():
    return core.location("STUDIO_EXPORTS", "exports")


def judge(made):
    """What was lost or changed on the way. Anything here means the file is not usable."""
    found = [f"{name} is missing in the file" for name in made["lost"]]
    for label, row in made["worst"].items():
        if row["size"] > SAME:
            found.append(f"{label}: {row['object']} is off by {row['size']:.1%} of the body height")
    return found


def warn(made):
    """Things that stay behind, or look different elsewhere."""
    found = []
    for row in made["materials"]:
        before, after = row["before"], row["after"]
        if before is None:
            found.append(f"Material {row['name']} is not a Principled BSDF, so its look cannot be exported")
            continue
        for name, value in before.items():
            if value == "nodes":
                found.append(f"Material {row['name']}: {name} is made by nodes. Bake it to an image to keep it")
            elif not after or not _close(value, after[name]):
                found.append(f"Material {row['name']}: {name} differs in the file")
    if made["leftOut"]:
        found.append(f"Not attached to the character and left out: {', '.join(made['leftOut'])}")
    if made["otherActions"]:
        found.append(f"Actions that move neither body nor face were left out: {', '.join(made['otherActions'])}")
    if made["stays"]:
        found.append(f"VRM avatars hold no motions. Export glb as well to deliver {', '.join(made['stays'])}")
    return found


def _close(a, b):
    if isinstance(a, str) or isinstance(b, str):
        return a == b
    pairs = zip(a, b) if isinstance(a, list) else [(a, b)]
    return all(abs(x - y) < 0.01 for x, y in pairs)


def export_character(character, format="glb", save_as=None, author=None, *, binary=None):
    if format not in FORMATS:
        raise ValueError(f"Choose a format from {', '.join(FORMATS)}")
    author = (author or "").strip()
    if format == "vrm" and not author:
        raise ValueError("A VRM file has to name its author. Ask the user which name to write, do not guess it")
    path = starter._character(character, new=False)
    name = character if save_as is None else save_as
    if not isinstance(name, str) or not re.fullmatch(r"\w[\w \-]{0,79}", name):
        raise ValueError("Use a plain file name: letters, digits, spaces, _ or -")
    target = exports_root().absolute() / f"{name}.{format}"
    if target.exists():
        raise ValueError(f"{target.name} already exists. Choose another save_as")

    def accept(made):
        if "problem" in made:
            raise ValueError(f"{made['problem']}. Nothing was written")
        faults = judge(made)
        if faults:
            raise ValueError(f"The exported file does not match the character, nothing was written. {'; '.join(faults)}")

    request = dict(format=format, name=name, author=author, packs=starter.DATA["packs"])
    made = starter._run("export", request, target, blend=path, binary=binary, worker=WORKER, accept=accept)
    result = dict(
        character=character,
        file=str(target),
        format=format,
        bytes=target.stat().st_size,
        height=round(made["height"], 3),
        **{k: made[k] for k in ("triangles", "joints", "materials", "images", "motions", "expressions", "sources")},
        compared=dict(looks=len(made["worst"]), farthest=round(max(r["size"] for r in made["worst"].values()), 5)),
        warnings=warn(made),
    )
    result["materials"] = len(made["materials"])
    if made["avatar"]:
        result["avatar"] = made["avatar"] | dict(author=author, terms=VRM_TERMS)
    return result
