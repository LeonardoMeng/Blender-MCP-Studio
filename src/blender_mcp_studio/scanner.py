"""Explicit local GLB scans. Only the registration boundary accepts a root path."""

from contextlib import contextmanager
from dataclasses import replace
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time
import uuid

from .core import measure_stream
from .ledger import Scope, _relative
from .library import transaction

ANALYZER = "glb-basic-1"


def identity(info):
    return f"{info.st_dev}:{info.st_ino}"


def state(info):
    return (info.st_size, info.st_mtime_ns, f"{identity(info)}:{info.st_ctime_ns}")


def checked(info):
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise PermissionError("Link or reparse point")
    return info


def root_hint(path):
    if path.resolve(strict=True) != path:
        raise PermissionError("Root path changed")
    info = checked(path.lstat())
    if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise PermissionError("Expected an identifiable directory")
    return identity(info)


def add(ledger, path, operator, scope=Scope(), previous=None):
    path = Path(path).expanduser()
    checked(path.lstat())
    for parent in path.absolute().parents:
        # System aliases such as /var on macOS are canonicalized at registration.
        if sys.platform != "darwin" or str(parent) not in {"/var", "/tmp", "/etc"}:
            checked(parent.lstat())
    path = path.resolve(strict=True)
    root = ledger.register(str(path), root_hint(path), previous)
    ledger.grant(root, operator, "local add", scope)
    return root


@contextmanager
def directory(path):
    """Walk from the filesystem anchor without following substituted components."""
    if os.name == "nt":
        for part in (*reversed(path.parents), path):
            checked(part.lstat())
        yield path, path.stat()
        return
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor, flags)
    try:
        for name in path.parts[1:]:
            child = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, os.fstat(fd)
    finally:
        os.close(fd)


def entry(parent, name):
    if isinstance(parent, Path):
        return checked((parent / name).lstat())
    return checked(os.stat(name, dir_fd=parent, follow_symlinks=False))


@contextmanager
def source(parent, name, before):
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    fd = (
        os.open(parent / name, flags)
        if isinstance(parent, Path)
        else os.open(name, flags, dir_fd=parent)
    )
    with os.fdopen(fd, "rb") as stream:
        if state(os.fstat(fd)) != state(before):
            raise OSError("File replaced before reading")
        yield stream
        if state(os.fstat(fd)) != state(before):
            raise OSError("File changed while reading")


class Scan:
    def __init__(self, ledger, root, *, verify=False, retry=None):
        self.ledger = ledger
        self.db = ledger.db
        row = self.db.execute(
            """SELECT r.path,r.identity_hint,a.id,a.scope FROM roots r
            JOIN root_authorizations a ON r.id=a.root_id WHERE r.id=? AND r.archived_at IS NULL
            AND a.revoked_at IS NULL""",
            (root,),
        ).fetchone()
        if not row or not row[1]:
            raise PermissionError(
                "Expected a registered, authorized directory with identity"
            )
        self.root, self.path, self.hint, self.grant = root, Path(row[0]), row[1], row[2]
        allowed = Scope(**json.loads(row[3]))
        if retry is not None and not allowed.includes(retry):
            raise PermissionError("Retry outside scope")
        self.retry = retry
        mode = (
            "retry:" + retry
            if retry is not None
            else "verify" if verify else "incremental"
        )
        self.scope = replace(
            allowed, mode=mode, analyzer=ANALYZER, extensions=(".glb",)
        )
        self.counts = dict(hashed=0, parsed=0, unchanged=0, errors=0)
        self.directories = {}
        self.complete = retry is None

    def checkpoint(self):
        if self.ledger.clock() >= self.renew_at:
            self.ledger.renew(self.lease)
            self.renew_at = self.ledger.clock() + self.ledger.ttl / 3

    def access(self, relative=None):
        self.checkpoint()
        self.ledger._guard(self.lease, self.ledger.clock())
        self.ledger.check_access(self.root, self.grant, root_hint(self.path), relative)

    def phase(self, name):
        with transaction(self.db):
            self.ledger._guard(self.lease, self.ledger.clock())
            self.db.execute(
                "UPDATE scan_runs SET phase=? WHERE id=?", (name, self.lease.run)
            )

    def gap(self, path, error):
        self.complete = False
        self.counts["errors"] += 1
        with transaction(self.db):
            self.ledger._guard(self.lease, self.ledger.clock())
            self.db.execute(
                """INSERT INTO scan_errors(run_id,relative_path,stage,reason,retry_status)
                VALUES(?,?,'enumerate',?,'pending')""",
                (self.lease.run, path, str(error)),
            )

    def cached(self, digest):
        return self.db.execute(
            "SELECT error FROM inspections WHERE sha256=? AND analyzer=?",
            (digest, ANALYZER),
        ).fetchone()

    @contextmanager
    def inspection(self, digest, *, analyzer=ANALYZER):
        # Competing roots wait outside write transactions. Dead owners expire with their run.
        key = (digest, analyzer, self.lease.run)
        while True:
            self.checkpoint()
            with transaction(self.db):
                now = self.ledger.clock()
                self.ledger._guard(self.lease, now)
                self.db.execute(
                    """DELETE FROM inspection_claims WHERE sha256=? AND analyzer=?
                    AND NOT EXISTS(SELECT 1 FROM scan_runs WHERE id=run_id AND status='active' AND lease_until>?)""",
                    (*key[:2], now),
                )
                owned = self.db.execute(
                    "INSERT OR IGNORE INTO inspection_claims VALUES(?,?,?)", key
                ).rowcount
            if owned:
                break
            time.sleep(0.05)
        try:
            yield self.cached(digest) if analyzer == ANALYZER else None
        finally:
            self.db.execute(
                "DELETE FROM inspection_claims WHERE sha256=? AND analyzer=? AND run_id=?",
                key,
            )

    def stable(self, relative, before):
        self.access(relative)
        path = self.path / relative
        with directory(path.parent) as (parent, _):
            if state(entry(parent, path.name)) != state(before):
                raise OSError("File changed during scan")

    def file(self, parent, relative, before):
        self.access(relative)
        name = Path(relative).name
        size, modified, hint = state(before)

        def save(digest, error, summary=None):
            self.stable(relative, before)
            self.counts["errors"] += int(error is not None)
            self.ledger.observe(
                self.lease,
                relative,
                digest,
                size,
                error=error,
                summary=summary,
                modified_ns=modified,
                file_hint=hint,
                counts=self.counts,
            )

        try:
            if not stat.S_ISREG(before.st_mode):
                raise OSError("Not a regular file")
            if self.scope.mode == "incremental":
                old = self.db.execute(
                    """SELECT l.sha256,i.error FROM locations l JOIN blobs b USING(sha256)
                    JOIN inspections i USING(sha256) WHERE l.root_id=? AND l.relative_path=? AND l.valid_until IS NULL
                    AND l.content_verified=1 AND b.bytes=? AND l.modified_ns=? AND l.file_identity_hint=? AND i.analyzer=?""",
                    (self.root, relative, size, modified, hint, ANALYZER),
                ).fetchone()
                if old:
                    self.counts["unchanged"] += 1
                    save(*old)
                    return
            with source(parent, name, before) as stream:
                sha = hashlib.sha256()
                while block := stream.read(1 << 20):
                    self.checkpoint()
                    sha.update(block)
                digest = sha.hexdigest()
            self.counts["hashed"] += 1
            with self.inspection(digest) as cached:
                if cached and not (cached[0] and self.retry):
                    save(digest, cached[0])
                    return
                self.access(relative)
                self.counts["parsed"] += 1
                with source(parent, name, before) as stream:
                    try:
                        if not 20 <= size <= 256 << 20:
                            raise ValueError("Expected GLB up to 256 MiB")
                        result = measure_stream(stream, relative, self.checkpoint)
                    except ValueError as exc:
                        summary, error = None, str(exc)
                    else:
                        if result["sha256"] != digest:
                            raise OSError("Content changed between reads")
                        del result["file"]
                        summary, error = json.dumps(result), None
                save(digest, error, summary)
        except OSError as exc:
            self.counts["errors"] += 1
            self.ledger.observe(
                self.lease, relative, error=str(exc), counts=self.counts
            )

    def walk(self):
        pending = [Path(self.retry).parent.as_posix() if self.retry else "."]
        while pending:
            folder = pending.pop()
            self.access()
            try:
                with directory(self.path / folder) as (parent, info):
                    if folder == "." and identity(info) != self.hint:
                        raise PermissionError("Directory replaced")
                    self.directories[folder] = state(info)
                    if self.retry:
                        names = [Path(self.retry).name]
                    else:
                        names = []
                        with os.scandir(parent) as entries:
                            for item in entries:
                                self.checkpoint()
                                names.append(item.name)
                    self.phase("checking")
                    for name in sorted(names):
                        relative = (Path(folder) / name).as_posix()
                        if any(fnmatchcase(relative, p) for p in self.scope.exclude):
                            continue
                        try:
                            relative.encode("utf8")
                            _relative(relative)
                            self.access()
                            before = entry(parent, name)
                        except (OSError, ValueError) as exc:
                            self.gap(
                                relative.encode("utf8", "backslashreplace").decode(),
                                exc,
                            )
                            continue
                        if (
                            stat.S_ISDIR(before.st_mode)
                            and self.scope.recursive
                            and not self.retry
                        ):
                            pending.append(relative)
                        elif self.scope.includes(relative):
                            self.file(parent, relative, before)
                self.phase("discovering")
            except OSError as exc:
                self.gap(folder, exc)

    def run(self):
        run, self.lease = self.ledger.claim(
            self.root, self.grant, uuid.uuid4().hex, hint=self.hint, scope=self.scope
        )
        if not self.lease:
            return dict(run=run, status="active")
        self.renew_at = self.ledger.clock() + self.ledger.ttl / 3
        try:
            self.phase("preparing")
            self.access()
            database = self.db.execute("PRAGMA database_list").fetchone()[2]
            if database and Path(database).resolve().is_relative_to(self.path):
                raise ValueError("Keep the index outside scanned roots")
            self.phase("discovering")
            self.walk()
            self.phase("reconciling")
            for folder, stamp in self.directories.items():
                self.checkpoint()
                try:
                    with directory(self.path / folder) as (_, info):
                        if state(info) != stamp:
                            raise OSError("Directory changed during enumeration")
                except OSError as exc:
                    self.gap(folder, exc)
            self.access()
            outcome = (
                "completed"
                if self.complete or (self.retry and not self.counts["errors"])
                else "partial"
            )
        except KeyboardInterrupt:
            outcome = "cancelled"
        except OSError as exc:
            self.gap(".", exc)
            outcome = "offline"
        except Exception:
            self.ledger.finish(self.lease, "failed", counts=self.counts)
            raise
        self.ledger.finish(
            self.lease,
            outcome,
            coverage_complete=self.complete and outcome == "completed",
            counts=self.counts,
        )
        return dict(run=run, status=outcome, **self.counts)


def validate(
    ledger,
    root,
    relative,
    *,
    limits=None,
    structure=False,
    geometry=False,
    rig=False,
    materials=False,
    animations=False,
):
    """Validate one authorized GLB without publishing or changing location history."""
    from .analysis import registry, Limits, analyze

    _relative(relative)
    scan = Scan(ledger, root, retry=relative)
    limits = limits or Limits()
    version = registry(structure, geometry, rig, materials, animations)[".glb"].version
    scope = replace(scan.scope, analyzer=version, mode="validate:" + relative)
    run, scan.lease = ledger.claim(
        root, scan.grant, uuid.uuid4().hex, hint=scan.hint, scope=scope
    )
    if not scan.lease:
        return dict(run=run, status="active")
    scan.renew_at = ledger.clock() + ledger.ttl / 3
    path = scan.path / relative
    try:
        scan.phase("validating")
        scan.access(relative)
        with directory(path.parent) as (parent, _):
            before = entry(parent, path.name)
            if not stat.S_ISREG(before.st_mode):
                raise OSError("Not a regular file")
            scan.access(relative)
            with source(parent, path.name, before) as stream:
                report = analyze(
                    relative,
                    stream,
                    limits=limits,
                    checkpoint=scan.checkpoint,
                    structure=structure,
                    geometry=geometry,
                    rig=rig,
                    materials=materials,
                    animations=animations,
                )
            scan.stable(relative, before)
    except KeyboardInterrupt:
        ledger.finish(scan.lease, "cancelled")
        return dict(run=run, status="cancelled")
    except Exception:
        ledger.finish(scan.lease, "failed")
        raise
    ledger.finish(scan.lease, "completed", counts={"validation": report["status"]})
    return dict(run=run, **report)
