"""Read-only, source-local semantic candidates. Evidence paths index archived reports."""

from dataclasses import dataclass, asdict

from . import archive, snapshots
from .taxonomy import Taxonomy

RULES = "studio.semantics/1"


@dataclass(frozen=True)
class Note:
    """An external observation scoped to one source and subject, never a verdict."""

    source_kind: str
    source_id: str
    subject: str
    predicate: str
    value: str | int
    reference: str
    method: str


def _names(taxonomy, name):
    if not name:
        return ()
    try:
        return taxonomy.lookup(name)
    except ValueError:
        # Archived names can exceed vocabulary limits.
        return ()


def _glb(item, subject, version, taxonomy):
    if item["status"] != "completed" or item["quality"] != "valid":
        raise ValueError("Expected a completed valid GLB analysis")
    graph = item["report"]["facts"].get("graph")
    if not graph or graph["sha256"] != item["sha256"]:
        raise ValueError("Missing or mismatched GLB graph")
    prefix = ["report", "facts", "graph"]
    nodes = {c["id"]: (i, c) for i, c in enumerate(graph["components"])}
    if subject not in nodes:
        raise ValueError("Unknown GLB component")
    if version is not None and not any(
        b["version_id"] == version for b in item["bindings"]
    ):
        raise ValueError("Version is not bound to this source")
    index, node = nodes[subject]
    scope = dict(
        kind="glb",
        id=item["id"],
        subject=subject,
        version=version,
        locator=node["locator"],
        sha256=item["sha256"],
        method=item["analyzer"],
    )
    paths = {"name": [prefix + ["components", index, "name"]]}
    meshes = {subject} if node["kind"] == "mesh" else set()
    primitives = set()
    parents = set()
    skins = set()
    links = graph["links"]

    def record(key, i):
        paths.setdefault(key, []).append(prefix + ["links", i])

    for i, e in enumerate(links):
        a, b, rel = e["source"], e["target"], e["relation"]
        if a == subject and rel == "uses_mesh":
            meshes.add(b)
            record("mesh", i)
        if a == subject and rel == "bound_to":
            skins.add(b)
            record("skin", i)
        if b == subject and rel == "parent_of":
            parents.add(a)
            record("parent", i)
        if a == subject and rel == "parent_of":
            record("child", i)
        if b == subject and rel == "animates" and e["property"] != "weights":
            record("motion", i)
    for parent in sorted(parents):
        pos, p = nodes[parent]
        if any(t.id == "studio:mount" for t in _names(taxonomy, p["name"])):
            paths.setdefault("mount", []).append(prefix + ["components", pos, "name"])
    for i, e in enumerate(links):
        if e["source"] in meshes and e["relation"] == "has_primitive":
            primitives.add(e["target"])
            record("primitive", i)
        if e["relation"] == "has_joint" and (
            e["source"] in skins or e["target"] in parents or e["target"] == subject
        ):
            record("joint", i)
    for i, e in enumerate(links):
        if e["source"] in primitives and e["relation"] == "uses_material":
            record("material", i)
    return scope, node["name"], paths


def _scene(item, subject, taxonomy):
    report = item["report"]
    graph = report.get("graph")
    if not graph:
        raise ValueError("Snapshot has no structure graph")
    node = graph["nodes"].get(subject)
    if not node or node["kind"] != "OBJECT":
        raise ValueError("Unknown scene object")
    scope = dict(
        kind="scene",
        id=item["id"],
        subject=subject,
        version=None,
        locator=subject,
        sha256=item["source_sha256"],
        method=item["collector"],
    )
    paths = {"name": [["report", "graph", "nodes", subject, "name"]]}
    rig = report.get("rig", {})
    for i, e in enumerate(graph["edges"]):
        rel = e["relation"]
        path = ["report", "graph", "edges", i]
        if e["target"] == subject and rel == "parent":
            paths.setdefault("child", []).append(path)
        if e["source"] != subject:
            continue
        if rel == "parent":
            paths["parent"] = [path]
            owner = e["target"]
            bone = owner + "/" + e["bone"]
            if e["parentType"] == "BONE" and bone in rig.get("bones", {}):
                paths["mount"] = [path, ["report", "rig", "bones", bone]]
            elif any(
                t.id == "studio:mount"
                for t in _names(taxonomy, graph["nodes"][owner]["name"])
            ):
                paths["mount"] = [["report", "graph", "nodes", owner, "name"]]
        if rel == "material":
            paths.setdefault("material", []).append(path)
        if rel == "data" and node["objectType"] == "MESH":
            paths["mesh"] = [path]
    for i, skin in enumerate(rig.get("skins", [])):
        if skin["mesh"] == subject:
            paths.setdefault("skin", []).append(["report", "rig", "skins", i])
    owners = {subject}
    for skin in rig.get("skins", []):
        if skin["mesh"] == subject and skin["armature"]:
            owners.add(skin["armature"]["id"])
    for key, bone in sorted(rig.get("bones", {}).items()):
        if bone["owner"] in owners:
            paths.setdefault("joint", []).append(["report", "rig", "bones", key])
    _collect_motion(report, subject, paths)
    return scope, node["name"], paths


def _collect_motion(report, subject, paths):
    animation = report.get("animation", {})
    binding = animation.get("owners", {}).get(subject, {}).get("active")
    if binding and binding["slotState"] in ("bound", "legacy"):
        action = binding["action"]
        for i, group in enumerate(animation["actions"][action]["channels"]):
            if group["slot"] != binding["slot"]:
                continue
            for j, c in enumerate(group["curves"]):
                if (
                    not c["muted"]
                    and c["path"]
                    in ("location", "rotation_euler", "rotation_quaternion", "scale")
                    and (c["keys"] or c["samples"])
                ):
                    paths.setdefault("motion", []).append(
                        [
                            "report",
                            "animation",
                            "actions",
                            action,
                            "channels",
                            i,
                            "curves",
                            j,
                        ]
                    )
        if "motion" in paths:
            paths["motion"].append(["report", "animation", "owners", subject, "active"])


def _finger_evidence(report, subject, bones):
    """Caller identifies the finger region. Count only mapped positive deform groups."""
    rig = report.get("rig", {})
    if not bones or len(set(bones)) != len(bones):
        raise ValueError("Expected distinct finger bone IDs")
    paths = []
    count = 0
    for key in sorted(bones):
        bone = rig.get("bones", {}).get(key)
        if not bone:
            raise ValueError("Unknown finger bone")
        name = bone["name"]
        skins = [
            i
            for i, s in enumerate(rig["skins"])
            if s["mesh"] == subject
            and s["armature"]
            and s["armature"]["id"] == bone["owner"]
        ]
        if not skins:
            raise ValueError("Bone owner not bound to subject")
        paths.append(["report", "rig", "bones", key])
        paths.extend(["report", "rig", "skins", i] for i in skins)
        weights = rig["groups"][subject]["weights"]
        if name in weights:
            paths.append(["report", "rig", "groups", subject, "weights", name])
        if (
            bone["deform"]
            and weights.get(name)
            and any(rig["skins"][i]["mapping"].get(name) == key for i in skins)
        ):
            count += 1
    return count, paths


def infer(
    db,
    subject,
    *,
    run=None,
    snapshot=None,
    version=None,
    notes=(),
    finger_bones=(),
    taxonomy=None,
):
    """Query one component by source ID. No name joins or automatic cross-version transfer."""
    if (run is None) == (snapshot is None):
        raise ValueError("Select exactly one analysis or snapshot")
    taxonomy = taxonomy or Taxonomy()
    if run is not None:
        if finger_bones:
            raise ValueError("Finger measurement requires a rig snapshot")
        item = archive.report(db, run)
        scope, name, paths = _glb(item, subject, version, taxonomy)
    else:
        if version is not None:
            raise ValueError("Snapshot has its own identity")
        item = snapshots.report(db, snapshot)
        scope, name, paths = _scene(item, subject, taxonomy)
    candidates = []
    external = []

    def emit(predicate, value, origin, confidence, reasons, support, counter=()):
        candidates.append(
            dict(
                predicate=predicate,
                value=value,
                origin=origin,
                confidence=confidence,
                reasons=reasons,
                support=support,
                counter=list(counter),
                review="pending",
                verification="unknown",
                conflict=bool(counter),
            )
        )

    matches = _names(taxonomy, name)
    cues = [k for k in ("mount", "motion") if k in paths]
    for term in matches:
        support = ["name"]
        reasons = ["exact_name_or_alias"]
        equipment = "studio:equipment" in taxonomy.lineage(term.id)
        if equipment and "mesh" in paths and cues:
            support.append("mesh")
            support.extend(cues)
            if "mount" in cues:
                support.append("parent")
                reasons.append("mount_context")
            if "motion" in cues:
                reasons.append("transform_target")
        level = (
            "medium"
            if {"mount", "motion"} <= set(support) and len(matches) == 1
            else "low"
        )
        if len(matches) > 1:
            reasons.append("ambiguous_name")
        if equipment and "mount" not in support:
            reasons.append("no_mount_corroboration")
        if equipment and "motion" not in support:
            reasons.append("no_motion_corroboration")
        reasons.append("no_functional_test")
        emit("term", term.id, "inferred", level, reasons, support)
    notes = tuple(notes)
    if len(notes) > 256 or not all(
        isinstance(n, Note)
        and all(isinstance(v, str) for v in (n.predicate, n.reference, n.method))
        for n in notes
    ):
        raise ValueError("Expected up to 256 source notes")
    notes = sorted(
        notes, key=lambda n: (n.predicate, str(n.value), n.reference, n.method)
    )
    for note in notes:
        if (note.source_kind, note.source_id, note.subject) != (
            scope["kind"],
            scope["id"],
            subject,
        ):
            raise ValueError("Note outside observation scope")
        if not all(
            isinstance(v, str) and v.strip() for v in (note.method, note.reference)
        ):
            raise ValueError("Missing external evidence provenance")
        ref = f"note:{len(external)}"
        external.append(asdict(note))
        if (
            note.predicate == "detachable_part"
            and isinstance(note.value, str)
            and note.value.strip()
        ):
            conflict = (
                "mesh" in paths
                and len(paths.get("primitive", ())) == 1
                and "child" not in paths
            )
            emit(
                note.predicate,
                note.value,
                "declared",
                "unknown",
                (
                    ["single_primitive_no_child", "separation_unverified"]
                    if conflict
                    else ["separation_unverified"]
                ),
                [ref],
                ["primitive", "mesh"] if conflict else [],
            )
        elif (
            note.predicate == "visible_fingers"
            and type(note.value) is int
            and note.value >= 0
        ):
            opposing = [
                f"note:{i}"
                for i, n in enumerate(notes)
                if n.predicate == note.predicate and n.value != note.value
            ]
            emit(
                note.predicate,
                note.value,
                "observed",
                "unknown",
                ["external_observation"]
                + (["inconsistent_observations"] if opposing else []),
                [ref],
                opposing,
            )
        else:
            raise ValueError("Unsupported observation or value")
    if finger_bones:
        count, paths["finger_region"] = _finger_evidence(
            item["report"], subject, finger_bones
        )
        emit(
            "weighted_finger_bones",
            count,
            "measured",
            "unknown",
            ["supplied_region", "positive_deform_weights"],
            ["finger_region"],
        )
    return dict(
        scope=scope,
        rules=RULES,
        vocabulary=dict(taxonomy.versions),
        evidence=paths,
        notes=external,
        candidates=candidates,
        missing=[] if matches else ["no_matching_term"],
    )
