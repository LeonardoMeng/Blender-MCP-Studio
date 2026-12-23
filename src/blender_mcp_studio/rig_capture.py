"""Cross-check Blender rig evidence against the captured scene, without bpy."""

import math


def require(ok):
    if not ok:
        raise ValueError("Inconsistent rig evidence")


def number(v):
    return type(v) in (float, int) and math.isfinite(v)


def validate(data):
    try:
        rig = data["rig"]
        nodes = data["graph"]["nodes"]
        links = {
            (e["source"], e["relation"], e["target"]) for e in data["graph"]["edges"]
        }
        objects = {dst for src, rel, dst in links if rel == "reachable"}
        arms = rig["armatures"]
        bones = rig["bones"]
        require(
            rig["poseVerification"] == "unverified" and rig["matrixSpace"] == "ARMATURE"
        )
        require(
            set(arms)
            == {oid for oid in objects if nodes[oid]["objectType"] == "ARMATURE"}
        )
        for oid, arm in arms.items():
            require(
                (oid, "data", arm["data"]) in links
                and nodes[arm["data"]]["kind"] == "ARMATURE"
            )
        for key, b in bones.items():
            require(b["owner"] in arms and key == b["owner"] + "/" + b["name"])
            require(type(b["deform"]) is bool and type(b["connected"]) is bool)
            require(set(b["collections"]) <= set(arms[b["owner"]]["collections"]))
            if b["parent"] is not None:
                require(bones[b["parent"]]["owner"] == b["owner"])
            for m in [b["rest"]] + ([b["pose"]] if b["pose"] is not None else []):
                require(
                    len(m) == 4
                    and all(len(row) == 4 and all(map(number, row)) for row in m)
                )
        checked = set()
        for key in bones:
            path = set()
            while key is not None and key not in checked:
                require(key not in path)
                path.add(key)
                key = bones[key]["parent"]
            checked.update(path)

        def check_target(t):
            obj = t["object"]
            candidate = (
                obj["id"] + "/" + t["subtarget"] if obj and t["subtarget"] else None
            )
            require(t["bone"] == (candidate if candidate in bones else None))

        parents = {
            e["source"]: e
            for e in data["graph"]["edges"]
            if e["relation"] == "parent" and e["source"] in objects
        }
        require(len(parents) == len(rig["attachments"]))
        for a in rig["attachments"]:
            check_target(a["parent"])
            edge = parents.pop(a["child"])
            require(
                edge["target"] == a["parent"]["object"]["id"]
                and edge["parentType"] == a["type"]
            )
            if a["type"] == "BONE":
                require(edge["bone"] == a["parent"]["subtarget"])
        order = {}
        for c in rig["constraints"]:
            owner = c["owner"]
            require(owner in objects or owner in bones)
            require(c["index"] == order.get(owner, 0))
            order[owner] = c["index"] + 1
            require(number(c["influence"]) and 0 <= c["influence"] <= 1)
            require(type(c["muted"]) is bool and type(c["enabled"]) is bool)
            require(c["ownerSpace"] and c["targetSpace"] and c["type"])
            for t in c["targets"]:
                check_target(t)

        for mesh, g in rig["groups"].items():
            require(mesh in objects and nodes[mesh]["objectType"] == "MESH")
            require(type(g["vertexCount"]) is int and g["vertexCount"] >= 0)
            for values in g["weights"].values():
                last = -1
                for index, weight in values:
                    require(type(index) is int and last < index < g["vertexCount"])
                    require(number(weight) and 0 < weight <= 1)
                    last = index
        users = {}
        seen = set()
        for binding in rig["skins"]:
            mesh = binding["mesh"]
            require(type(binding["index"]) is int and binding["index"] >= 0)
            require(
                all(
                    type(binding[k]) is bool
                    for k in (
                        "viewport",
                        "render",
                        "vertexGroups",
                        "envelopes",
                        "invertMask",
                    )
                )
            )
            slot = (mesh, binding["index"])
            require(slot not in seen)
            seen.add(slot)
            weights = rig["groups"][mesh]["weights"]
            target = binding["armature"]
            owner = target["id"] if target else None
            if owner in objects:
                require(owner in arms and nodes[owner]["name"] == target["name"])
            expected = {}
            if binding["vertexGroups"] and owner in arms:
                for name in weights:
                    key = owner + "/" + name
                    if key in bones and bones[key]["deform"]:
                        expected[name] = key
                        if weights[name]:
                            users.setdefault(key, set()).add(mesh)
            require(binding["mapping"] == expected)
        require({m for m, i in seen} == set(rig["groups"]))
        for driver in rig["drivers"]:
            require(
                driver["verification"] == "unverified"
                and isinstance(driver["path"], str)
            )
            require(driver["owner"]["id"] and driver["type"])
            for variable in driver["variables"]:
                for target in variable["targets"]:
                    require(isinstance(target["path"], str))
        rig["weightedMeshes"] = {key: sorted(value) for key, value in users.items()}
    except (TypeError, KeyError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Malformed rig capture") from exc
