# SPDX-License-Identifier: MIT
"""Write notes about origin, or the VRM 1.0 extensions, into a finished GLB. No Blender.

Follows the public specification at https://github.com/vrm-c/vrm-specification. A VRM file is a GLB
that also says which node is which human bone, which morph target is which expression, what swings,
and who may use the model.
"""

import json
import math
import struct

LICENSE = "https://vrm.dev/licenses/1.0/"
FINGERS = [
    f"{finger}{part}"
    for finger, parts in dict(
        Thumb=("Metacarpal", "Proximal", "Distal"),
        **{f: ("Proximal", "Intermediate", "Distal") for f in ("Index", "Middle", "Ring", "Little")},
    ).items()
    for part in parts
]
LIMBS = (
    "UpperLeg", "LowerLeg", "Foot", "Toes", "Shoulder", "UpperArm", "LowerArm", "Hand", *FINGERS,
)  # fmt: skip
HUMAN = ("hips", "spine", "chest", "upperChest", "neck", "head", "leftEye", "rightEye", "jaw") + tuple(
    side + limb for side in ("left", "right") for limb in LIMBS
)
NEEDED = ("hips", "spine", "head") + tuple(
    side + limb
    for side in ("left", "right")
    for limb in ("UpperLeg", "LowerLeg", "Foot", "UpperArm", "LowerArm", "Hand")
)
EXPRESSIONS = ("happy", "angry", "sad", "relaxed", "surprised", "blink", "blinkLeft", "blinkRight")
# These already close the eyes in part. A full blink on top would push the lids too far.
SQUINTS = ("happy", "angry", "sad")
RATE = 60  # Updates per second that the spring stiffness is meant for
# Live springs lag behind fast turns and fold long tails. Judged by eye in three-vrm at 1, 2 and 4.
TIGHT = 3


def unpack(data):
    """The JSON part and everything after it."""
    magic, version, _, size, kind = struct.unpack_from("<4sIII4s", data)
    if magic != b"glTF" or version != 2 or kind != b"JSON":
        raise ValueError("Not a GLB file")
    return json.loads(data[20 : 20 + size]), data[20 + size :]


def pack(tree, rest):
    text = json.dumps(tree, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    return struct.pack("<4sIII4s", b"glTF", 2, 20 + len(text) + len(rest), len(text), b"JSON") + text + rest


def credits(packs, standard, parts, motions):
    """Everything from elsewhere in a character: body, parts and motions, each once."""
    pack = packs.get((standard or "").split("/")[0])
    rows = [dict(used="body", **{k: pack[k] for k in ("title", "author", "url", "license")})] if pack else []
    rows += [dict(used=f"part {p['name']}", **s) for p in parts for s in p["sources"]]
    rows += [dict(used=f"motion {name}", **s) for name, s in motions.items()]
    return [r for i, r in enumerate(rows) if r not in rows[:i]]


def origin(sources):
    """One line for each thing from elsewhere. Unknown stays visible."""
    rows = []
    for s in sources:
        row = f"{s.get('title') or 'unknown'} by {s.get('author') or 'unknown'}, {s.get('license') or 'license unknown'}"
        if s.get("url"):
            row += f", {s['url']}"
        if row not in rows:
            rows.append(row)
    return rows


def label(tree, name, sources):
    """Origin of the bodies, parts and motions, where glTF has a place for it."""
    asset = tree["asset"]
    asset["extras"] = dict(title=name, sources=sources)
    if sources:
        asset["copyright"] = "; ".join(origin(sources))


def _springs(tree, nodes, springs):
    """Chains of bones as spring bones, with an empty node at each tip, as the format asks."""
    out = dict(specVersion="1.0", colliders=[], colliderGroups=[], springs=[])
    groups = {}
    for row in springs:
        if row["part"] not in groups:
            first = len(out["colliders"])
            for c in row["colliders"]:
                shape = dict(offset=c["from"], radius=c["radius"])
                shape = dict(capsule=shape | dict(tail=c["to"])) if "to" in c else dict(sphere=shape)
                out["colliders"].append(dict(node=nodes[c["bone"]], shape=shape))
            groups[row["part"]] = len(out["colliderGroups"]) if row["colliders"] else None
            if row["colliders"]:
                out["colliderGroups"].append(
                    dict(name=row["part"], colliders=list(range(first, len(out["colliders"]))))
                )
        joints = []
        for i, (bone, size) in enumerate(zip(row["bones"], row["lengths"])):
            t = i / max(1, len(row["bones"]) - 1)
            swing = row["stiff"][0] + (row["stiff"][1] - row["stiff"][0]) * t  # Swings per second
            joints.append(
                dict(
                    node=nodes[bone],
                    hitRadius=row["hit"],
                    stiffness=(2 * math.pi * swing) ** 2 * size / RATE * TIGHT,
                    dragForce=row["drag"],
                    gravityPower=0.0,
                )
            )
        tip = len(tree["nodes"])
        tree["nodes"].append(dict(name=row["bones"][-1] + "_end", translation=[0, row["lengths"][-1], 0]))
        tree["nodes"][nodes[row["bones"][-1]]].setdefault("children", []).append(tip)
        joints.append(dict(node=tip))
        spring = dict(name=row["bones"][0].rsplit("_", 1)[0], joints=joints)
        if groups[row["part"]] is not None:
            spring["colliderGroups"] = [groups[row["part"]]]
        out["springs"].append(spring)
    return {k: v for k, v in out.items() if v}


def convert(tree, name, author, sources, springs):
    """Turn the tree of a GLB without animations into a VRM 1.0 avatar."""
    nodes = {}
    for index, node in enumerate(tree["nodes"]):
        nodes.setdefault(node.get("name"), index)
    lacks = [b for b in NEEDED if b not in nodes]
    if lacks:
        raise ValueError(f"VRM needs bones that are missing: {', '.join(lacks)}")
    meta = dict(
        name=name, authors=[author], licenseUrl=LICENSE, avatarPermission="onlyAuthor",
        allowExcessivelyViolentUsage=False, allowExcessivelySexualUsage=False,
        commercialUsage="personalNonProfit", allowPoliticalOrReligiousUsage=False,
        allowAntisocialOrHateUsage=False, creditNotation="required", allowRedistribution=False,
        modification="prohibited",
    )  # fmt: skip
    if sources:
        meta["thirdPartyLicenses"] = "\n".join(origin(sources))
    preset = {}
    for index, node in enumerate(tree["nodes"]):
        names = tree["meshes"][node["mesh"]].get("extras", {}).get("targetNames", []) if "mesh" in node else []
        for i, key in enumerate(names):
            if key in EXPRESSIONS:
                row = preset.setdefault(
                    key, dict(morphTargetBinds=[], overrideBlink="blend" if key in SQUINTS else "none")
                )
                row["morphTargetBinds"].append(dict(node=index, index=i, weight=1.0))
    main = dict(
        specVersion="1.0",
        meta=meta,
        humanoid=dict(humanBones={b: dict(node=nodes[b]) for b in HUMAN if b in nodes}),
    )
    if preset:
        main["expressions"] = dict(preset=preset)
    tree.setdefault("extensions", {})["VRMC_vrm"] = main
    used = ["VRMC_vrm"]
    if springs:
        tree["extensions"]["VRMC_springBone"] = _springs(tree, nodes, springs)
        used.append("VRMC_springBone")
    tree["extensionsUsed"] = sorted({*tree.get("extensionsUsed", []), *used})
    return dict(bones=len(main["humanoid"]["humanBones"]), expressions=sorted(preset), springs=len(springs))
