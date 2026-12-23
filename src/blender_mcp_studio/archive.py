"""Opt-in local analysis history. Content evidence is independent of asset ownership."""

from dataclasses import asdict, replace
import hashlib
import json
import stat
import time
import uuid

from . import analysis
from .ledger import _relative, _stamp
from .library import register_component, trace_component, transaction
from .scanner import Scan, directory, entry, source, state, root_hint

REVISION = "1"
MODULES = dict(geometry=True, rig=True, materials=True, animations=True)


def encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def hash_stream(stream, scan, size):
    h = hashlib.sha256()
    while size:
        scan.checkpoint()
        chunk = stream.read(min(size, 1 << 20))
        if not chunk:
            raise OSError("Truncated analysis input")
        size -= len(chunk)
        h.update(chunk)
    if stream.read(1):
        raise OSError("Growing analysis input")
    return h.hexdigest()


def _details(row):
    data = dict(row)
    for field in ("counts", "config"):
        data[field] = json.loads(data[field])
    return data


def history(db, run=None):
    if run is None:
        return [
            _details(r)
            for r in db.execute(
                "SELECT * FROM analysis_history ORDER BY started_at DESC,id"
            )
        ]
    row = db.execute("SELECT * FROM analysis_history WHERE id=?", (run,)).fetchone()
    if not row:
        raise ValueError("Unknown analysis run")
    return _details(row)


def report(db, run):
    item = history(db, run)
    if item["result_id"] is not None:
        raw = db.execute(
            "SELECT report FROM analysis_results WHERE id=?", (item["result_id"],)
        ).fetchone()[0]
        item["report"] = json.loads(raw)
        item["bindings"] = [
            dict(row)
            for row in db.execute(
                """SELECT b.version_id,v.asset_id,b.location_id,b.operator,b.reason,b.bound_at
            FROM analysis_bindings b JOIN asset_versions v ON b.version_id=v.id
            WHERE b.result_id=? AND b.location_id=?""",
                (item["result_id"], item["location_id"]),
            )
        ]
    return item


def trace(db, record):
    data = trace_component(db, record)
    data["evidence_reports"] = [
        dict(row)
        for row in db.execute(
            """SELECT e.result_id,e.source_id,e.ordinal,
                r.analyzer,r.quality,r.published_at,b.location_id,
                (SELECT a.id FROM analysis_runs a
                 WHERE a.result_id=e.result_id AND a.location_id=b.location_id
                 ORDER BY a.rowid LIMIT 1) AS report_run
            FROM component_evidence e JOIN analysis_results r ON r.id=e.result_id
            JOIN analysis_bindings b ON b.version_id=e.version_id AND b.result_id=e.result_id
            WHERE e.record_id=? ORDER BY r.published_at,b.location_id""",
            (record,),
        )
    ]
    return data


def _insert(db, result, digest, version, key, quality, payload, components, stamp):
    db.execute(
        "INSERT INTO analysis_results VALUES(?,?,?,?,?,?,?)",
        (result, digest, version, key, quality, payload, stamp),
    )
    db.executemany(
        "INSERT INTO analysis_components VALUES(?,?,?,?,?)",
        (
            (result, c["id"], c["kind"], c["locator"], i)
            for i, c in enumerate(components)
        ),
    )


def analyze_file(ledger, root, relative, *, limits=None):
    _relative(relative)
    scan = Scan(ledger, root, retry=relative)
    db = ledger.db
    limits = limits or analysis.Limits()
    config = encode(dict(modules=MODULES, limits=asdict(limits)))
    key = hashlib.sha256(config.encode()).hexdigest()
    version = analysis.registry(False, **MODULES)[".glb"].version + "@" + REVISION
    lock_key = version + ":" + key
    scope = replace(scan.scope, analyzer=lock_key, mode="analyze:" + relative)
    run, scan.lease = ledger.claim(
        root, scan.grant, uuid.uuid4().hex, hint=scan.hint, scope=scope
    )
    if not scan.lease:
        return dict(id=run, status="active")
    lease = scan.lease
    scan.renew_at = ledger.clock() + ledger.ttl / 3
    path = scan.path / relative
    try:
        with transaction(db):
            ledger._guard(lease, ledger.clock())
            db.execute(
                """INSERT INTO analysis_runs(id,relative_path,analyzer,config,config_hash)
                VALUES(?,?,?,?,?)""",
                (run, relative, version, config, key),
            )
        scan.phase("hashing")
        scan.access(relative)
        with directory(path.parent) as (parent, _):
            before = entry(parent, path.name)
            if not stat.S_ISREG(before.st_mode):
                raise OSError("Expected regular file")
            if before.st_size > min(256 << 20, limits.file_bytes):
                raise ValueError("File exceeds analysis limit")
            scan.access(relative)
            with source(parent, path.name, before) as stream:
                digest = hash_stream(stream, scan, before.st_size)
            scan.stable(relative, before)
            size, modified, hint = state(before)
            ledger.observe(
                lease, relative, digest, size, modified_ns=modified, file_hint=hint
            )
            with transaction(db):
                ledger._guard(lease, ledger.clock())
                db.execute(
                    """UPDATE analysis_runs SET sha256=?,location_id=(
                    SELECT id FROM locations WHERE root_id=? AND relative_path=? AND valid_until IS NULL AND sha256=?)
                    WHERE id=?""",
                    (digest, root, relative, digest, run),
                )
            scan.phase("analyzing")
            with scan.inspection(digest, analyzer=lock_key):
                cached = db.execute(
                    """SELECT id FROM analysis_results
                    WHERE sha256=? AND analyzer=? AND config_hash=? AND quality='valid'""",
                    (digest, version, key),
                ).fetchone()
                scan.access(relative)
                with source(parent, path.name, before) as stream:
                    if cached:
                        result, quality = cached[0], "valid"
                    else:
                        data = analysis.analyze(
                            relative,
                            stream,
                            limits=limits,
                            checkpoint=scan.checkpoint,
                            **MODULES,
                        )
                        graph = data["facts"].get("graph", {})
                        quality = data["status"]
                        if graph and graph["sha256"] != digest:
                            raise OSError("Changed graph input")
                        if quality == "valid" and not {"graph", *MODULES}.issubset(
                            data["facts"]
                        ):
                            raise ValueError("Incomplete analysis")
                        payload = encode(data)
                        # Retried partial reports retain separate attempts but share identical evidence.
                        identity = hashlib.sha256(
                            encode([digest, version, key]).encode()
                        )
                        identity.update(payload.encode())
                        result = identity.hexdigest()
                    stream.seek(0)
                    if hash_stream(stream, scan, before.st_size) != digest:
                        raise OSError("Changed analysis input")
                scan.stable(relative, before)
                ledger.renew(lease)

                def publish(stamp):
                    if (
                        not cached
                        and not db.execute(
                            "SELECT 1 FROM analysis_results WHERE id=?", (result,)
                        ).fetchone()
                    ):
                        _insert(
                            db,
                            result,
                            digest,
                            version,
                            key,
                            quality,
                            payload,
                            graph.get("components", []),
                            stamp,
                        )
                    ledger.check_access(
                        root, lease.grant, root_hint(scan.path), relative
                    )
                    with directory(path.parent) as (current, _):
                        if state(entry(current, path.name)) != state(before):
                            raise OSError("Source changed before publication")
                    changed = db.execute(
                        """UPDATE analysis_runs SET result_id=?,reused=?
                        WHERE id=? AND location_id IN (SELECT id FROM locations WHERE last_seen_run_id=?
                        AND content_verified=1 AND valid_until IS NULL)""",
                        (result, int(bool(cached)), run, run),
                    )
                    if not changed.rowcount:
                        raise ValueError("Stale analysis source")

                ledger.finish(
                    lease,
                    "completed" if quality == "valid" else "partial",
                    counts={"quality": quality, "reused": bool(cached)},
                    publish=publish,
                )
    except (Exception, KeyboardInterrupt) as exc:
        cancelled = isinstance(exc, KeyboardInterrupt)
        try:
            ledger.finish(
                lease,
                "cancelled" if cancelled else "failed",
                counts={"error": str(exc)},
            )
        except PermissionError:
            # Revocation or takeover already fenced this worker.
            pass
        if not cancelled:
            raise
    return history(db, run)


def bind(db, run, asset, version, operator, reason, *, name=None, previous=None):
    """Explicitly assign this one observed source to a logical version."""
    if not all(v and v.strip() for v in (asset, version, operator, reason)):
        raise ValueError("Asset, version, operator and evidence are required")
    item = report(db, run)
    if (
        item["quality"] not in ("valid", "unknown", "unsupported")
        or "graph" not in item["report"]["facts"]
    ):
        raise ValueError("No usable component graph")
    digest, result, location = item["sha256"], item["result_id"], item["location_id"]
    graph = item["report"]["facts"]["graph"]
    if graph["sha256"] != digest:
        raise ValueError("Content mismatch")
    records = {}
    with transaction(db):
        existing = db.execute("SELECT name FROM assets WHERE id=?", (asset,)).fetchone()
        if not existing:
            if not name or not name.strip():
                raise ValueError("Provide --name for a new asset")
            db.execute("INSERT INTO assets VALUES(?,?)", (asset, name))
        elif name is not None and name != existing[0]:
            raise ValueError("Existing asset name differs")
        old = db.execute(
            "SELECT asset_id,sha256,previous_id FROM asset_versions WHERE id=?",
            (version,),
        ).fetchone()
        if old:
            if (
                old[0] != asset
                or old[1] != digest
                or (previous is not None and previous != old[2])
            ):
                raise ValueError("Version identity conflict")
        else:
            db.execute(
                "INSERT INTO asset_versions VALUES(?,?,?,?,?)",
                (version, asset, digest, "analysis:" + run, previous),
            )
        db.execute(
            "INSERT INTO version_sources VALUES(?,?,?) ON CONFLICT DO NOTHING",
            (version, location, digest),
        )
        db.execute(
            "INSERT INTO analysis_bindings VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (version, result, digest, location, operator, reason, _stamp(time.time())),
        )
        for c in graph["components"]:
            records[c["id"]] = register_component(
                db, version, c["kind"], c["locator"], c, item["analyzer"], reason
            )
        db.executemany(
            """INSERT INTO component_links VALUES(?,?,?,?) ON CONFLICT DO NOTHING""",
            (
                (version, records[e["source"]], e["relation"], records[e["target"]])
                for e in graph["links"]
            ),
        )
        # One pointer per version/report. Keep the actual measurements in the shared report.
        db.execute(
            """INSERT INTO observations(version_id,kind,field,value,method,analyzer_version,evidence)
            SELECT ?,'measurement','analysis_result',?,'glb',?,?
            WHERE NOT EXISTS(SELECT 1 FROM observations WHERE version_id=? AND field='analysis_result' AND value=?)""",
            (version, result, item["analyzer"], "analysis:" + run, version, result),
        )
    return dict(asset=asset, version=version, result_id=result, records=records)
