"""Validate a single bounded scene graph before returning it to a caller."""


def validate(graph, scene, count):
    try:
        nodes = graph["nodes"]
        sid = graph["sceneId"]
        layers = set(graph["layers"])
        if (
            not layers
            or nodes[sid]["kind"] != "SCENE"
            or nodes[sid]["name"] != scene
            or any(nodes[l]["kind"] != "VIEW_LAYER" for l in layers)
            or any(
                not isinstance(n["name"], str) or not isinstance(n["kind"], str)
                for n in nodes.values()
            )
        ):
            raise ValueError("Invalid scene scope")
        if len(layers) != len(graph["layers"]):
            raise ValueError("Duplicate layer")
        children = {}
        members = {}
        reachable = set()
        visibility = set()
        links = set()
        for edge in graph["edges"]:
            src, rel, dst = edge["source"], edge["relation"], edge["target"]
            if src not in nodes or dst not in nodes:
                raise ValueError("Dangling reference")
            links.add((src, rel, dst))
            if rel in ("child", "member"):
                expected = "OBJECT" if rel == "member" else "COLLECTION"
                if nodes[src]["kind"] != "COLLECTION" or nodes[dst]["kind"] != expected:
                    raise ValueError("Invalid collection reference")
                group = members if rel == "member" else children
                group.setdefault(src, set()).add(dst)
            if rel == "reachable":
                if src != sid or nodes[dst]["kind"] != "OBJECT" or dst in reachable:
                    raise ValueError("Invalid occurrence")
                reachable.add(dst)
            if rel == "visibility":
                if (src, dst) in visibility or type(edge["inLayer"]) is not bool:
                    raise ValueError("Invalid visibility")
                for field in ("visible", "hidden"):
                    expected = bool if edge["inLayer"] else type(None)
                    if type(edge[field]) is not expected:
                        raise ValueError("Unknown visibility")
                visibility.add((src, dst))
        if (
            len(reachable) != count
            or len(visibility) != len(layers) * count
            or any(l not in layers or obj not in reachable for l, obj in visibility)
        ):
            raise ValueError("Incomplete layer coverage")
        roots = set()
        occurrences = set()
        scene_members = set()
        expected_paths = len(layers)
        for row in graph["paths"]:
            layer, path = row["layer"], row["path"]
            if (
                layer not in layers
                or not path
                or (sid, "root", path[0]) not in links
                or any((a, "child", b) not in links for a, b in zip(path, path[1:]))
                or any(
                    type(row[k]) is not bool for k in ("excluded", "exclude", "hidden")
                )
            ):
                raise ValueError("Invalid layer path")
            key = (layer, tuple(path))
            if key in occurrences or len(path) != len(set(path)):
                raise ValueError("Duplicate or cyclic path")
            occurrences.add(key)
            scene_members.update(members.get(path[-1], ()))
            expected_paths += len(children.get(path[-1], ()))
            if len(path) == 1:
                roots.add(layer)
        if (
            roots != layers
            or expected_paths != len(occurrences)
            or scene_members != reachable
            or any((sid, "layer", l) not in links for l in layers)
            or any((l, p[:-1]) not in occurrences for l, p in occurrences if len(p) > 1)
        ):
            raise ValueError("Incomplete layer paths")
    except (TypeError, KeyError, AttributeError, IndexError) as exc:
        raise ValueError("Malformed scene graph") from exc
    return graph
