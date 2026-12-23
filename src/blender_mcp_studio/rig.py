"""Source-local skin and morph evidence. Never infer anatomy from labels."""

from collections import defaultdict
from itertools import islice
import math
import re

from .geometry import Bounds, Unavailable, positions, rows, merge
from .glb_reader import Budget, Invalid, require
from .scene_graph import vector

EPS = 1e-6
SUM_TOLERANCE = 1e-4


def weight_stream(reader, a, joints):
    typ = a["componentType"]
    require(a["type"] == "VEC4", "Influences must be VEC4")
    if joints:
        require(
            typ in (5121, 5123) and not a.get("normalized"), "Invalid JOINTS encoding"
        )
    else:
        require(
            typ == 5126 or (typ in (5121, 5123) and a.get("normalized")),
            "Invalid WEIGHTS encoding",
        )
    layout = {5121: "4B", 5123: "4H", 5126: "4f"}[typ]
    values = rows(reader, a, layout)
    if joints or typ == 5126:
        return values
    maximum = 255 if typ == 5121 else 65535
    return (tuple(v / maximum for v in row) for row in values)


def influence_sets(reader, p):
    attrs = p["attributes"]
    groups = {}
    for key, index in attrs.items():
        if key.startswith(("JOINTS_", "WEIGHTS_")):
            match = re.fullmatch(r"(JOINTS|WEIGHTS)_(0|[1-9][0-9]{0,5})", key)
            require(match, "Malformed influence semantic")
            groups.setdefault(int(match[2]), {})[match[1]] = index
    if not groups:
        raise Unavailable("unknown", "Missing skin influences")
    if len(groups) > 8:
        raise Unavailable("unsupported", "More than eight influence sets")
    require(sorted(groups) == list(range(len(groups))), "Non-contiguous influence sets")
    streams = []
    for i in range(len(groups)):
        pair = groups[i]
        require(len(pair) == 2, "Unpaired JOINTS and WEIGHTS")
        for key in ("JOINTS", "WEIGHTS"):
            accessor = reader.doc["accessors"][pair[key]]
            if "KHR_draco_mesh_compression" in p.get("extensions", {}) and (
                "KHR_draco_mesh_compression" in reader.required
                or "bufferView" not in accessor
            ):
                raise Unavailable("unsupported", "Draco influences unavailable")
            streams.append(weight_stream(reader, accessor, key == "JOINTS"))
    return streams


class Rig:
    def __init__(self, reader, graph):
        self.r = reader
        self.d = reader.doc
        self.components = {c["locator"]: c for c in graph["components"]}
        self.parents = {
            child: i
            for i, n in enumerate(self.d["nodes"])
            for child in n.get("children", [])
        }
        self.work = reader.limits.rig_work
        self.items = reader.limits.rig_items
        self.owners = defaultdict(list)
        self.users = defaultdict(list)
        self.channels = defaultdict(list)
        for i, node in enumerate(self.d["nodes"]):
            if "mesh" in node:
                self.users[node["mesh"]].append(i)
        for i, animation in enumerate(self.d["animations"]):
            for j, channel in enumerate(animation["channels"]):
                target = channel["target"]
                if target.get("path") == "weights" and "node" in target:
                    self.channels[target["node"]].append(
                        self.id(f"/animations/{i}/channels/{j}")
                    )

    def id(self, path):
        return self.components[path]["id"]

    def reserve(self, items=0, work=0):
        self.r.tick()
        self.items -= items
        self.work -= work
        if self.items < 0 or self.work < 0:
            raise Budget("Rig measurement budget exceeded")

    def section(self, path, fn, *args):
        self.r.location = path
        self.reserve(1)
        try:
            return dict(status="measured", **fn(*args))
        except (Unavailable, Invalid) as exc:
            status = exc.status if isinstance(exc, Unavailable) else "invalid"
            self.r.report.issue(status, path, str(exc))
            return dict(status=status, reason=str(exc))

    def matrices(self, skin):
        if "inverseBindMatrices" not in skin:
            return dict(source="implicit_identity", values=None)
        index = skin["inverseBindMatrices"]
        a = self.d["accessors"][index]
        n = len(skin["joints"])
        require(
            a["type"] == "MAT4" and a["componentType"] == 5126 and a["count"] >= n,
            "Invalid inverse bind accessor",
        )
        self.reserve(n, n)
        values = []
        for j, m in enumerate(islice(rows(self.r, a, "16f"), n)):
            if j % 1024 == 0:
                self.r.tick()
            require(
                all(map(math.isfinite, m)) and m[3::4] == (0, 0, 0, 1),
                "Invalid inverse bind matrix",
            )
            values.append(m)
        return dict(source=f"/accessors/{index}", values=values)

    def skeleton(self, i, skin):
        order = skin["joints"]
        self.reserve(len(order))
        members = set(order)
        require(order and len(members) == len(order), "Empty or repeated joint list")
        parents = {}
        children = defaultdict(list)
        distance = {}
        for joint in order:
            node = joint
            ancestor = self.parents.get(node)
            length = 0.0
            while ancestor is not None:
                self.reserve(work=1)
                tip = self.components[f"/nodes/{node}"]["world_matrix"][12:15]
                base = self.components[f"/nodes/{ancestor}"]["world_matrix"][12:15]
                length += math.dist(tip, base)
                if ancestor in members:
                    break
                node, ancestor = ancestor, self.parents.get(ancestor)
            # Distances to non-joint ancestors above a root do not belong to the chain.
            parents[joint] = ancestor
            children[ancestor].append(joint)
            distance[joint] = length if ancestor is not None else 0.0
        roots = children[None]
        if "skeleton" in skin:
            for root in roots:
                parent = root
                while parent is not None and parent != skin["skeleton"]:
                    self.reserve(work=1)
                    parent = self.parents.get(parent)
                require(
                    parent is not None, "Skeleton is not an ancestor of every joint"
                )
        pending = [(root, 0, 0.0) for root in roots]
        info = {}
        while pending:
            node, depth, length = pending.pop()
            require(math.isfinite(length), "Non-finite chain length")
            info[node] = dict(depth=depth, chain_length_m=length)
            pending.extend(
                (child, depth + 1, length + distance[child]) for child in children[node]
            )
        joints = []
        for slot, node in enumerate(order):
            component = self.components[f"/nodes/{node}"]
            joints.append(
                dict(
                    slot=slot,
                    node=node,
                    id=component["id"],
                    parent_joint=parents[node],
                    children=children[node],
                    local_matrix=component["local_matrix"],
                    world_matrix=component["world_matrix"],
                    **info[node],
                )
            )
            self.owners[node].append(self.id(f"/skins/{i}"))
        return dict(
            skeleton=skin.get("skeleton"),
            roots=roots,
            joints=joints,
            branches=[n for n in order if len(children[n]) > 1],
            tips=[n for n in order if not children[n]],
            inverse_bind=self.section(
                f"/skins/{i}/inverseBindMatrices", self.matrices, skin
            ),
        )

    def influences(self, p, skin):
        streams = influence_sets(self.r, p)
        count = self.d["accessors"][next(iter(p["attributes"].values()))]["count"]
        order = skin["joints"]
        self.reserve(count + len(order), count * len(streams) // 2)
        coverage = [0] * len(order)
        influence_counts = []
        zero = []
        abnormal = []
        minimum = math.inf
        maximum = total = 0.0
        samples = 0
        for v, values in enumerate(zip(*streams, strict=True)):
            if v % 512 == 0:
                self.r.tick()
            active = set()
            weight_sum = 0.0
            for indices, weights in zip(values[::2], values[1::2]):
                for slot, w in zip(indices, weights):
                    require(
                        slot < len(order),
                        f"Joint index {slot} out of range at vertex {v}",
                    )
                    require(
                        math.isfinite(w) and 0 <= w <= 1,
                        f"Invalid weight at vertex {v}",
                    )
                    weight_sum += w
                    if w > 0:
                        active.add(slot)
                        minimum = min(minimum, w)
                        maximum = max(maximum, w)
                        total += w
                        samples += 1
            influence_counts.append(len(active))
            for slot in active:
                coverage[slot] += 1
            if not active:
                zero.append(v)
            if abs(weight_sum - 1) > SUM_TOLERANCE:
                abnormal.append(dict(vertex=v, sum=weight_sum))
        if abnormal:
            self.r.report.issue(
                "invalid",
                self.r.location,
                f"{len(abnormal)} vertices have non-unit weight sums",
            )
        return dict(
            sets=len(streams) // 2,
            accessors=[
                dict(
                    joints=p["attributes"][f"JOINTS_{i}"],
                    weights=p["attributes"][f"WEIGHTS_{i}"],
                )
                for i in range(len(streams) // 2)
            ],
            vertex_influences=influence_counts,
            joint_coverage=coverage,
            zero_vertices=zero,
            non_unit=abnormal,
            positive_weights=(
                dict(min=minimum, max=maximum, mean=total / samples, count=samples)
                if samples
                else None
            ),
        )

    def displacement(self, p, target):
        attrs = p["attributes"]
        if "POSITION" not in attrs:
            raise Unavailable("unknown", "Missing base POSITION")
        base = self.d["accessors"][attrs["POSITION"]]
        n = base["count"]
        require(target, "Empty morph target")
        for index in target.values():
            require(
                self.d["accessors"][index]["count"] == n,
                "Morph count differs from vertex count",
            )
        if "POSITION" not in target:
            return dict(
                position="absent",
                affected=0,
                max_displacement_m=0.0,
                affected_bounds=None,
            )
        delta = self.d["accessors"][target["POSITION"]]
        self.reserve(work=n)
        box = Bounds()
        peak = 0.0
        affected = 0
        if "KHR_draco_mesh_compression" in p.get("extensions", {}) and (
            "KHR_draco_mesh_compression" in self.r.required or "bufferView" not in base
        ):
            raise Unavailable("unsupported", "Draco base positions unavailable")
        for v, (origin, offset) in enumerate(
            zip(positions(self.r, base), positions(self.r, delta), strict=True)
        ):
            if v % 1024 == 0:
                self.r.tick()
            require(all(map(math.isfinite, origin + offset)), "Non-finite morph data")
            length = math.hypot(*offset)
            peak = max(peak, length)
            if length > EPS:
                affected += 1
                box.include(origin)
        return dict(
            position=f"/accessors/{target['POSITION']}",
            affected=affected,
            max_displacement_m=peak,
            affected_bounds=box.result() if affected else None,
        )

    def morphs(self, i, mesh, count):
        path = f"/meshes/{i}"
        names = mesh.get("extras")
        names = names.get("targetNames") if isinstance(names, dict) else None
        if (
            not isinstance(names, list)
            or len(names) != count
            or not all(isinstance(name, str) for name in names)
        ):
            names = [None] * count
        defaults = vector(mesh.get("weights", [0.0] * count), count)
        instances = []
        for node in self.users[i]:
            self.reserve(count)
            instance = self.d["nodes"][node]
            override = (
                vector(instance["weights"], count) if "weights" in instance else None
            )
            instances.append(
                dict(
                    node=self.id(f"/nodes/{node}"),
                    override=override,
                    effective=defaults if override is None else override,
                    channels=self.channels[node],
                )
            )
        targets = []
        for k in range(count):
            parts = []
            for j, p in enumerate(mesh["primitives"]):
                loc = f"{path}/primitives/{j}/targets/{k}"
                parts.append(
                    dict(
                        locator=loc,
                        **self.section(loc, self.displacement, p, p["targets"][k]),
                    )
                )
            targets.append(
                dict(
                    slot=k,
                    id=self.id(f"{path}/primitives/0/targets/{k}"),
                    name=names[k],
                    affected_bounds=(
                        merge(a["affected_bounds"] for a in parts if a.get("affected"))
                        if all("affected" in a for a in parts)
                        else None
                    ),
                    parts=parts,
                    affected=(
                        sum(a["affected"] for a in parts)
                        if all("affected" in a for a in parts)
                        else None
                    ),
                    max_displacement_m=(
                        max(a["max_displacement_m"] for a in parts)
                        if all("max_displacement_m" in a for a in parts)
                        else None
                    ),
                )
            )
        return dict(
            defaults=defaults,
            explicit_defaults="weights" in mesh,
            instances=instances,
            targets=targets,
        )

    def run(self):
        skins = []
        for i, skin in enumerate(self.d["skins"]):
            path = f"/skins/{i}"
            skins.append(
                dict(id=self.id(path), **self.section(path, self.skeleton, i, skin))
            )
        bindings = []
        for i, node in enumerate(self.d["nodes"]):
            if "skin" not in node:
                continue
            path = f"/nodes/{i}"
            index = node["skin"]
            if "mesh" not in node or skins[index]["status"] != "measured":
                self.r.report.issue(
                    "invalid", path, "Skin requires a mesh and valid joint list"
                )
                continue
            mesh = f"/meshes/{node['mesh']}"
            parts = []
            for j, p in enumerate(self.d["meshes"][node["mesh"]]["primitives"]):
                loc = f"{mesh}/primitives/{j}"
                parts.append(
                    dict(
                        id=self.id(loc),
                        **self.section(loc, self.influences, p, self.d["skins"][index]),
                    )
                )
            bindings.append(
                dict(
                    node=self.id(path),
                    skin=skins[index]["id"],
                    mesh=self.id(mesh),
                    parts=parts,
                )
            )
        morphs = []
        for i, mesh in enumerate(self.d["meshes"]):
            count = (
                len(mesh["primitives"][0].get("targets", []))
                if mesh["primitives"]
                else 0
            )
            if not count:
                if "weights" in mesh or any(
                    "weights" in self.d["nodes"][n] or self.channels.get(n)
                    for n in self.users[i]
                ):
                    self.r.report.issue(
                        "invalid", f"/meshes/{i}", "Morph weights without targets"
                    )
            if count:
                path = f"/meshes/{i}"
                morphs.append(
                    dict(
                        mesh=self.id(path),
                        **self.section(path, self.morphs, i, mesh, count),
                    )
                )
        self.r.tick()
        return dict(
            skins=skins,
            bindings=bindings,
            morphs=morphs,
            shared_joints=[
                dict(node=node, id=self.id(f"/nodes/{node}"), skins=owners)
                for node, owners in self.owners.items()
                if len(owners) > 1
            ],
            displacement_threshold_m=EPS,
            weight_sum_tolerance=SUM_TOLERANCE,
        )


def measure_rig(reader, graph):
    return Rig(reader, graph).run()
