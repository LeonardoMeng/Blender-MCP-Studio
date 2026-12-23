"""Internal capture contract. No Blender runtime dependency."""

from datetime import datetime, timezone
import uuid


def summary(path, target, scene, **fields):
    if target is not None and (not isinstance(target, str) or not target.strip()):
        raise ValueError("Expected a non-empty scene name")
    if target is not None and scene != target:
        raise ValueError("Requested scene unavailable or unverifiable")
    return dict(
        snapshotId=uuid.uuid4().hex,
        capturedAt=datetime.now(timezone.utc).isoformat(),
        path=path,
        level="summary",
        requestedScene=target,
        scene=scene,
        coverage="partial",
        **fields,
    )


def capabilities(
    available,
    structure=False,
    geometry=False,
    rig=False,
    modifiers=False,
    materials=False,
    animation=False,
):
    return dict(
        summary=available,
        structure=structure,
        geometry=geometry,
        rig=rig,
        modifiers=modifiers,
        materials=materials,
        animation=animation,
        detailed=False,
    )
