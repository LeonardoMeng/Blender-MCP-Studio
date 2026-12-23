"""Storage only. Rebuild tables with stable IDs and verify references before commit."""

import ntpath
import posixpath


def normalized(path):
    # Preserve the spelling and case of POSIX paths, even on a Windows reader.
    if ntpath.splitdrive(path)[0] or path.startswith("\\\\"):
        return ntpath.normcase(ntpath.normpath(path))
    return posixpath.normpath(path)


V3 = (
    "DROP VIEW review_candidates",
    """CREATE TABLE roots_new(
        id TEXT PRIMARY KEY NOT NULL, path TEXT NOT NULL, last_success TEXT,
        normalized_path TEXT NOT NULL, identity_hint TEXT, created_at TEXT,
        archived_at TEXT, migrated_from TEXT REFERENCES roots_new(id),
        CHECK(migrated_from IS NULL OR migrated_from<>id))""",
    """CREATE UNIQUE INDEX active_path ON roots_new(normalized_path)
        WHERE archived_at IS NULL""",
    """INSERT INTO roots_new(id,path,last_success,normalized_path)
        SELECT id,path,last_success,studio_path(path) FROM roots""",
    "DROP TABLE roots",
    "ALTER TABLE roots_new RENAME TO roots",
    """CREATE TRIGGER fixed_root BEFORE UPDATE OF id,path,normalized_path,identity_hint,migrated_from ON roots
        BEGIN SELECT RAISE(ABORT,'Register a new root instead'); END""",
    """CREATE TABLE root_authorizations(
        id TEXT PRIMARY KEY NOT NULL, root_id TEXT NOT NULL REFERENCES roots,
        permission TEXT NOT NULL DEFAULT 'read' CHECK(permission='read'),
        scope TEXT NOT NULL, granted_at INTEGER NOT NULL, granted_by TEXT NOT NULL,
        reason TEXT NOT NULL, revoked_at INTEGER, revoke_reason TEXT,
        UNIQUE(root_id,id), CHECK(revoked_at IS NULL OR revoked_at>=granted_at))""",
    """CREATE UNIQUE INDEX active_grant ON root_authorizations(root_id)
        WHERE revoked_at IS NULL""",
    """CREATE TRIGGER fixed_grant BEFORE UPDATE ON root_authorizations
        WHEN OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL
        OR NEW.id<>OLD.id OR NEW.root_id<>OLD.root_id OR NEW.scope<>OLD.scope
        OR NEW.granted_by<>OLD.granted_by OR NEW.granted_at<>OLD.granted_at
        OR NEW.reason<>OLD.reason
        BEGIN SELECT RAISE(ABORT,'Grant can only be revoked'); END""",
    """CREATE TABLE runs_new(
        id TEXT PRIMARY KEY NOT NULL, root_id TEXT NOT NULL REFERENCES roots,
        started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0, counts TEXT NOT NULL DEFAULT '{}',
        authorization_id TEXT, scope_snapshot TEXT, scope_hash TEXT, scan_mode TEXT,
        phase TEXT, coverage_complete INTEGER NOT NULL DEFAULT 0 CHECK(coverage_complete IN (0,1)),
        heartbeat_at INTEGER, lease_until INTEGER, worker_id TEXT, generation INTEGER,
        finished_reason TEXT, location_cutoff INTEGER, UNIQUE(root_id,id), UNIQUE(root_id,generation),
        FOREIGN KEY(root_id,authorization_id) REFERENCES root_authorizations(root_id,id),
        CHECK(generation IS NULL OR (generation>0 AND authorization_id IS NOT NULL
            AND scope_snapshot IS NOT NULL AND scope_hash IS NOT NULL
            AND worker_id IS NOT NULL AND lease_until IS NOT NULL)))""",
    """INSERT INTO runs_new(id,root_id,started_at,ended_at,status,progress,counts)
        SELECT id,root_id,started_at,ended_at,status,progress,counts FROM scan_runs""",
    "DROP TABLE scan_runs",
    "ALTER TABLE runs_new RENAME TO scan_runs",
    """CREATE UNIQUE INDEX active_run ON scan_runs(root_id)
        WHERE generation IS NOT NULL AND status='active'""",
    """CREATE TRIGGER frozen_run BEFORE UPDATE OF root_id,authorization_id,scope_snapshot,
        scope_hash,scan_mode,worker_id,generation,started_at ON scan_runs
        BEGIN SELECT RAISE(ABORT,'Frozen task'); END""",
    """CREATE TABLE locations_new(
        id INTEGER PRIMARY KEY, root_id TEXT NOT NULL REFERENCES roots,
        relative_path TEXT NOT NULL, sha256 TEXT NOT NULL REFERENCES blobs,
        valid_from TEXT NOT NULL, valid_until TEXT,
        first_seen_run_id TEXT, last_seen_run_id TEXT, modified_ns INTEGER,
        file_identity_hint TEXT, end_reason TEXT, content_verified INTEGER NOT NULL DEFAULT 0 CHECK(content_verified IN (0,1)), UNIQUE(id,sha256),
        FOREIGN KEY(root_id,first_seen_run_id) REFERENCES scan_runs(root_id,id),
        FOREIGN KEY(root_id,last_seen_run_id) REFERENCES scan_runs(root_id,id),
        CHECK(valid_until IS NULL OR valid_until>=valid_from))""",
    """INSERT INTO locations_new(id,root_id,relative_path,sha256,valid_from,valid_until)
        SELECT id,root_id,relative_path,sha256,valid_from,valid_until FROM locations""",
    "DROP TABLE locations",
    "ALTER TABLE locations_new RENAME TO locations",
    """CREATE UNIQUE INDEX current_location ON locations(root_id,relative_path)
        WHERE valid_until IS NULL""",
    "CREATE INDEX by_content ON locations(sha256)",
    """CREATE VIEW review_candidates AS
        SELECT e.event_path,l.root_id,l.relative_path,l.id AS location_id,l.sha256,
               l.valid_from,l.valid_until,l.content_verified,l.valid_until IS NULL AS is_current
        FROM legacy_reviews e JOIN locations l ON l.sha256=e.sha256 AND
        (l.relative_path=e.filename OR substr(l.relative_path,-length(e.filename)-1)='/'||e.filename)""",
)
