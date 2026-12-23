"""Check stack ownership, shared group references, sockets and cloth evidence."""

import math


def require(condition):
    if not condition:
        raise ValueError("Inconsistent modifier evidence")


def finite(item):
    if isinstance(item, float):
        require(math.isfinite(item))
    elif isinstance(item, (list, dict)):
        for v in item.values() if isinstance(item, dict) else item:
            finite(v)


def check_group(group, uid, groups, links):
    interface = {(p["in_out"], p["identifier"]) for p in group["interface"]}
    require(len(interface) == len(group["interface"]))
    require(all(direction in ("INPUT", "OUTPUT") for direction, key in interface))
    sockets = {}
    for name, node in group["nodes"].items():
        for side in ("inputs", "outputs"):
            ids = {s["identifier"] for s in node[side]}
            require(len(ids) == len(node[side]))
            sockets[name, side] = ids
        if "group" in node:
            require(
                node["group"] in groups and (uid, "node_tree", node["group"]) in links
            )
    for link in group["links"]:
        for key, side in (("source", "outputs"), ("target", "inputs")):
            name, identifier = link[key]
            require(identifier in sockets[name, side])
        require(type(link["muted"]) is bool and type(link["valid"]) is bool)


def check_cloth(data, owner, colliders, children, members):
    pin = data["pin"]
    require(isinstance(pin["name"], str))
    for key in ("index", "positiveVertices"):
        v = pin[key]
        require(v is None or (type(v) is int and v >= 0))
    if pin["index"] is None:
        require(pin["positiveVertices"] is None)
    settings = data["settings"]
    require(settings["quality"] > 0 and settings["mass"] >= 0)
    cache = data["cache"]
    require(cache["frame_start"] <= cache["frame_end"] and cache["frame_step"] > 0)
    for key in ("is_baked", "is_baking", "is_outdated"):
        require(type(cache[key]) is bool)
    candidates = set(data["colliderCandidates"])
    require(owner not in candidates and candidates <= colliders)
    scope = data["collision"]["collection"]
    if scope and scope["id"] not in children:
        # An external collection may not be expanded in the scene graph.
        return
    if scope:
        seen = set()
        pending = [scope["id"]]
        allowed = set()
        while pending:
            current = pending.pop()
            if current not in seen:
                seen.add(current)
                allowed.update(members.get(current, ()))
                pending.extend(children.get(current, ()))
        colliders = colliders & allowed
    require(candidates == colliders - {owner})


def validate(data):
    try:
        graph = data["graph"]
        result = data["modifiers"]
        finite(result)
        stacks = result["stacks"]
        groups = result["groups"]
        links = {(e["source"], e["relation"], e["target"]) for e in graph["edges"]}
        require(set(stacks) == {dst for src, rel, dst in links if rel == "reachable"})
        children = {
            key: set()
            for key, node in graph["nodes"].items()
            if node["kind"] == "COLLECTION"
        }
        members = {}
        for src, rel, dst in links:
            if rel == "child":
                children.setdefault(src, set()).add(dst)
            if rel == "member":
                members.setdefault(src, set()).add(dst)
        colliders = set(result["colliders"])
        require(
            colliders
            == {
                uid
                for uid, stack in stacks.items()
                if any(m["type"] == "COLLISION" for m in stack)
            }
        )
        for uid, group in groups.items():
            require(graph["nodes"][uid]["kind"] == "NODETREE")
            require(graph["nodes"][uid]["name"] == group["name"])
            check_group(group, uid, groups, links)
        proxies = []
        for uid, stack in stacks.items():
            for i, m in enumerate(stack):
                require(m["index"] == i and isinstance(m["parameters"], dict))
                require(type(m["viewport"]) is bool and type(m["render"]) is bool)
                if m["type"] == "CLOTH":
                    check_cloth(m["cloth"], uid, colliders, children, members)
                if m["type"] == "NODES" and m["parameters"]["node_group"] is not None:
                    gid = m["group"]
                    require(
                        m["parameters"]["node_group"]["id"] == gid
                        and (uid, "group", gid) in links
                    )
                    require(
                        set(m["inputs"])
                        == {
                            p["identifier"]
                            for p in groups[gid]["interface"]
                            if p["in_out"] == "INPUT"
                        }
                    )
                    require(
                        all(isinstance(item, dict) for item in m["inputs"].values())
                    )
                if m["type"] in ("SURFACE_DEFORM", "MESH_DEFORM"):
                    ref = m["parameters"][
                        "target" if m["type"] == "SURFACE_DEFORM" else "object"
                    ]
                    if ref and ref["id"] in stacks:
                        require(graph["nodes"][ref["id"]]["name"] == ref["name"])
                    if ref and any(
                        x["type"] == "CLOTH" for x in stacks.get(ref["id"], ())
                    ):
                        require(type(m["bound"]) is bool)
                        proxies.append(
                            dict(owner=uid, index=i, proxy=ref["id"], bound=m["bound"])
                        )
        result["simulationProxies"] = proxies
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise ValueError("Malformed modifier report") from exc
