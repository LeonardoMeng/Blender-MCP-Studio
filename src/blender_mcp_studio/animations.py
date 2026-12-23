"""Read version-local GLB animation evidence without resampling or playback."""

from collections import defaultdict
import math

from .geometry import Unavailable, rows
from .glb_reader import Budget, Invalid, require

# Integer rotation and weight samples are normalized; times and TRS positions are floats.
ENCODINGS = {
    5120: ("b", 127),
    5121: ("B", 255),
    5122: ("h", 32767),
    5123: ("H", 65535),
    5126: ("f", 1),
}
SHAPES = {
    "translation": ("VEC3", 3),
    "scale": ("VEC3", 3),
    "rotation": ("VEC4", 4),
    "weights": ("SCALAR", 1),
}


def samples(reader, a, shape, width, packed=False):
    require(a["type"] == shape, "Incorrect animation accessor shape")
    typ = a["componentType"]
    require(
        typ == 5126 or (packed and typ in ENCODINGS and a.get("normalized")),
        "Incorrect animation component encoding",
    )
    fmt, divisor = ENCODINGS[typ]
    for i, row in enumerate(rows(reader, a, fmt * width)):
        if i % 1024 == 0:
            reader.tick()
        require(all(map(math.isfinite, row)), f"Non-finite animation sample {i}")
        if divisor != 1:
            yield [max(-1.0, v / divisor) for v in row]
        else:
            yield list(row)


class Animations:
    def __init__(self, reader, graph):
        self.reader = reader
        self.doc = reader.doc
        self.ids = {c["locator"]: c["id"] for c in graph["components"]}
        self.remaining = reader.limits.animation_values
        self.owners = defaultdict(list)
        for i, skin in enumerate(self.doc["skins"]):
            for slot, node in enumerate(skin["joints"]):
                self.owners[node].append(dict(skin=self.ids[f"/skins/{i}"], slot=slot))

    def reserve(self, n):
        self.remaining -= n
        if self.remaining < 0:
            raise Budget("Animation report budget exceeded")
        self.reader.tick()

    def target(self, channel, entry):
        target = channel["target"]
        path = target.get("path")
        if "node" not in target or not isinstance(path, str) or path not in SHAPES:
            raise Unavailable("unsupported", "Unsupported animation target")
        index = target["node"]
        node = self.doc["nodes"][index]
        owners = self.owners[index]
        self.reserve(1 + len(owners))
        entry.update(
            node=self.ids[f"/nodes/{index}"],
            node_index=index,
            property=path,
            joint_slots=owners,
        )
        if path != "weights":
            require("matrix" not in node, "TRS target has an explicit matrix")
            return 1
        require("mesh" in node, "Weights target has no mesh")
        mesh = node["mesh"]
        primitives = self.doc["meshes"][mesh]["primitives"]
        require(
            primitives and primitives[0].get("targets"),
            "Weights target has no morph slots",
        )
        count = len(primitives[0]["targets"])
        self.reserve(count)
        entry.update(
            mesh=self.ids[f"/meshes/{mesh}"],
            morph_targets=[
                self.ids[f"/meshes/{mesh}/primitives/0/targets/{k}"]
                for k in range(count)
            ],
        )
        return count

    def curve(self, sampler, entry, slots):
        interpolation = sampler.get("interpolation", "LINEAR")
        require(
            interpolation in ("STEP", "LINEAR", "CUBICSPLINE"), "Unknown interpolation"
        )
        cubic = interpolation == "CUBICSPLINE"
        source = self.doc["accessors"][sampler["input"]]
        output = self.doc["accessors"][sampler["output"]]
        n = source["count"]
        require(not cubic or n >= 2, "Cubic spline needs at least two keys")
        path = entry["property"]
        shape, width = SHAPES[path]
        require(
            output["count"] == n * slots * (3 if cubic else 1),
            "Animation input/output counts disagree",
        )
        self.reserve(2 * n + output["count"] * width)
        times = []
        for (t,) in samples(self.reader, source, "SCALAR", 1):
            require(
                t >= 0 and (not times or t > times[-1]),
                "Expected strictly increasing non-negative times",
            )
            times.append(t)
        entry.update(
            interpolation=interpolation,
            keyframes=n,
            times=times,
            intervals=[b - a for a, b in zip(times, times[1:])],
            start=times[0],
            end=times[-1],
            duration=times[-1] - times[0],
        )
        stream = samples(
            self.reader, output, shape, width, path in ("rotation", "weights")
        )

        def group():
            if path == "weights":
                return [next(stream)[0] for _ in range(slots)]
            return next(stream)

        # Four rounded components can shift quaternion length by one quantization step.
        rotation_tolerance = 1e-4
        if path == "rotation" and output["componentType"] in (5120, 5121, 5122, 5123):
            rotation_tolerance += 1 / ENCODINGS[output["componentType"]][1]
        values = []
        incoming = []
        outgoing = []
        for i in range(n):
            if cubic:
                incoming.append(group())
            value = group()
            if path == "rotation":
                require(
                    abs(math.hypot(*value) - 1) <= rotation_tolerance,
                    f"Non-unit rotation at key {i}",
                )
            values.append(value)
            if cubic:
                outgoing.append(group())
        entry["values"] = values
        if cubic:
            entry.update(in_tangents=incoming, out_tangents=outgoing)

    def clip(self, i, animation):
        path = f"/animations/{i}"
        self.reader.location = path
        self.reader.tick()
        channels = []
        seen = set()
        nodes = set()
        joints = set()
        for j, channel in enumerate(animation["channels"]):
            loc = f"{path}/channels/{j}"
            self.reader.location = loc
            sampler = animation["samplers"][channel["sampler"]]
            entry = dict(
                id=self.ids[loc],
                locator=loc,
                sampler=channel["sampler"],
                input=sampler["input"],
                output=sampler["output"],
            )
            channels.append(entry)
            try:
                slots = self.target(channel, entry)
                key = (entry["node_index"], entry["property"])
                require(key not in seen, "Duplicate target node and property")
                seen.add(key)
                nodes.add(entry["node"])
                if entry["joint_slots"]:
                    joints.add(entry["node"])
                self.curve(sampler, entry, slots)
                entry["status"] = "measured"
            except (Invalid, Unavailable) as exc:
                status = exc.status if isinstance(exc, Unavailable) else "invalid"
                entry.update(status=status, reason=str(exc))
                self.reader.report.issue(status, loc, str(exc))
        if not channels:
            self.reader.report.issue("invalid", path, "Empty animation")
        complete = bool(channels) and all(c["status"] == "measured" for c in channels)
        start = min(c["start"] for c in channels) if complete else None
        end = max(c["end"] for c in channels) if complete else None
        return dict(
            id=self.ids[path],
            locator=path,
            name=animation.get("name"),
            status="measured" if complete else "incomplete",
            start=start,
            end=end,
            duration=end - start if complete else None,
            keyframes=sum(c["keyframes"] for c in channels) if complete else None,
            target_nodes=sorted(nodes),
            target_joints=sorted(joints),
            channels=channels,
        )


def measure_animations(reader, graph):
    analysis = Animations(reader, graph)
    clips = [analysis.clip(i, a) for i, a in enumerate(reader.doc["animations"])]
    reader.tick()
    return dict(time_unit="s", translation_unit="m", rotation_order="xyzw", clips=clips)
