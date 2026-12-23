"""Versioned local Blender observations. Capture and persistence are opt-in."""

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import stat
import time

from . import animation_capture, archive, background, material_capture
from .archive import encode
from .ledger import _stamp, _uid
from .library import transaction
from .scanner import directory, entry, source, state

COLLECTOR = "scene-1"


def history(db):
    return [
        dict(row)
        for row in db.execute(
            """SELECT s.id,s.session,c.upstream,s.route,
        s.captured,s.scene,s.layer,s.frame,s.subframe,s.level,s.coverage,s.save_state,
        s.source_path,s.source_sha256,s.baseline,s.collector,c.blender
        FROM scene_snapshots s JOIN capture_sessions c ON c.id=s.session
        ORDER BY s.captured DESC,s.rowid DESC"""
        )
    ]


def report(db, snapshot):
    row = db.execute("SELECT * FROM scene_snapshots WHERE id=?", (snapshot,)).fetchone()
    if not row:
        raise ValueError("Unknown scene snapshot")
    result = dict(row)
    for field in ("report", "settings"):
        result[field] = json.loads(result[field])
    result["dependencies"] = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT evidence FROM dependency_records WHERE snapshot=? ORDER BY resource",
            (snapshot,),
        )
    ]
    result["exports"] = links(db, snapshot=snapshot)
    return result


def links(db, *, snapshot=None, run=None):
    if (snapshot is None) == (run is None):
        raise ValueError("Specify a snapshot or an export run")
    column = "snapshot" if snapshot is not None else "run"
    rows = db.execute(
        """SELECT d.*,a.result_id,a.sha256,a.location_id,a.root_id,a.relative_path
        FROM derivation_links d JOIN analysis_history a ON a.id=d.run WHERE d."""
        + column
        + "=? ORDER BY confirmed",
        (snapshot if snapshot is not None else run,),
    )
    return [dict(row, settings=json.loads(row["settings"])) for row in rows]


def confirm_export(db, snapshot, run, operator, reason, settings=None):
    """Explicit human confirmation of one observed GLB location, never a name match."""
    if not all(isinstance(v, str) and v.strip() for v in (operator, reason)):
        raise ValueError("Operator and evidence required")
    if settings is not None and not isinstance(settings, dict):
        raise ValueError("Invalid export settings")
    with transaction(db):
        source_report = report(db, snapshot)["report"]
        export = archive.report(db, run)
        if (
            export["status"] != "completed"
            or not export["result_id"]
            or export["quality"] in ("invalid", "skipped")
            or not export["relative_path"].lower().endswith(".glb")
            or export["report"]["facts"].get("graph", {}).get("sha256")
            != export["sha256"]
        ):
            raise ValueError("Expected a completed GLB analysis with verified content")
        if source_report["path"] == "active" and not source_report.get("stateVerified"):
            raise ValueError("Unverified live observation")
        if source_report["level"] == "animation":
            animation_capture.validate(source_report)
        db.execute(
            "INSERT INTO derivation_links VALUES(?,?,?,?,?,?)",
            (snapshot, run, operator, reason, encode(settings), _stamp(time.time())),
        )
    return comparison(db, snapshot, run)


def comparison(db, snapshot, run):
    if not db.execute(
        "SELECT 1 FROM derivation_links WHERE snapshot=? AND run=?", (snapshot, run)
    ).fetchone():
        raise ValueError("No confirmed source for this export")
    data = report(db, snapshot)["report"]
    result = dict(snapshot=snapshot, run=run, evidence="manual", controls=None)
    if data["level"] == "animation":
        result["controls"] = animation_capture.compare_export(
            data, archive.report(db, run)["report"]
        )
    return result


def _key(path, digest, version, settings):
    return hashlib.sha256(
        encode([COLLECTOR, str(path), digest, version, settings]).encode()
    ).hexdigest()


def _check(allowed):
    if not allowed():
        raise PermissionError("Snapshot authorization revoked")


def _fingerprint(path, allowed):
    _check(allowed)
    with directory(path.parent) as (parent, _):
        before = entry(parent, path.name)
        if not stat.S_ISREG(before.st_mode) or before.st_size > background.MAX_INPUT:
            raise ValueError("Expected a bounded regular file")
        with source(parent, path.name, before) as stream:
            digest = background._digest(stream, allowed, time.monotonic() + 30)
        if state(entry(parent, path.name)) != state(before):
            raise OSError("Source changed")
    return digest, before.st_size


def _resources(items, path, permit, allowed):
    rows = deepcopy(items)
    for item in rows:
        item.update(
            pathType=material_capture.path_type(item["raw"]),
            status="unchecked",
            authorization="unchecked",
            sha256=None,
            basis="owning library" if item["library"] else "original project",
        )
        if item["packed"]:
            item.update(status="packed", basis="embedded", sha256=item["packedSha256"])
    material_capture.inspect_files(
        {"resources": rows}, path, permit, lambda: _check(allowed)
    )
    return sorted(rows, key=lambda item: item["id"])


def _publish(
    db,
    data,
    settings,
    resources,
    allowed,
    *,
    path=None,
    size=None,
    baseline=None,
    verify=None,
):
    sid = data["snapshotId"]
    route = data["path"]
    session = data.get("connectionId") or _uid()
    version = data.get("version")
    digest = data.get("sha256")
    key = _key(path, digest, version, settings) if path else None
    with transaction(db):
        _check(allowed)
        if path:
            db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)", (digest, size))
            if (
                db.execute(
                    "SELECT bytes FROM blobs WHERE sha256=?", (digest,)
                ).fetchone()[0]
                != size
            ):
                raise ValueError("Conflicting file size")
        info = (data.get("sessionId"), version, route)
        db.execute(
            "INSERT OR IGNORE INTO capture_sessions VALUES(?,?,?,?)", (session, *info)
        )
        if (
            tuple(
                db.execute(
                    "SELECT upstream,blender,route FROM capture_sessions WHERE id=?",
                    (session,),
                ).fetchone()
            )
            != info
        ):
            raise ValueError("Capture connection changed")
        db.execute(
            """INSERT INTO scene_snapshots
            (id,session,route,captured,scene,layer,frame,subframe,level,coverage,save_state,
             source_path,source_sha256,baseline,collector,settings,cache_key,report)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                sid,
                session,
                route,
                data["capturedAt"],
                data["scene"],
                data.get("viewLayer"),
                data.get("frame"),
                data.get("subframe"),
                data["level"],
                data["coverage"],
                "disk" if path else data.get("saveState", "unknown"),
                str(path) if path else None,
                digest,
                baseline,
                COLLECTOR,
                encode(settings),
                key,
                encode(data),
            ),
        )
        db.executemany(
            "INSERT INTO dependency_records VALUES(?,?,?,?,?)",
            ((sid, d["id"], d["kind"], d["status"], encode(d)) for d in resources),
        )
        if verify:
            verify()
        _check(allowed)
    return dict(snapshotId=sid, reused=False)


def save_active(db, data, *, allowed, baseline=None, baseline_allowed=None):
    """Only explicit disk evidence may be referenced. Never open a path supplied by MCP."""
    _check(allowed)
    if data["path"] != "active" or "sha256" in data or "copySha256" in data:
        raise ValueError("Expected a live observation without a file digest")
    if data.get("saveState") == "unsaved" and data.get("projectPath"):
        raise ValueError("Unsaved scene cannot have a project path")
    verify = None
    if baseline is not None:
        if data.get("saveState") not in ("dirty", "saved") or not baseline_allowed:
            raise ValueError("No authorized disk baseline")
        disk = report(db, baseline)
        if disk["route"] != "offline" or data.get("projectPath") != disk["source_path"]:
            raise ValueError("Disk baseline does not match this project")
        path = Path(disk["source_path"])

        def verify():
            if (
                _fingerprint(path, lambda: baseline_allowed(path))[0]
                != disk["source_sha256"]
            ):
                raise ValueError("Disk baseline changed")

    resources = data.get("materials", {}).get("resources", [])
    return _publish(db, data, {}, resources, allowed, baseline=baseline, verify=verify)


def capture_file(
    db,
    path,
    target=None,
    *,
    allowed,
    trusted=False,
    dependency_allowed=None,
    binary=None,
    level="structure",
    object_name=None,
    frame=None,
    view_layer=None,
    reuse=False,
):
    """Reuse only a previous observation under the same request and rechecked inputs."""
    path = Path(path)
    if (
        os.name != "posix"
        or trusted is not True
        or not path.is_absolute()
        or ".." in path.parts
        or path.suffix.lower() != ".blend"
    ):
        raise ValueError("Expected a trusted canonical Blender source")
    settings = dict(
        target=target,
        level=level,
        objectName=object_name,
        frame=frame,
        viewLayer=view_layer,
        mode="VIEWPORT" if level == "geometry" else "definition",
        binary=background.selected(binary),
    )
    digest, size = _fingerprint(path, allowed)
    if reuse:
        version = background.probe(binary)["version"]
        key = _key(path, digest, version, settings)
        hit = db.execute(
            "SELECT id FROM scene_snapshots WHERE cache_key=? ORDER BY rowid DESC LIMIT 1",
            (key,),
        ).fetchone()
        if hit:
            previous = report(db, hit[0])
            resources = previous["dependencies"]
            if all(
                d["status"] in ("available", "packed") and d["sha256"]
                for d in resources
            ):
                current = _resources(resources, path, dependency_allowed, allowed)
                if current == resources and _fingerprint(path, allowed) == (
                    digest,
                    size,
                ):
                    _check(allowed)
                    return dict(snapshotId=hit[0], reused=True)
    data = background.offline(
        path,
        target,
        allowed=allowed,
        trusted=trusted,
        binary=binary,
        level=level,
        object_name=object_name,
        frame=frame,
        view_layer=view_layer,
        dependency_allowed=dependency_allowed,
        inventory=True,
    )
    if data["sha256"] != digest:
        raise OSError("Source changed during capture")
    if level == "materials":
        resources = data["materials"]["resources"]
    else:
        resources = _resources(data.pop("inventory"), path, dependency_allowed, allowed)
    resources = sorted(resources, key=lambda d: d["id"])

    def verify():
        if _resources(resources, path, dependency_allowed, allowed) != resources:
            raise OSError("Dependencies changed before publication")
        if _fingerprint(path, allowed) != (digest, size):
            raise OSError("Source changed before publication")

    return _publish(
        db, data, settings, resources, allowed, path=path, size=size, verify=verify
    )
