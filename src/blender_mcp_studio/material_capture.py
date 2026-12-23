"""Cross-check shader references and inspect only individually authorized source files."""

import hashlib
import os
import re
from pathlib import Path
import stat

from .modifier_capture import check_group, finite, require
from .scanner import directory, entry, source, state


def validate(data):
    try:
        graph = data["graph"]
        links = {(e["source"], e["relation"], e["target"]) for e in graph["edges"]}
        slots = {
            (e["source"], e["slot"], e["target"], e["link"])
            for e in graph["edges"]
            if e["relation"] == "material"
        }
        report = data["materials"]
        finite(report)
        require(report["scope"] == "file")
        require(
            set(report["objects"])
            == {dst for src, rel, dst in links if rel == "reachable"}
        )
        mats = report["materials"]
        trees = report["trees"]
        used = set()
        for oid, obj in report["objects"].items():
            for i, slot in enumerate(obj["slots"]):
                require(slot["index"] == i)
                mid = slot["material"]
                if mid is not None:
                    require(mid in mats)
                    slots.remove((oid, i, mid, slot["link"]))
                    used.add(mid)
        require(
            used == set(mats) and not any(src in report["objects"] for src, *_ in slots)
        )
        for mid, m in mats.items():
            require(m["name"] == graph["nodes"][mid]["name"])
            if m["tree"] is not None:
                require(m["tree"] == mid)
                outputs = [
                    n
                    for n, v in trees[mid]["nodes"].items()
                    if v["bl_idname"] == "ShaderNodeOutputMaterial"
                ]
                require(set(m["outputs"]) == set(outputs))
        ids = set()
        images = set()
        for r in report["resources"]:
            require(isinstance(r["raw"], str) and "\x00" not in r["raw"])
            require(type(r["packed"]) is bool and type(r["pattern"]) is bool)
            require(r["id"] not in ids)
            ids.add(r["id"])
            if r["kind"] == "image":
                images.add(r["id"])
            r.update(
                status="unchecked",
                authorization="unchecked",
                sha256=None,
                basis="original project" if not r["library"] else "owning library",
                pathType=path_type(r["raw"]),
            )
            if r["packed"]:
                require(
                    r["packedSha256"] is None
                    or re.fullmatch("[0-9a-f]{64}", r["packedSha256"])
                )
                r.update(status="packed", basis="embedded", sha256=r["packedSha256"])
        for uid, tree in trees.items():
            require(uid in mats or graph["nodes"][uid]["kind"] == "NODETREE")
            check_group(tree, uid, trees, links)
            for node in tree["nodes"].values():
                if node.get("image"):
                    image = node["image"]["id"]
                    require(image in images and (uid, "image", image) in links)
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise ValueError("Malformed material report") from exc


def path_type(raw):
    if not raw:
        return "none"
    if raw.startswith("//"):
        return "relative"
    return "absolute" if os.path.isabs(raw) else "unknown"


def inspect_files(report, project, permit, checkpoint):
    """Resolve lexically before authorization. Never use the temporary copy as base."""
    libraries = {r["id"]: r for r in report["resources"] if r["kind"] == "library"}

    def locate(r):
        chain = []
        seen = set()
        while True:
            if r["id"] in seen or r["pattern"] or r["packed"]:
                return None
            seen.add(r["id"])
            if r["pathType"] == "absolute":
                base = Path(r["raw"])
                break
            if r["pathType"] != "relative":
                return None
            chain.append(r["raw"][2:])
            if not r["library"]:
                base = project
                break
            r = libraries.get(r["library"])
            if not r:
                return None
        for tail in reversed(chain):
            if not tail or tail.startswith("/"):
                return None
            base = base.parent / tail
        return Path(os.path.normpath(base))

    checked = []
    for r in report["resources"]:
        checkpoint()
        path = locate(r)
        if path is None or permit is None:
            continue
        if not permit(path):
            r.update(authorization="denied", status="unauthorized")
            continue
        r["authorization"] = "allowed"
        checked.append((r, path))
        digest = hashlib.sha256()
        before = None
        try:
            with directory(path.parent) as (parent, _):
                before = entry(parent, path.name)
                if not stat.S_ISREG(before.st_mode) or before.st_size > 256 << 20:
                    raise OSError("Expected bounded file")
                with source(parent, path.name, before) as stream:
                    while True:
                        checkpoint()
                        if not permit(path):
                            raise PermissionError("Grant revoked")
                        chunk = stream.read(1 << 20)
                        if not chunk:
                            break
                        if stream.tell() > before.st_size:
                            raise OSError("Growing resource")
                        digest.update(chunk)
                if state(entry(parent, path.name)) != state(before):
                    raise OSError("Replaced resource")
            status = "available"
        except FileNotFoundError:
            status = "missing" if before is None else "read_error"
        except OSError:
            status = "read_error"
        r.update(
            status=status, sha256=digest.hexdigest() if status == "available" else None
        )
    for r, path in checked:
        if not permit(path):
            r.update(authorization="denied", status="unauthorized", sha256=None)
    checkpoint()
