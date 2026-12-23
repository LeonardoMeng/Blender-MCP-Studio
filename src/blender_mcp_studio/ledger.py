"""Storage contracts for supplied observations. Never walks or opens asset paths."""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import time
import uuid
from pathlib import PurePosixPath, PureWindowsPath

from .library import transaction
from .schema_v3 import normalized


def _uid():
    return uuid.uuid4().hex


def _stamp(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="microseconds")


def _relative(path):
    if (
        not path
        or path == "."
        or "\\" in path
        or ":" in path
        or "\0" in path
        or PurePosixPath(path).is_absolute()
        or ".." in PurePosixPath(path).parts
        or str(PurePosixPath(path)) != path
    ):
        raise ValueError("Expected a normalized relative path")


@dataclass(frozen=True)
class Scope:
    recursive: bool = True
    exclude: tuple[str, ...] = ()
    extensions: tuple[str, ...] = (".glb",)
    analyzer: str = "1"
    mode: str = "incremental"

    def includes(self, path):
        _relative(path)
        parts = PurePosixPath(path)
        return (
            (self.recursive or len(parts.parts) == 1)
            and parts.suffix.lower() in self.extensions
            and not any(
                fnmatch.fnmatchcase(str(item), pattern)
                for pattern in self.exclude
                for item in (parts, *parts.parents)
            )
        )

    def permits(self, requested):
        return (
            (not requested.recursive or self.recursive)
            and set(self.exclude).issubset(requested.exclude)
            and set(requested.extensions).issubset(self.extensions)
        )

    def snapshot(self):
        return json.dumps(asdict(self), sort_keys=True)


@dataclass(frozen=True)
class Lease:
    run: str
    root: str
    grant: str
    worker: str
    generation: int


class Ledger:
    def __init__(self, db, clock=time.time, ttl=60):
        if ttl <= 0:
            raise ValueError("Lease duration must be positive")
        self.db, self.clock, self.ttl = db, clock, ttl

    def register(self, path, hint=None, previous=None):
        if not (
            PurePosixPath(path).is_absolute() or PureWindowsPath(path).is_absolute()
        ):
            raise ValueError("Expected absolute root")
        root = _uid()
        with transaction(self.db):
            self.db.execute(
                """INSERT INTO roots(id,path,normalized_path,identity_hint,created_at,migrated_from)
                VALUES(?,?,?,?,?,?)""",
                (root, path, normalized(path), hint, _stamp(self.clock()), previous),
            )
        return root

    def grant(self, root, operator, reason, scope=Scope()):
        key = _uid()
        with transaction(self.db):
            if not self.db.execute(
                "SELECT 1 FROM roots WHERE id=? AND archived_at IS NULL", (root,)
            ).fetchone():
                raise ValueError("Inactive root")
            self.db.execute(
                """INSERT INTO root_authorizations(id,root_id,scope,granted_at,granted_by,reason)
                VALUES(?,?,?,?,?,?)""",
                (key, root, scope.snapshot(), self.clock(), operator, reason),
            )
        return key

    def revoke(self, root, reason, *, archive=False):
        with transaction(self.db):
            now = self.clock()
            self.db.execute(
                "UPDATE root_authorizations SET revoked_at=?,revoke_reason=? WHERE root_id=? AND revoked_at IS NULL",
                (now, reason, root),
            )
            self._interrupt(root, now, "revoked")
            if archive:
                self.db.execute(
                    "UPDATE roots SET archived_at=? WHERE id=? AND archived_at IS NULL",
                    (_stamp(now), root),
                )

    def _interrupt(self, root, now, reason):
        self.db.execute(
            """UPDATE scan_runs SET status='interrupted',ended_at=?,finished_reason=?
            WHERE root_id=? AND status='active' AND generation IS NOT NULL""",
            (_stamp(now), reason, root),
        )

    def _permission(self, root, grant):
        row = self.db.execute(
            """SELECT a.scope,r.identity_hint FROM root_authorizations a JOIN roots r ON r.id=a.root_id
            WHERE a.id=? AND a.root_id=? AND a.revoked_at IS NULL AND r.archived_at IS NULL""",
            (grant, root),
        ).fetchone()
        if not row:
            raise PermissionError("Inactive authorization")
        return row

    def check_access(self, root, grant, hint, path=None):
        scope, expected = self._permission(root, grant)
        if expected is not None and expected != hint:
            raise PermissionError("Directory identity changed or unavailable")
        if path is not None and not Scope(**json.loads(scope)).includes(path):
            raise PermissionError("Outside scope")

    def claim(self, root, grant, worker, *, hint=None, scope=None):
        """Duplicate requests receive the task ID but never another worker's lease."""
        with transaction(self.db):
            self.check_access(root, grant, hint)
            allowed = self._permission(root, grant)[0]
            snapshot = allowed if scope is None else scope.snapshot()
            if scope is not None and not Scope(**json.loads(allowed)).permits(scope):
                raise PermissionError("Request differs from authorized scope")
            now = self.clock()
            active = self.db.execute(
                """SELECT id,authorization_id,scope_snapshot,lease_until FROM scan_runs
                WHERE root_id=? AND status='active' AND generation IS NOT NULL""",
                (root,),
            ).fetchone()
            if active and active[3] > now:
                if active[1] != grant or active[2] != snapshot:
                    raise RuntimeError("Root busy")
                return active[0], None
            self._interrupt(root, now, "expired")
            generation = self.db.execute(
                "SELECT coalesce(max(generation),0)+1 FROM scan_runs WHERE root_id=?",
                (root,),
            ).fetchone()[0]
            run = _uid()
            self.db.execute(
                """INSERT INTO scan_runs(id,root_id,started_at,status,authorization_id,scope_snapshot,
                scope_hash,scan_mode,phase,heartbeat_at,lease_until,worker_id,generation,location_cutoff)
                VALUES(?,?,?,'active',?,?,?,?,'observing',?,?,?,?,(SELECT coalesce(max(id),0) FROM locations))""",
                (
                    run,
                    root,
                    _stamp(now),
                    grant,
                    snapshot,
                    hashlib.sha256(snapshot.encode()).hexdigest(),
                    json.loads(snapshot)["mode"],
                    now,
                    now + self.ttl,
                    worker,
                    generation,
                ),
            )
            return run, Lease(run, root, grant, worker, generation)

    def _guard(self, lease, now):
        self._permission(lease.root, lease.grant)
        row = self.db.execute(
            """SELECT scope_snapshot,location_cutoff FROM scan_runs
            WHERE id=? AND root_id=? AND authorization_id=? AND worker_id=? AND generation=?
            AND status='active' AND lease_until>?""",
            (lease.run, lease.root, lease.grant, lease.worker, lease.generation, now),
        ).fetchone()
        if not row:
            raise PermissionError("Stale lease")
        return Scope(**json.loads(row[0])), row[1]

    def renew(self, lease):
        with transaction(self.db):
            now = self.clock()
            self._guard(lease, now)
            self.db.execute(
                "UPDATE scan_runs SET heartbeat_at=?,lease_until=? WHERE id=?",
                (now, now + self.ttl, lease.run),
            )

    def observe(
        self,
        lease,
        path,
        digest=None,
        size=None,
        *,
        error=None,
        modified_ns=None,
        file_hint=None,
        summary=None,
        counts=None,
    ):
        """Record existence, not approval or logical asset identity."""
        with transaction(self.db):
            now = self.clock()
            scope, _ = self._guard(lease, now)
            if scope.mode.startswith("validate:"):
                raise PermissionError("Validation cannot register files")
            if (
                scope.mode.startswith(("retry:", "analyze:"))
                and scope.mode.split(":", 1)[1] != path
            ):
                raise PermissionError("Outside retry target")
            if not scope.includes(path):
                raise PermissionError("Outside frozen scope")
            if digest is None and not error:
                raise ValueError("Missing digest or error")
            if counts is not None:
                self.db.execute(
                    "UPDATE scan_runs SET progress=progress+1, counts=? WHERE id=?",
                    (json.dumps(counts), lease.run),
                )
                self.db.execute(
                    """UPDATE scan_errors SET retry_status='retried'
                    WHERE relative_path=? AND retry_status='pending' AND stage IN ('read','parse')
                    AND run_id IN (SELECT id FROM scan_runs WHERE root_id=?)""",
                    (path, lease.root),
                )
            if error:
                self.db.execute(
                    """INSERT INTO scan_errors(run_id,relative_path,stage,reason,retry_status)
                    VALUES(?,?,?,?,'pending')""",
                    (lease.run, path, "read" if digest is None else "parse", error),
                )
            old = self.db.execute(
                "SELECT id,sha256 FROM locations WHERE root_id=? AND relative_path=? AND valid_until IS NULL",
                (lease.root, path),
            ).fetchone()
            if digest is None:
                if old:
                    self.db.execute(
                        "UPDATE locations SET last_seen_run_id=?,modified_ns=NULL,content_verified=0 WHERE id=?",
                        (lease.run, old[0]),
                    )
                return
            self.db.execute(
                "INSERT INTO blobs VALUES(?,?) ON CONFLICT(sha256) DO NOTHING",
                (digest, size),
            )
            if (
                self.db.execute(
                    "SELECT bytes FROM blobs WHERE sha256=?", (digest,)
                ).fetchone()[0]
                != size
            ):
                raise ValueError("Conflicting byte count")
            if summary is not None or (counts is not None and error):
                self.db.execute(
                    """INSERT INTO inspections VALUES(?,?,?,?)
                    ON CONFLICT(sha256,analyzer) DO UPDATE SET summary=excluded.summary,error=excluded.error
                    WHERE inspections.error IS NOT NULL AND excluded.summary IS NOT NULL""",
                    (digest, scope.analyzer, summary, error),
                )
            if old and old[1] == digest:
                self.db.execute(
                    """UPDATE locations SET last_seen_run_id=?,modified_ns=?,file_identity_hint=?,
                    content_verified=1 WHERE id=?""",
                    (lease.run, modified_ns, file_hint, old[0]),
                )
                return
            if old:
                self.db.execute(
                    "UPDATE locations SET valid_until=?,end_reason='replaced' WHERE id=?",
                    (_stamp(now), old[0]),
                )
            self.db.execute(
                """INSERT INTO locations(root_id,relative_path,sha256,valid_from,first_seen_run_id,
                last_seen_run_id,modified_ns,file_identity_hint,content_verified) VALUES(?,?,?,?,?,?,?,?,1)""",
                (
                    lease.root,
                    path,
                    digest,
                    _stamp(now),
                    lease.run,
                    lease.run,
                    modified_ns,
                    file_hint,
                ),
            )

    def finish(
        self, lease, outcome, *, coverage_complete=False, counts=None, publish=None
    ):
        if outcome not in {"completed", "partial", "cancelled", "failed", "offline"}:
            raise ValueError("Invalid outcome")
        if coverage_complete and outcome != "completed":
            raise ValueError("Incomplete run cannot confirm absence")
        with transaction(self.db):
            now = self.clock()
            scope, cutoff = self._guard(lease, now)
            if coverage_complete and scope.mode.startswith(
                ("retry:", "validate:", "analyze:")
            ):
                raise ValueError("A single-file operation cannot confirm absence")
            missing = []
            stamp = _stamp(now)
            if coverage_complete:
                rows = self.db.execute(
                    """SELECT id,relative_path FROM locations WHERE root_id=? AND id<=?
                    AND valid_until IS NULL AND last_seen_run_id IS NOT ?""",
                    (lease.root, cutoff, lease.run),
                )
                missing = [(stamp, r[0]) for r in rows if scope.includes(r[1])]
                self.db.executemany(
                    "UPDATE locations SET valid_until=?,end_reason='missing' WHERE id=?",
                    missing,
                )
                self.db.execute(
                    "UPDATE roots SET last_success=? WHERE id=?", (stamp, lease.root)
                )
            if publish is not None:
                publish(stamp)
            self._guard(lease, self.clock())
            self.db.execute(
                """UPDATE scan_runs SET ended_at=?,status=?,phase='finished',coverage_complete=?,
                finished_reason=? WHERE id=?""",
                (stamp, outcome, int(coverage_complete), outcome, lease.run),
            )
            if counts is not None:
                counts["missing"] = len(missing)
                self.db.execute(
                    "UPDATE scan_runs SET counts=? WHERE id=?",
                    (json.dumps(counts), lease.run),
                )
            return len(missing)
