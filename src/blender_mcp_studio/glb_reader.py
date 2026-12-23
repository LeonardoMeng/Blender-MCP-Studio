"""Bounded GLB preflight. No URI resolution or scene construction."""

import json
import math
import struct
import time


class Invalid(ValueError):
    pass


class Budget(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def uint(value, minimum=0):
    require(
        type(value) is int and minimum <= value <= 0xFFFFFFFF,
        "Expected unsigned integer in range",
    )
    return value


def obj(value):
    require(isinstance(value, dict), "Expected object")
    return value


def array(value):
    require(isinstance(value, list), "Expected array")
    return value


def ref(items, index):
    require(uint(index) < len(items), "Reference out of range")
    return items[index]


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def finite(value):
    number = float(value)
    require(math.isfinite(number), "Non-finite JSON number")
    return number


class GLBReader:
    version = "glb-preflight-1"

    def __init__(self, build=None, modules=None, supported=frozenset()):
        self.supported = supported
        self.build = build
        self.modules = modules or {}
        if build:
            self.version = "glb-" + ("-".join(self.modules) or "structure") + "-1"

    def __call__(self, stream, report, limits, checkpoint):
        reader = Validation(stream, report, limits, checkpoint)
        reader.inline_images = "materials" in self.modules
        reader.supported = self.supported
        try:
            reader.run()
            if self.build:
                report.facts["graph"] = self.build(reader)
            for name, measure in self.modules.items():
                try:
                    report.facts[name] = measure(reader, report.facts["graph"])
                except Invalid as exc:
                    report.issue("invalid", reader.location, str(exc))
        except Budget as exc:
            report.issue("skipped", reader.location, str(exc))
        except Invalid as exc:
            report.issue("invalid", reader.location, str(exc))


class Validation:
    def __init__(self, stream, report, limits, checkpoint):
        self.stream, self.report, self.limits, self.checkpoint = (
            stream,
            report,
            limits,
            checkpoint,
        )
        self.inline_images = False
        self.supported = frozenset()
        self.end = time.monotonic() + limits.seconds
        self.location = "header"
        self.binary = None
        self.views = []
        self.decoded = 0
        self.index_maxima = {}

    def tick(self):
        self.checkpoint()
        if time.monotonic() >= self.end:
            raise Budget("Time budget exceeded")

    def read(self, n):
        self.tick()
        data = self.stream.read(n)
        require(len(data) == n, "Truncated file")
        return data

    def container(self):
        length = self.stream.seek(0, 2)
        self.stream.seek(0)
        if length > min(256 << 20, self.limits.file_bytes):
            raise Budget("File size limit")
        magic, version, total = struct.unpack("<4sII", self.read(12))
        require(
            magic == b"glTF" and version == 2 and total == length, "Invalid GLB header"
        )
        raw = None
        index = 0
        while self.stream.tell() < length:
            self.location = f"chunks/{index}"
            size, kind = struct.unpack("<I4s", self.read(8))
            start = self.stream.tell()
            require(size % 4 == 0 and start + size <= length, "Invalid chunk range")
            if index == 0:
                require(kind == b"JSON", "Expected JSON first")
                if size > min(8 << 20, self.limits.json_bytes):
                    raise Budget("JSON size limit")
                raw = self.read(size)
            else:
                require(kind != b"JSON", "Duplicate JSON")
                if kind == b"BIN\0":
                    require(index == 1, "BIN must follow JSON")
                    self.binary = (start, size)
                self.stream.seek(start + size)
            index += 1
        require(raw is not None, "Missing JSON")
        self.location = "json"
        # Bound Python object expansion before constructing the JSON tree.
        if sum(raw.count(token) for token in (b",", b"{", b"[")) > self.limits.items:
            raise Budget("JSON complexity limit")
        try:
            doc = obj(
                json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=unique,
                    parse_constant=finite,
                    parse_float=finite,
                )
            )
        except RecursionError:
            raise Budget("JSON depth limit") from None
        except ValueError:
            raise Invalid("Invalid JSON") from None
        require(obj(doc.get("asset")).get("version") == "2.0", "Expected glTF 2.0")
        self.tick()
        return doc

    def run(self):
        self.doc = self.container()
        self.report.facts["version"] = "2.0"
        self.required = set()
        for ext in array(self.doc.get("extensionsRequired", [])):
            require(isinstance(ext, str), "Invalid extension name")
            self.required.add(ext)
            if ext in self.supported:
                continue
            self.report.issue("unsupported", "extensionsRequired", ext[:128])
        for kind in (
            "buffers",
            "images",
            "bufferViews",
            "accessors",
            "nodes",
            "scenes",
            "meshes",
            "skins",
            "materials",
            "textures",
            "animations",
            "samplers",
            "cameras",
        ):
            self.location = kind
            for item in array(self.doc.setdefault(kind, [])):
                obj(item)
        self.dependencies()
        self.buffers()
        for i, item in enumerate(self.doc["accessors"]):
            self.location = f"accessors/{i}"
            self.tick()
            self.accessor(item)
        self.references()
        self.tick()

    def dependencies(self):
        for kind in ("buffers", "images"):
            for i, item in enumerate(self.doc[kind]):
                self.location = f"{kind}/{i}"
                if "uri" in item:
                    uri = item["uri"]
                    require(isinstance(uri, str) and uri, "Invalid URI")
                    require("bufferView" not in item, "Conflicting image sources")
                    embedded = uri[:5].lower() == "data:"
                    if embedded and kind == "images" and self.inline_images:
                        continue
                    self.report.dependencies.append(
                        dict(
                            location=self.location,
                            uri=None if embedded else uri,
                            kind="data" if embedded else "external",
                            status="unknown",
                        )
                    )
                    self.report.issue("unknown", self.location, "URI not resolved")
                elif kind == "images":
                    ref(self.doc["bufferViews"], item.get("bufferView"))

    def buffers(self):
        buffers = self.doc["buffers"]
        for i, item in enumerate(buffers):
            self.location = f"buffers/{i}"
            size = uint(item.get("byteLength"), 1)
            if "uri" not in item:
                if "EXT_meshopt_compression" in obj(item.get("extensions", {})) and (
                    i or not self.binary
                ):
                    self.report.issue(
                        "unsupported", self.location, "EXT_meshopt_compression"
                    )
                    continue
                require(
                    i == 0 and self.binary and 0 <= self.binary[1] - size <= 3,
                    "BIN length mismatch",
                )
        if self.binary:
            require(buffers and "uri" not in buffers[0], "Unbound BIN")
        for i, view in enumerate(self.doc["bufferViews"]):
            self.tick()
            self.location = f"bufferViews/{i}"
            buffer = ref(buffers, view.get("buffer"))
            start = uint(view.get("byteOffset", 0))
            length = uint(view.get("byteLength"), 1)
            require(start + length <= buffer["byteLength"], "View exceeds buffer")
            stride = view.get("byteStride")
            if "byteStride" in view:
                require(uint(stride, 4) <= 252 and stride % 4 == 0, "Invalid stride")
            compressed = "EXT_meshopt_compression" in obj(view.get("extensions", {}))
            if compressed:
                codec = obj(view["extensions"]["EXT_meshopt_compression"])
                source = ref(buffers, codec.get("buffer"))
                require(
                    uint(codec.get("byteOffset", 0)) + uint(codec.get("byteLength"), 1)
                    <= source["byteLength"],
                    "Compressed range exceeds buffer",
                )
                require(
                    uint(codec.get("count"), 1) * uint(codec.get("byteStride"), 1)
                    == length,
                    "Invalid decompressed length",
                )
                self.report.issue(
                    "unsupported", self.location, "EXT_meshopt_compression"
                )
            address = (
                None
                if compressed or "uri" in buffer or not self.binary
                else self.binary[0] + start
            )
            self.views.append((address, start, length, stride))

    def span(self, part, count, width, unit, *, sparse=False, tail=None):
        address, start, length, stride = ref(self.views, part.get("bufferView"))
        offset = uint(part.get("byteOffset", 0))
        require(offset % unit == 0 and (start + offset) % unit == 0, "Misaligned data")
        require(not sparse or stride is None, "Sparse data must be tightly packed")
        step = stride or width
        require(step >= width and step % unit == 0, "Invalid element stride")
        require(
            offset + (count - 1) * step + (tail or width) <= length,
            "Accessor exceeds bufferView",
        )
        return None if address is None else address + offset

    def accessor(self, a):
        unit = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}.get(
            uint(a.get("componentType"))
        )
        shape = a.get("type")
        require(
            unit
            and isinstance(shape, str)
            and shape in ("SCALAR", "VEC2", "VEC3", "VEC4", "MAT2", "MAT3", "MAT4"),
            "Invalid accessor type",
        )
        count = uint(a.get("count"), 1)
        matrix = shape.startswith("MAT")
        rows = 1 if shape == "SCALAR" else int(shape[-1])
        column = rows * unit
        padded = (column + 3) // 4 * 4 if matrix else column
        width = padded * (rows if matrix else 1)
        tail = width - padded + column
        align = 4 if matrix else unit
        self.decoded += count * width
        if self.decoded > self.limits.decoded_bytes:
            raise Budget("Decoded data limit")
        if "normalized" in a:
            require(
                type(a["normalized"]) is bool
                and (not a["normalized"] or a["componentType"] not in (5125, 5126)),
                "Invalid normalization",
            )
        if "bufferView" in a:
            self.span(a, count, width, align, tail=tail)
        else:
            require("byteOffset" not in a, "Offset without view")
        if "sparse" not in a:
            return
        sparse = obj(a["sparse"])
        n = uint(sparse.get("count"), 1)
        require(n <= count, "Too many sparse entries")
        indices = obj(sparse.get("indices"))
        fmt = {5121: "B", 5123: "H", 5125: "I"}.get(uint(indices.get("componentType")))
        require(fmt, "Invalid sparse index type")
        size = struct.calcsize("<" + fmt)
        address = self.span(indices, n, size, size, sparse=True)
        self.span(obj(sparse.get("values")), n, width, align, sparse=True, tail=tail)
        if address is None:
            return
        self.stream.seek(address)
        previous = -1
        while n:
            batch = min(n, 16384)
            for (value,) in struct.iter_unpack("<" + fmt, self.read(batch * size)):
                require(
                    previous < value < count, "Sparse indices unordered or out of range"
                )
                previous = value
            n -= batch

    def check_indices(self, index, vertex_count):
        """Read bounded blocks only after the accessor table passed layout checks."""
        a = ref(self.doc["accessors"], index)
        fmt = {5121: "B", 5123: "H", 5125: "I"}.get(a["componentType"])
        require(
            fmt and a["type"] == "SCALAR" and not a.get("normalized"),
            "Invalid primitive index type",
        )
        if index not in self.index_maxima:
            unit = struct.calcsize("<" + fmt)
            if "sparse" in a:
                self.report.issue(
                    "unsupported", self.location, "Sparse primitive index values"
                )
                return
            if "bufferView" not in a:
                return
            count = a["count"]
            address = self.span(a, count, unit, unit, sparse=True)
            if address is None:
                return
            self.stream.seek(address)
            largest = 0
            while count:
                batch = min(count, 16384)
                block = self.read(batch * unit)
                largest = max(
                    largest, max(v for v, in struct.iter_unpack("<" + fmt, block))
                )
                count -= batch
            self.index_maxima[index] = largest
        require(self.index_maxima[index] < vertex_count, "Vertex index out of range")

    def references(self):
        d = self.doc
        nodes = d["nodes"]
        parents = {}
        for i, node in enumerate(nodes):
            self.location = f"nodes/{i}"
            for key in ("mesh", "skin", "camera"):
                if key in node:
                    self.location = f"nodes/{i}/{key}"
                    ref(d["meshes" if key == "mesh" else key + "s"], node[key])
            for pos, child in enumerate(array(node.get("children", []))):
                self.location = f"nodes/{i}/children/{pos}"
                ref(nodes, child)
                require(child not in parents, "Repeated parent")
                parents[child] = i
        depths = {}
        for i in range(len(nodes)):
            self.tick()
            self.location = f"nodes/{i}"
            chain = []
            seen = set()
            while i not in depths and i is not None:
                require(i not in seen, "Node cycle")
                seen.add(i)
                chain.append(i)
                if len(chain) > self.limits.depth:
                    raise Budget("Hierarchy depth limit")
                i = parents.get(i)
            depth = depths.get(i, 0)
            for node in reversed(chain):
                depth += 1
                if depth > self.limits.depth:
                    raise Budget("Hierarchy depth limit")
                depths[node] = depth
        self.location = "scene"
        if "scene" in d:
            ref(d["scenes"], d["scene"])
        for scene in d["scenes"]:
            for root in array(scene.get("nodes", [])):
                ref(nodes, root)
                require(root not in parents, "Scene references non-root node")
        for i, skin in enumerate(d["skins"]):
            self.location = f"skins/{i}"
            for joint in array(skin.get("joints")):
                ref(nodes, joint)
            if "skeleton" in skin:
                ref(nodes, skin["skeleton"])
            if "inverseBindMatrices" in skin:
                ref(d["accessors"], skin["inverseBindMatrices"])
        for i, mesh in enumerate(d["meshes"]):
            self.tick()
            self.location = f"meshes/{i}"
            for j, primitive in enumerate(array(mesh.get("primitives"))):
                self.location = f"meshes/{i}/primitives/{j}"
                p = obj(primitive)
                if "KHR_draco_mesh_compression" in obj(p.get("extensions", {})):
                    ext = obj(p["extensions"]["KHR_draco_mesh_compression"])
                    ref(self.views, ext.get("bufferView"))
                    if "KHR_draco_mesh_compression" in self.required or any(
                        "bufferView" not in ref(d["accessors"], a)
                        for a in obj(p.get("attributes", {})).values()
                    ):
                        self.report.issue(
                            "unsupported", self.location, "KHR_draco_mesh_compression"
                        )
                if "indices" in p:
                    attributes = obj(p.get("attributes"))
                    require(attributes, "Missing vertex attributes")
                    vertices = ref(d["accessors"], next(iter(attributes.values())))[
                        "count"
                    ]
                    self.check_indices(p["indices"], vertices)
                if "material" in p:
                    self.location += "/material"
                    ref(d["materials"], p["material"])
                    self.location = f"meshes/{i}/primitives/{j}"
                counts = {
                    ref(d["accessors"], key)["count"]
                    for key in obj(p.get("attributes")).values()
                }
                require(len(counts) == 1, "Missing or mismatched vertex attributes")
                for attrs in array(p.get("targets", [])):
                    for index in obj(attrs).values():
                        ref(d["accessors"], index)
        for i, texture in enumerate(d["textures"]):
            self.location = f"textures/{i}"
            if "source" in texture:
                ref(d["images"], texture["source"])
            if "sampler" in texture:
                ref(d["samplers"], texture["sampler"])
        for i, material in enumerate(d["materials"]):
            self.location = f"materials/{i}"
            pbr = obj(material.get("pbrMetallicRoughness", {}))
            for block, keys in (
                (pbr, ("baseColorTexture", "metallicRoughnessTexture")),
                (material, ("normalTexture", "occlusionTexture", "emissiveTexture")),
            ):
                for key in keys:
                    if key in block:
                        ref(d["textures"], obj(block[key]).get("index"))
        for i, animation in enumerate(d["animations"]):
            self.location = f"animations/{i}"
            samplers = array(animation.get("samplers"))
            for sampler in samplers:
                for key in ("input", "output"):
                    ref(d["accessors"], obj(sampler).get(key))
            for channel in array(animation.get("channels")):
                ref(samplers, obj(channel).get("sampler"))
                target = obj(channel.get("target"))
                if "node" in target:
                    ref(nodes, target["node"])
