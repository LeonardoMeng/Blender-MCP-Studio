"""Validation and read-only comparison for Blender performance evidence."""

import math

from .modifier_capture import finite, require


def curves(items):
    for f in items:
        require(isinstance(f["path"], str) and type(f["index"]) is int)
        previous = -math.inf
        for k in f["keys"]:
            require(previous <= k["frame"] and isinstance(k["value"], (int, float)))
            require(k["interpolation"] and len(k["left"]) == len(k["right"]) == 2)
            previous = k["frame"]
        for sample in f["samples"]:
            require(len(sample) == 2)


def validate(data):
    try:
        graph = data["graph"]
        report = data["animation"]
        finite(report)
        require(report["verification"] == "definitions_only")
        t = report["timeline"]
        require(t["current"] == data["frame"] and t["subframe"] == data["subframe"])
        require(t["start"] <= t["end"] and t["fps"] > 0 and t["fpsBase"] > 0)
        require(math.isclose(t["effectiveFps"], t["fps"] / t["fpsBase"]))
        objects = report["objects"]
        require(
            set(objects)
            == {e["target"] for e in graph["edges"] if e["relation"] == "reachable"}
        )
        links = {
            (e["source"], e["slot"], e["target"])
            for e in graph["edges"]
            if e["relation"] == "material"
        }
        for uid, obj in objects.items():
            for bone in obj["bones"]:
                require(bone["id"] == uid + "/" + bone["name"])
            for m in obj["materials"]:
                require((uid, m["slot"], m["material"]) in links)
        shapes = report["shapeKeys"]
        require(
            {o["shapeKeys"] for o in objects.values() if o["shapeKeys"]} == set(shapes)
        )
        for keys in shapes.values():
            names = {b["name"] for b in keys["blocks"]}
            require(len(names) == len(keys["blocks"]) and keys["basis"] in names)
            require(len({b["path"] for b in keys["blocks"]}) == len(names))
            for block in keys["blocks"]:
                require(block["minimum"] <= block["maximum"] and block["path"])
                require(
                    type(block["value"]) in (float, int)
                    and type(block["muted"]) is bool
                )
                if keys["relative"]:
                    require(block["relativeTo"] in names)

        slots = {}
        for aid, a in report["actions"].items():
            allowed = {s["handle"] for s in a["slots"]}
            require(len(allowed) == len(a["slots"]))
            require(a["layout"] in ("legacy", "layered"))
            require(a["frames"][0] <= a["frames"][1])
            slots[aid] = allowed
            for channel in a["channels"]:
                require(
                    channel["slot"] in allowed
                    if a["layout"] == "layered"
                    else channel["slot"] is None
                )
                curves(channel["curves"])

        used = set()

        def binding(ref):
            if ref is None:
                return
            aid = ref["action"]
            require(aid in slots and (ref["slot"] is None or ref["slot"] in slots[aid]))
            expected = (
                "bound"
                if ref["slot"] is not None
                else (
                    "legacy"
                    if report["actions"][aid]["layout"] == "legacy"
                    else "unresolved"
                )
            )
            require(ref["slotState"] == expected)
            used.add(aid)

        def strips(items, prefix):
            for i, s in enumerate(items):
                require(s["id"] == f"{prefix}/{i}" and s["start"] <= s["end"])
                if s["type"] == "CLIP":
                    require(
                        s["sourceStart"] <= s["sourceEnd"]
                        and s["repeat"] > 0
                        and s["scale"] > 0
                    )
                require(type(s["muted"]) is bool and s["blend"])
                binding(s["binding"])
                curves(s["curves"])
                strips(s["children"], s["id"])

        for oid, owner in report["owners"].items():
            binding(owner["active"])
            for i, track in enumerate(owner["tracks"]):
                require(
                    track["id"] == f"{oid}/track/{i}" and type(track["muted"]) is bool
                )
                strips(track["strips"], track["id"])
            for driver in owner["drivers"]:
                require(
                    driver["owner"]["id"] == oid
                    and driver["verification"] == "unverified"
                )
                require(isinstance(driver["path"], str))
                for var in driver["variables"]:
                    for target in var["targets"]:
                        require(isinstance(target["path"], str))
        require(used == set(slots))
    except (
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as exc:
        raise ValueError("Malformed performance capture") from exc


def compare_export(data, glb_report):
    """Inventory differences for a caller-selected pair, without asserting provenance."""
    validate(data)
    report = data["animation"]
    controls = []
    for uid, owner in report["owners"].items():
        if owner["active"]:
            controls.append(
                dict(owner=uid, kind="activeBinding", binding=owner["active"])
            )
        for driver in owner["drivers"]:
            controls.append(
                dict(
                    owner=uid, kind="driver", path=driver["path"], index=driver["index"]
                )
            )
        for track in owner["tracks"]:
            controls.append(dict(owner=uid, kind="nla", track=track["id"]))
    for aid, action in report["actions"].items():
        for slot in action["slots"]:
            controls.append(dict(owner=aid, kind="actionSlot", slot=slot["handle"]))
    for uid, shape in report["shapeKeys"].items():
        for block in shape["blocks"]:
            controls.append(
                dict(owner=uid, kind="shapeKeyDefinition", path=block["path"])
            )
    for uid, obj in report["objects"].items():
        for bone in obj["bones"]:
            if bone["constraints"] or bone["customProperties"]:
                controls.append(dict(owner=uid, kind="boneControl", bone=bone["id"]))
    clips = glb_report.get("facts", {}).get("animations", {}).get("clips")
    measured = [
        dict(
            clip=c["id"],
            target=ch["node"],
            property=ch["property"],
            keyframes=ch["keyframes"],
        )
        for c in clips or []
        for ch in c["channels"]
        if ch["status"] == "measured"
    ]
    return dict(
        snapshotId=data["snapshotId"],
        glbStatus=glb_report.get("status"),
        measuredChannels=measured,
        unverifiedSourceControls=controls,
        correspondence="unverified",
    )
