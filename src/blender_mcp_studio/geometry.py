"""Static GLB geometry measurements, after layout and reference validation."""

from collections import defaultdict
from itertools import repeat
import math
import struct

from .glb_reader import Budget, Invalid, require, obj

MODES = (
    "POINTS",
    "LINES",
    "LINE_LOOP",
    "LINE_STRIP",
    "TRIANGLES",
    "TRIANGLE_STRIP",
    "TRIANGLE_FAN",
)
FIELDS = ("meshes", "primitives", "vertices", "indices", "triangles")


class Unavailable(Exception):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status


def records(reader, part, count, fmt):
    """Independent bounded cursors for interleaved base and sparse streams."""
    address, _, _, stride = reader.views[part["bufferView"]]
    if address is None:
        view = reader.doc["bufferViews"][part["bufferView"]]
        if "EXT_meshopt_compression" in view.get("extensions", {}):
            raise Unavailable("unsupported", "Meshopt accessor unavailable")
        raise Unavailable("unknown", "Accessor bytes unavailable")
    offset = address + part.get("byteOffset", 0)
    item = struct.Struct("<" + fmt)
    step = stride or item.size
    while count:
        n = min(count, 1024)
        reader.stream.seek(offset)
        block = reader.read((n - 1) * step + item.size)
        for i in range(n):
            yield item.unpack_from(block, i * step)
        offset += n * step
        count -= n


def positions(reader, a):
    require(a["type"] == "VEC3", "Expected VEC3 POSITION")
    if a["componentType"] != 5126:
        raise Unavailable("unsupported", "Only float32 positions supported")
    yield from rows(reader, a, "fff")


def rows(reader, a, layout):
    """Read a validated, tightly packed element format with optional sparse overrides."""
    width = struct.calcsize("<" + layout)
    expected = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
    require(
        width
        == expected * {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5126: 4}[a["componentType"]],
        "Unexpected element layout",
    )
    base = (
        records(reader, a, a["count"], layout)
        if "bufferView" in a
        else repeat((0,) * expected, a["count"])
    )
    sparse = a.get("sparse")
    if not sparse:
        yield from base
        return
    indices = sparse["indices"]
    fmt = {5121: "B", 5123: "H", 5125: "I"}[indices["componentType"]]
    keys = records(reader, indices, sparse["count"], fmt)
    values = records(reader, sparse["values"], sparse["count"], layout)
    next_key = next(keys)[0]
    for i, value in enumerate(base):
        if i == next_key:
            value = next(values)
            next_key = next(keys, (None,))[0]
        yield value


class Bounds:
    def __init__(self):
        self.low = [math.inf] * 3
        self.high = [-math.inf] * 3

    def include(self, point):
        for i, v in enumerate(point):
            require(math.isfinite(v), "Non-finite position or transform")
            if v < self.low[i]:
                self.low[i] = v
            if v > self.high[i]:
                self.high[i] = v

    def result(self):
        size = [b - a for a, b in zip(self.low, self.high)]
        require(all(map(math.isfinite, size)), "Non-finite dimensions")
        return dict(
            min=self.low,
            max=self.high,
            size=size,
            center=[a + s / 2 for a, s in zip(self.low, size)],
        )


def merge(boxes):
    bounds = Bounds()
    found = False
    for box in boxes:
        if box is None:
            return None
        bounds.include(box["min"])
        bounds.include(box["max"])
        found = True
    return bounds.result() if found else None


def totals(items, fields=FIELDS):
    result = dict.fromkeys(fields, 0)
    for item in items:
        for field in fields:
            value = item[field]
            if value is None:
                result[field] = None
            elif result[field] is not None:
                result[field] += value
    return result


def topology(mode, n):
    require(type(mode) is int and 0 <= mode < len(MODES), "Invalid primitive mode")
    require(n >= (1, 2, 2, 2, 3, 3, 3)[mode], "Too few elements for topology")
    if mode == 1:
        require(n % 2 == 0, "Incomplete line")
    if mode == 4:
        require(n % 3 == 0, "Incomplete triangle")
        return n // 3
    return n - 2 if mode in (5, 6) else 0


def measure_primitive(reader, p, instances):
    attrs = p["attributes"]
    accessors = reader.doc["accessors"]
    index = accessors[p["indices"]] if "indices" in p else None
    mode = p.get("mode", 4)
    vertices = accessors[next(iter(attrs.values()))]["count"]
    count = index["count"] if index else vertices
    result = dict(
        vertices=vertices,
        indices=count if index else 0,
        triangles=None,
        local_bounds=None,
        attributes=dict(
            normal="NORMAL" in attrs,
            tangent="TANGENT" in attrs,
            uv=sorted(k for k in attrs if k.startswith("TEXCOORD_")),
            colors=sorted(k for k in attrs if k.startswith("COLOR_")),
        ),
    )
    try:
        result["triangles"] = topology(mode, count)
        result["mode"] = MODES[mode]
        if "indices" in p and "sparse" in index:
            raise Unavailable("unsupported", "Sparse index values not verified")
        if "POSITION" not in attrs:
            raise Unavailable("unknown", "Missing POSITION")
        a = accessors[attrs["POSITION"]]
        draco = "KHR_draco_mesh_compression"
        if draco in p.get("extensions", {}) and (
            draco in reader.required or "bufferView" not in a
        ):
            raise Unavailable("unsupported", "Draco positions unavailable")
        local = Bounds()
        worlds = [(m, Bounds()) for m in instances]
        interval = max(1, 1024 // (1 + len(worlds)))
        for i, (x, y, z) in enumerate(positions(reader, a)):
            if i % interval == 0:
                reader.tick()
            local.include((x, y, z))
            for j, (m, box) in enumerate(worlds):
                if j and j % 1024 == 0:
                    reader.tick()
                box.include(
                    (
                        m[0] * x + m[4] * y + m[8] * z + m[12],
                        m[1] * x + m[5] * y + m[9] * z + m[13],
                        m[2] * x + m[6] * y + m[10] * z + m[14],
                    )
                )
        transformed = [b.result() for _, b in worlds]
        result.update(status="measured", local_bounds=local.result())
        return result, transformed
    except (Unavailable, Invalid) as exc:
        status = exc.status if isinstance(exc, Unavailable) else "invalid"
        result.update(status=status, reason=str(exc))
        reader.report.issue(status, reader.location, str(exc))
        return result, [None] * len(instances)


def measure(reader, graph):
    doc = reader.doc
    objects = {item["locator"]: item for item in graph["components"]}
    users = defaultdict(list)
    for i, node in enumerate(doc["nodes"]):
        if "EXT_mesh_gpu_instancing" in obj(node.get("extensions", {})):
            reader.report.issue(
                "unsupported", f"/nodes/{i}", "GPU instance transforms unavailable"
            )
            return {"status": "unsupported", "reason": "EXT_mesh_gpu_instancing"}
        if "mesh" in node:
            users[node["mesh"]].append(i)
    meshes = []
    instances = {}
    work = reader.limits.geometry_work
    for i, mesh in enumerate(doc["meshes"]):
        path = f"/meshes/{i}"
        reader.location = path
        nodes = users[i]
        matrices = [objects[f"/nodes/{n}"]["world_matrix"] for n in nodes]
        boxes = [Bounds() for _ in nodes]
        parts = []
        require(mesh["primitives"], "Mesh has no primitives")
        for j, p in enumerate(mesh["primitives"]):
            reader.location = f"{path}/primitives/{j}"
            reader.tick()
            n = doc["accessors"][next(iter(p["attributes"].values()))]["count"]
            work -= n * (1 + len(nodes))
            if work < 0:
                raise Budget("Vertex transform budget exceeded")
            part, worlds = measure_primitive(reader, p, matrices)
            part["id"] = objects[reader.location]["id"]
            parts.append(part)
            for k, box in enumerate(worlds):
                if box is None:
                    boxes[k] = None
                elif boxes[k] is not None:
                    boxes[k].include(box["min"])
                    boxes[k].include(box["max"])
        counts = totals(parts, FIELDS[2:])
        counts.update(meshes=1, primitives=len(parts))
        mesh_id = objects[path]["id"]
        meshes.append(
            dict(
                id=mesh_id,
                counts=counts,
                parts=parts,
                local_bounds=merge(p["local_bounds"] for p in parts),
            )
        )
        for node, box in zip(nodes, boxes):
            instances[node] = dict(
                node=objects[f"/nodes/{node}"]["id"],
                mesh=mesh_id,
                world_bounds=box.result() if box else None,
            )
    scenes = []
    visits = 0
    for i, scene in enumerate(doc["scenes"]):
        reader.location = f"/scenes/{i}"
        pending = list(scene.get("nodes", []))
        members = []
        while pending:
            visits += 1
            if visits > reader.limits.items:
                raise Budget("Scene traversal limit")
            if visits % 1024 == 0:
                reader.tick()
            node = pending.pop()
            if node in instances:
                members.append(node)
            pending.extend(doc["nodes"][node].get("children", []))
        scenes.append(
            dict(
                id=objects[reader.location]["id"],
                instances=[instances[n]["node"] for n in members],
                counts=totals(
                    meshes[doc["nodes"][n]["mesh"]]["counts"] for n in members
                ),
                world_bounds=merge(instances[n]["world_bounds"] for n in members),
            )
        )
    reader.tick()
    return dict(
        unit="m",
        coordinates="glTF right-handed +Y up",
        pose="static_base",
        bounds_method="all POSITION entries",
        resources=totals(m["counts"] for m in meshes),
        meshes=meshes,
        instances=list(instances.values()),
        scenes=scenes,
    )
