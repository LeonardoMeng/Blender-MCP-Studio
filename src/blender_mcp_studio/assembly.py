"""Source-scoped assembly candidates. Never edits a scene or infers permissions."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from . import archive, semantics, snapshots

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class Definition(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", strict=True, allow_inf_nan=False
    )


class Component(Definition):
    source: Literal["glb", "scene"]
    observation: Text
    subject: Text
    version: Text | None = None
    sha256: Text | None = None
    name: str | None = None
    roles: tuple[Text, ...] = ()
    parent: Text | None = None
    bone: Text | None = None
    bindings: tuple[Text, ...] = ()
    vocabulary: tuple[tuple[Text, Text], ...] = ()
    local: tuple[float, ...] | None = Field(default=None, min_length=16, max_length=16)
    rule: Text | None = None


def component(db, subject, *, run=None, snapshot=None, version=None, taxonomy=None):
    """Project one E.2 observation. Keep source identities, not display-name joins."""
    result = semantics.infer(
        db, subject, run=run, snapshot=snapshot, version=version, taxonomy=taxonomy
    )
    scope = result["scope"]
    item = (
        archive.report(db, run) if run is not None else snapshots.report(db, snapshot)
    )

    def values(key):
        for path in result["evidence"].get(key, ()):
            value = item
            for field in path:
                value = value[field]
            yield value

    roles = {c["value"] for c in result["candidates"] if c["predicate"] == "term"}
    parent = next(values("parent"), {})
    bone = parent.get("bone") if parent.get("parentType") == "BONE" else None
    bindings = set()
    if run is not None:
        graph = item["report"]["facts"]["graph"]
        node = next(n for n in graph["components"] if n["id"] == subject)
        local = node.get("local_matrix")
        owner = parent.get("source")
        bindings.update(s["target"] for s in values("skin"))
    else:
        node = item["report"]["graph"]["nodes"][subject]
        # Use the same column-major layout as GLB.
        local = (
            [v for column in zip(*node["localMatrix"]) for v in column]
            if "localMatrix" in node
            else None
        )
        owner = parent.get("target")
        bindings.update(s["armature"]["id"] for s in values("skin") if s["armature"])
    if bone or "mount" in result["evidence"]:
        roles.add("studio:attachment")
    if bindings:
        roles.add("skinned")
    return Component(
        source=scope["kind"],
        observation=scope["id"],
        subject=subject,
        version=version,
        sha256=scope["sha256"],
        name=node.get("name"),
        roles=tuple(sorted(roles)),
        parent=owner,
        bone=bone,
        local=tuple(local) if local is not None else None,
        bindings=tuple(sorted(bindings)),
        vocabulary=tuple(sorted(result["vocabulary"].items())),
        rule=result["rules"],
    )


class Part(Definition):
    id: Text
    component: Component
    role: Text | None = None
    requires: tuple[Text, ...] = ()


class Slot(Definition):
    id: Text
    options: tuple[Text, ...]
    default: Text | None = None
    parent: Text | None = None
    mount: Text | None = None
    required: bool = False


class Preset(Definition):
    version: Text
    root: Component
    reference: Text
    form: Literal["integrated", "preworn", "separate", "mixed", "unknown"] = "unknown"
    wear: Literal["worn", "unworn", "unknown"] = "unknown"
    complete: bool | None = None
    parts: tuple[Part, ...] = ()
    slots: tuple[Slot, ...] = ()
    exclusions: tuple[tuple[Text, ...], ...] = ()

    @model_validator(mode="after")
    def validate_graph(self):
        parts = {p.id: p for p in self.parts}
        if len(parts) != len(self.parts) or len({s.id for s in self.slots}) != len(
            self.slots
        ):
            raise ValueError("Duplicate instance or slot ID")
        assigned = set()
        edges = {key: list(p.requires) for key, p in parts.items()}
        for slot in self.slots:
            if not slot.options or (
                slot.default is not None and slot.default not in slot.options
            ):
                raise ValueError(f"Invalid options/default: {slot.id}")
            for key in slot.options:
                if key not in parts or key in assigned:
                    raise ValueError(f"Unknown or repeated option {key} at {slot.id}")
                assigned.add(key)
                if slot.parent is not None:
                    edges[key].append(slot.parent)
        if assigned != set(parts):
            raise ValueError("Every part must belong to exactly one slot")
        for group in self.exclusions:
            if (
                len(set(group)) != len(group)
                or len(group) < 2
                or not set(group) <= assigned
            ):
                raise ValueError("Invalid exclusion group")
        _acyclic(edges)
        return self


def _acyclic(edges):
    """Iterative traversal also checks inactive variants and dependency cycles."""
    done = set()
    for start in edges:
        if start in done:
            continue
        stack = [(start, iter(edges[start]))]
        path = {start}
        while stack:
            key, children = stack[-1]
            child = next(children, None)
            if child is None:
                done.add(key)
                stack.pop()
                path.remove(key)
            elif child not in edges or child in path:
                reason = "cycle" if child in path else "unknown dependency"
                raise ValueError(
                    reason + ": " + " -> ".join([k for k, _ in stack] + [child])
                )
            elif child not in done:
                path.add(child)
                stack.append((child, iter(edges[child])))


class Evidence(Definition):
    """An external test record for exactly one preset and selected combination."""

    preset: Preset
    selection: frozenset[Text]
    operation: Literal["replacement", "recolor"]
    reference: Text
    passed: bool


def evaluate(preset: Preset, selection=None, *, evidence=(), requested_slots=()):
    """None selects defaults. An explicit collection describes the entire candidate."""
    by_slot = {s.id: s for s in preset.slots}
    if isinstance(requested_slots, str):
        raise ValueError("Expected a collection of slot IDs")
    requested = set(requested_slots)
    if not requested <= by_slot.keys():
        raise ValueError("Unknown requested slot")
    children = {}
    for slot in preset.slots:
        if slot.default is not None:
            children.setdefault(slot.parent, []).append(slot.default)
    pending = [None]
    defaults = set()
    while pending:
        for key in children.get(pending.pop(), ()):
            defaults.add(key)
            pending.append(key)
    if isinstance(selection, str):
        raise ValueError("Expected a collection of instance IDs")
    chosen = defaults if selection is None else set(selection)
    parts = {p.id: p for p in preset.parts}
    if not chosen <= parts.keys():
        raise ValueError("Unknown instance in selection")
    issues = []
    changes = []
    links = []
    if preset.complete is False:
        issues.append(dict(reason="incomplete_root"))
    for slot in preset.slots:
        active = sorted(chosen.intersection(slot.options))
        if slot.parent is not None and slot.parent not in chosen:
            if active:
                issues.append(
                    dict(reason="missing_parent", slot=slot.id, part=slot.parent)
                )
            continue
        if not active and slot.required:
            issues.append(
                dict(
                    reason="missing_required", slot=slot.id, options=list(slot.options)
                )
            )
        if len(active) > 1:
            issues.append(dict(reason="slot_conflict", slot=slot.id, parts=active))
        for key in active:
            part = parts[key]
            links.append(
                dict(
                    part=key,
                    component=part.component.model_dump(mode="json"),
                    role=part.role,
                    candidates=list(part.component.roles),
                    slot=slot.id,
                    parent=slot.parent,
                    mount=slot.mount,
                )
            )
            for dep in part.requires:
                if dep not in chosen:
                    issues.append(
                        dict(reason="missing_dependency", part=key, dependency=dep)
                    )
            if key != slot.default:
                changes.append(key)
                if slot.default:
                    before = parts[slot.default].component
                    after = part.component
                    if (
                        (before.source, before.observation)
                        == (after.source, after.observation)
                        and before.bindings
                        and after.bindings
                        and before.bindings != after.bindings
                    ):
                        issues.append(
                            dict(reason="binding_mismatch", slot=slot.id, part=key)
                        )
    for group in preset.exclusions:
        conflict = sorted(chosen.intersection(group))
        if len(conflict) > 1:
            issues.append(dict(reason="exclusive", parts=conflict))
    matching = [e for e in evidence if e.preset == preset and e.selection == chosen]

    def verdict(operation):
        checks = {e.passed for e in matching if e.operation == operation}
        if not checks:
            return "unknown"
        if len(checks) > 1:
            return "conflict"
        return "tested" if True in checks else "failed"

    incomplete = any(
        i["reason"].startswith(("missing_", "incomplete_")) for i in issues
    )
    completeness = (
        "incomplete" if incomplete else ("complete" if preset.complete else "unknown")
    )
    if issues and not incomplete:
        completeness = "conflict"
    replacement = verdict("replacement") if changes else "unknown"
    structural_block = bool(issues)
    if changes and structural_block:
        replacement = "blocked"
    elif changes and replacement != "tested":
        issues.append(dict(reason="replacement_" + replacement, parts=changes))
    whole = "candidate" if completeness == "complete" else "unknown"
    if structural_block or replacement == "failed":
        whole = "blocked"
    elif changes and replacement != "tested":
        whole = "review"
    missing = sorted(
        key for key in requested if chosen.isdisjoint(by_slot[key].options)
    )
    return dict(
        version=preset.version,
        root=preset.root.model_dump(mode="json"),
        reference=preset.reference,
        form=preset.form,
        wear=preset.wear,
        selection=sorted(chosen),
        links=links,
        completeness=completeness,
        whole=whole,
        missing_slots=missing,
        recolor=verdict("recolor"),
        replacement=replacement,
        issues=issues,
        evidence=[e.reference for e in matching],
    )
