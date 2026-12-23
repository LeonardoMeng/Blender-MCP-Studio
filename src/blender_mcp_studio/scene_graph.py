"""Version-local GLB structure. No asset matching or geometry measurements."""

import hashlib
import math

from .glb_reader import Budget, require


KINDS = {
    "scenes": "scene",
    "nodes": "node",
    "meshes": "mesh",
    "skins": "skin",
    "materials": "material",
    "textures": "texture",
    "images": "image",
    "samplers": "texture_sampler",
    "animations": "animation",
    "cameras": "camera",
}


def vector(values, n):
    require(
        isinstance(values, list)
        and len(values) == n
        and all(type(v) in (int, float) and -1e308 <= v <= 1e308 for v in values),
        "Invalid transform components",
    )
    return [float(value) for value in values]


def local_matrix(node):
    """glTF column-major T * R * S, quaternion in xyzw order."""
    if "matrix" in node:
        require(
            not any(k in node for k in ("translation", "rotation", "scale")),
            "Matrix and TRS conflict",
        )
        matrix = vector(node["matrix"], 16)
        require(matrix[3::4] == [0, 0, 0, 1], "Expected affine matrix")
        return matrix
    tx, ty, tz = vector(node.get("translation", [0, 0, 0]), 3)
    sx, sy, sz = vector(node.get("scale", [1, 1, 1]), 3)
    q = vector(node.get("rotation", [0, 0, 0, 1]), 4)
    length = math.hypot(*q)
    require(abs(length - 1) <= 1e-4, "Expected unit quaternion")
    x, y, z, w = (v / length for v in q)
    return [
        sx * (1 - 2 * (y * y + z * z)),
        sx * (2 * (x * y + z * w)),
        sx * (2 * (x * z - y * w)),
        0,
        sy * (2 * (x * y - z * w)),
        sy * (1 - 2 * (x * x + z * z)),
        sy * (2 * (y * z + x * w)),
        0,
        sz * (2 * (x * z + y * w)),
        sz * (2 * (y * z - x * w)),
        sz * (1 - 2 * (x * x + y * y)),
        0,
        tx,
        ty,
        tz,
        1,
    ]


def multiply(a, b):
    return [
        sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4))
        for c in range(4)
        for r in range(4)
    ]


class Graph:
    def __init__(self, reader, digest):
        self.reader = reader
        self.doc = reader.doc
        self.digest = digest
        self.components = {}
        self.links = []

    def reserve(self, location):
        self.reader.location = location
        if len(self.components) + len(self.links) >= self.reader.limits.graph_items:
            raise Budget("Component and relation limit")
        self.reader.tick()

    def add(self, path, kind, data):
        self.reserve(path)
        require(path not in self.components, "Duplicate component locator")
        name = data.get("name")
        require("name" not in data or isinstance(name, str), "Invalid component name")
        key = hashlib.sha256(f"{self.digest}:{kind}:{path}".encode()).hexdigest()
        self.components[path] = dict(id=key, kind=kind, locator=path, name=name)

    def edge(self, source, relation, target, via, **details):
        self.reserve(via)
        require(target in self.components, "Unresolved component reference")
        a, b = self.components[source], self.components[target]
        self.links.append(
            dict(
                source=a["id"],
                source_kind=a["kind"],
                relation=relation,
                target=b["id"],
                target_kind=b["kind"],
                via=via,
                **details,
            )
        )

    def nodes(self):
        nodes = self.doc["nodes"]
        for i, scene in enumerate(self.doc["scenes"]):
            path = f"/scenes/{i}"
            roots = scene.get("nodes", [])
            require(len(roots) == len(set(roots)), "Repeated scene root")
            for pos, root in enumerate(roots):
                self.edge(path, "root_node", f"/nodes/{root}", f"{path}/nodes/{pos}")
        children = set()
        for i, node in enumerate(nodes):
            path = f"/nodes/{i}"
            self.reader.location = path
            self.components[path]["local_matrix"] = local_matrix(node)
            self.components[path]["source_transform"] = {
                k: node[k]
                for k in ("matrix", "translation", "rotation", "scale")
                if k in node
            }
            for pos, child in enumerate(node.get("children", [])):
                children.add(child)
                self.edge(
                    path, "parent_of", f"/nodes/{child}", f"{path}/children/{pos}"
                )
            for key, relation, collection in (
                ("mesh", "uses_mesh", "meshes"),
                ("skin", "bound_to", "skins"),
                ("camera", "uses_camera", "cameras"),
            ):
                if key in node:
                    self.edge(
                        path, relation, f"/{collection}/{node[key]}", f"{path}/{key}"
                    )
        # Preflight guarantees a forest. Compute once even for roots shared by scenes.
        pending = [(i, None) for i in range(len(nodes)) if i not in children]
        while pending:
            i, parent = pending.pop()
            self.reader.tick()
            self.reader.location = f"/nodes/{i}"
            component = self.components[self.reader.location]
            local = component["local_matrix"]
            world = local if parent is None else multiply(parent, local)
            require(all(math.isfinite(v) for v in world), "Non-finite world transform")
            component["world_matrix"] = world
            pending.extend((child, world) for child in nodes[i].get("children", []))

    def resources(self):
        for i, mesh in enumerate(self.doc["meshes"]):
            path = f"/meshes/{i}"
            target_count = None
            for j, p in enumerate(mesh["primitives"]):
                part = f"{path}/primitives/{j}"
                self.add(part, "primitive", {})
                self.edge(path, "has_primitive", part, part)
                if "material" in p:
                    self.edge(
                        part,
                        "uses_material",
                        f"/materials/{p['material']}",
                        part + "/material",
                    )
                targets = p.get("targets", [])
                if target_count is None:
                    target_count = len(targets)
                    for k in range(target_count):
                        # One logical morph slot per mesh, backed by each primitive.
                        slot = f"{path}/primitives/0/targets/{k}"
                        self.add(slot, "morph_target", {})
                        self.edge(path, "has_morph_target", slot, f"{part}/targets/{k}")
                require(
                    len(targets) == target_count, "Inconsistent morph target counts"
                )
                for k in range(len(targets)):
                    self.edge(
                        part,
                        "contributes_to",
                        f"{path}/primitives/0/targets/{k}",
                        f"{part}/targets/{k}",
                    )
        for i, skin in enumerate(self.doc["skins"]):
            path = f"/skins/{i}"
            for j, node in enumerate(skin["joints"]):
                self.edge(path, "has_joint", f"/nodes/{node}", f"{path}/joints/{j}")
            if "skeleton" in skin:
                self.edge(
                    path,
                    "skeleton_root",
                    f"/nodes/{skin['skeleton']}",
                    path + "/skeleton",
                )
        for i, material in enumerate(self.doc["materials"]):
            path = f"/materials/{i}"
            for prefix, block, slots in (
                (
                    "",
                    material,
                    ("normalTexture", "occlusionTexture", "emissiveTexture"),
                ),
                (
                    "pbrMetallicRoughness/",
                    material.get("pbrMetallicRoughness", {}),
                    ("baseColorTexture", "metallicRoughnessTexture"),
                ),
            ):
                for slot in slots:
                    if slot in block:
                        self.edge(
                            path,
                            "uses_texture",
                            f"/textures/{block[slot]['index']}",
                            f"{path}/{prefix}{slot}/index",
                            slot=slot,
                        )
        for i, texture in enumerate(self.doc["textures"]):
            path = f"/textures/{i}"
            for key, collection in (("source", "images"), ("sampler", "samplers")):
                if key in texture:
                    self.edge(
                        path,
                        "uses_" + KINDS[collection],
                        f"/{collection}/{texture[key]}",
                        path + "/" + key,
                    )

    def animations(self):
        for i, animation in enumerate(self.doc["animations"]):
            path = f"/animations/{i}"
            for j, channel in enumerate(animation["channels"]):
                part = f"{path}/channels/{j}"
                self.add(part, "channel", {})
                self.edge(path, "has_channel", part, part)
                target = channel["target"]
                if "node" not in target or target.get("path") not in (
                    "translation",
                    "rotation",
                    "scale",
                    "weights",
                ):
                    self.reader.report.issue(
                        "unsupported", part + "/target", "Unresolved animation target"
                    )
                    continue
                self.edge(
                    part,
                    "animates",
                    f"/nodes/{target['node']}",
                    part + "/target/node",
                    property=target["path"],
                )

    def build(self):
        for group, kind in KINDS.items():
            for i, item in enumerate(self.doc[group]):
                self.add(f"/{group}/{i}", kind, item)
        self.nodes()
        self.resources()
        self.animations()
        default = (
            self.components[f"/scenes/{self.doc['scene']}"]["id"]
            if "scene" in self.doc
            else None
        )
        self.reader.tick()
        return dict(
            sha256=self.digest,
            default_scene=default,
            components=list(self.components.values()),
            links=self.links,
        )


def build_graph(reader):
    reader.location = "content"
    digest = hashlib.sha256()
    remaining = reader.stream.seek(0, 2)
    reader.stream.seek(0)
    if remaining > min(256 << 20, reader.limits.file_bytes):
        raise Budget("File size limit")
    while remaining:
        block = reader.read(min(remaining, 1 << 20))
        digest.update(block)
        remaining -= len(block)
    return Graph(reader, digest.hexdigest()).build()
