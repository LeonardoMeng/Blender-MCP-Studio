"""Request and response checks shared by both Blender mesh paths."""

import math


def request(level, object_name, frame=None, view_layer=None):
    if level != "geometry":
        if any(x is not None for x in (object_name, frame, view_layer)):
            raise ValueError("Mesh selection requires geometry level")
        return
    if not isinstance(object_name, str) or not object_name.strip():
        raise ValueError("Expected a mesh name")
    if frame is not None and (
        type(frame) is not int or not -1048574 <= frame <= 1048574
    ):
        raise ValueError("Expected a Blender integer frame")
    if view_layer is not None and (
        not isinstance(view_layer, str) or not view_layer.strip()
    ):
        raise ValueError("Expected a view layer")


def _vector(values, n):
    if (
        not isinstance(values, list)
        or len(values) != n
        or not all(type(v) in (int, float) and math.isfinite(v) for v in values)
    ):
        raise ValueError("Invalid numeric vector")


def _bounds(box, count):
    if not count and box is None:
        return
    if not count:
        raise ValueError("Empty mesh has bounds")
    for key in ("min", "max", "size"):
        _vector(box[key], 3)
    for a, b, s in zip(box["min"], box["max"], box["size"]):
        if a > b or not math.isclose(b - a, s):
            raise ValueError("Inconsistent bounds")


def validate(data, object_name, frame=None, view_layer=None):
    try:
        graph = data["graph"]
        geo = data["geometry"]
        uid = geo["objectId"]
        node = graph["nodes"][uid]
        source = geo["source"]
        result = geo["evaluated"]
        _vector([data["subframe"]], 1)
        if not 0 <= data["subframe"] <= 1 or geo["coordinates"] != "Blender XYZ, Z up":
            raise ValueError("Invalid observation basis")
        if geo["unitSystem"] == "NONE":
            if geo["metersPerUnit"] is not None:
                raise ValueError("Unspecified physical units")
        else:
            _vector([geo["metersPerUnit"]], 1)
            if (
                geo["unitSystem"] not in ("METRIC", "IMPERIAL")
                or geo["metersPerUnit"] <= 0
            ):
                raise ValueError("Invalid length scale")
        for names in (
            source["vertexGroups"],
            source["shapeKeys"],
            source["uvLayers"],
            result["uvLayers"],
        ):
            if not isinstance(names, list) or not all(
                isinstance(name, str) for name in names
            ):
                raise ValueError("Invalid mesh attribute names")
        for constraint in geo["constraints"]:
            _vector([constraint["influence"]], 1)
            target = constraint["target"]
            if target is not None and not isinstance(target["name"], str):
                raise ValueError("Invalid target")
        if (
            node["name"] != object_name
            or node["objectType"] != "MESH"
            or geo["mode"] != "VIEWPORT"
            or geo["vertexCorrespondence"] != "unknown"
            or (frame is not None and (data["frame"] != frame or data["subframe"] != 0))
            or (view_layer is not None and data["viewLayer"] != view_layer)
        ):
            raise ValueError("Mesh observation mismatch")
        if not any(
            e["relation"] == "visibility"
            and e["target"] == uid
            and e["inLayer"]
            and graph["nodes"][e["source"]]["name"] == data["viewLayer"]
            for e in graph["edges"]
        ):
            raise ValueError("Missing mesh in layer")
        if not any(
            e["source"] == uid
            and e["relation"] == "data"
            and e["target"] == source["meshId"]
            and graph["nodes"][e["target"]]["kind"] == "MESH"
            for e in graph["edges"]
        ):
            raise ValueError("Missing source mesh")
        for m in (
            source["basis"],
            source["parentInverse"],
            source["localMatrix"],
            result["worldMatrix"],
        ):
            if len(m) != 4:
                raise ValueError("Invalid transform")
            for row in m:
                _vector(row, 4)
        for item in (source, result):
            for color in item["colors"]:
                if not all(
                    isinstance(color[k], str) for k in ("name", "domain", "type")
                ):
                    raise ValueError("Invalid color attribute")
            for k in ("vertices", "edges", "faces", "triangles"):
                if type(item[k]) is not int or item[k] < 0:
                    raise ValueError("Invalid mesh count")
            _bounds(item["localBounds"], item["vertices"])
        _bounds(result["worldBounds"], result["vertices"])
        for i, region in enumerate(source["regions"]):
            islands = region["islands"]
            counts = [n["faces"] for n in islands]
            if (
                region["slot"] != i
                or not isinstance(region["material"], (str, type(None)))
                or any(
                    type(n) is not int or n < 0
                    for n in (region["faces"], region["islandCount"], *counts)
                )
                or len(islands) != min(64, region["islandCount"])
                or sum(counts) > region["faces"]
                or (len(islands) < 64 and sum(counts) != region["faces"])
            ):
                raise ValueError("Invalid material region")
            for island in islands:
                _bounds(island["bounds"], island["faces"])
        for i, m in enumerate(geo["modifiers"]):
            if not all(isinstance(m[k], str) for k in ("name", "type")):
                raise ValueError("Invalid modifier")
            if (
                m["index"] != i
                or type(m["viewport"]) is not bool
                or type(m["render"]) is not bool
            ):
                raise ValueError("Invalid modifier stack")
    except (KeyError, IndexError, TypeError, OverflowError) as exc:
        raise ValueError("Malformed mesh capture") from exc
