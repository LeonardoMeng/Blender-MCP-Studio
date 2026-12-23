"""Append-only migrations. Each entry is a sequence of individual SQL statements."""

from .schema_v3 import V3
from .schema_v5 import V5
from .schema_v6 import V6
from .schema_v7 import V7

APPLICATION_ID = 0x424D5354  # BMST

IDENTITY = (
    """CREATE TABLE roots(
        id TEXT PRIMARY KEY NOT NULL, path TEXT UNIQUE NOT NULL,
        last_success TEXT)""",
    """CREATE TABLE blobs(
        sha256 TEXT PRIMARY KEY NOT NULL CHECK(length(sha256)=64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        bytes INTEGER NOT NULL CHECK(bytes>=0))""",
    """CREATE TABLE locations(
        id INTEGER PRIMARY KEY, root_id TEXT NOT NULL REFERENCES roots,
        relative_path TEXT NOT NULL, sha256 TEXT NOT NULL REFERENCES blobs,
        valid_from TEXT NOT NULL, valid_until TEXT, UNIQUE(id,sha256),
        CHECK(valid_until IS NULL OR valid_until>=valid_from))""",
    """CREATE UNIQUE INDEX current_location ON locations(root_id,relative_path)
        WHERE valid_until IS NULL""",
    "CREATE INDEX by_content ON locations(sha256)",
    "CREATE TABLE assets(id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL)",
    """CREATE TABLE asset_versions(
        id TEXT PRIMARY KEY NOT NULL, asset_id TEXT NOT NULL REFERENCES assets,
        sha256 TEXT NOT NULL REFERENCES blobs, source TEXT NOT NULL,
        previous_id TEXT, UNIQUE(asset_id,id), UNIQUE(id,sha256),
        FOREIGN KEY(asset_id,previous_id) REFERENCES asset_versions(asset_id,id),
        CHECK(previous_id IS NULL OR previous_id<>id))""",
    """CREATE TABLE version_sources(
        version_id TEXT NOT NULL, location_id INTEGER NOT NULL, sha256 TEXT NOT NULL,
        PRIMARY KEY(version_id,location_id),
        FOREIGN KEY(version_id,sha256) REFERENCES asset_versions(id,sha256),
        FOREIGN KEY(location_id,sha256) REFERENCES locations(id,sha256))""",
    """CREATE TABLE components(
        id TEXT PRIMARY KEY NOT NULL, asset_id TEXT NOT NULL REFERENCES assets,
        kind TEXT NOT NULL, UNIQUE(asset_id,id,kind))""",
    """CREATE TABLE component_records(
        id TEXT PRIMARY KEY NOT NULL, asset_id TEXT NOT NULL,
        version_id TEXT NOT NULL, component_id TEXT NOT NULL,
        kind TEXT NOT NULL, locator TEXT NOT NULL CHECK(length(locator)>0),
        structure TEXT NOT NULL, analyzer_version TEXT NOT NULL,
        evidence TEXT NOT NULL CHECK(length(trim(evidence))>0),
        identity_basis TEXT NOT NULL CHECK(identity_basis IN ('new','stable_id','human')),
        UNIQUE(version_id,kind,locator), UNIQUE(component_id,version_id),
        UNIQUE(version_id,id),
        FOREIGN KEY(asset_id,version_id) REFERENCES asset_versions(asset_id,id),
        FOREIGN KEY(asset_id,component_id,kind) REFERENCES components(asset_id,id,kind))""",
    """CREATE TABLE component_links(
        version_id TEXT NOT NULL, origin TEXT NOT NULL, relation TEXT NOT NULL,
        target TEXT NOT NULL, PRIMARY KEY(origin,relation,target),
        FOREIGN KEY(version_id,origin) REFERENCES component_records(version_id,id),
        FOREIGN KEY(version_id,target) REFERENCES component_records(version_id,id))""",
)

HISTORY = (
    """CREATE TABLE legacy_reviews(
        event_path TEXT PRIMARY KEY NOT NULL, filename TEXT NOT NULL,
        sha256 TEXT NOT NULL, reviewer TEXT NOT NULL, decision TEXT NOT NULL
        CHECK(decision IN ('approve','reject','revise')), reason TEXT NOT NULL,
        reviewed_at TEXT NOT NULL, original BLOB NOT NULL)""",
    """CREATE VIEW review_candidates AS
        SELECT DISTINCT e.event_path,l.root_id,l.relative_path FROM legacy_reviews e
        JOIN locations l ON l.sha256=e.sha256 AND
        (l.relative_path=e.filename OR
         substr(l.relative_path,-length(e.filename)-1)='/'||e.filename)""",
    """CREATE TABLE observations(
        id INTEGER PRIMARY KEY, version_id TEXT NOT NULL REFERENCES asset_versions,
        record_id TEXT, kind TEXT NOT NULL CHECK(kind IN ('measurement','inference')),
        field TEXT NOT NULL, value TEXT, unit TEXT, method TEXT NOT NULL,
        analyzer_version TEXT NOT NULL, evidence TEXT NOT NULL,
        confidence REAL CHECK(confidence BETWEEN 0 AND 1), uncertainty TEXT,
        FOREIGN KEY(version_id,record_id) REFERENCES component_records(version_id,id))""",
    """CREATE TABLE annotations(
        id INTEGER PRIMARY KEY, version_id TEXT NOT NULL REFERENCES asset_versions,
        record_id TEXT, kind TEXT NOT NULL CHECK(kind IN ('class','tag','license','review','identity')),
        value TEXT NOT NULL, source TEXT NOT NULL, author TEXT NOT NULL,
        reason TEXT NOT NULL, created_at TEXT NOT NULL,
        FOREIGN KEY(version_id,record_id) REFERENCES component_records(version_id,id))""",
    """CREATE TABLE scan_runs(
        id TEXT PRIMARY KEY NOT NULL, root_id TEXT NOT NULL REFERENCES roots,
        started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
        progress INTEGER NOT NULL DEFAULT 0, counts TEXT NOT NULL DEFAULT '{}')""",
    """CREATE TABLE scan_errors(
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES scan_runs,
        relative_path TEXT, stage TEXT NOT NULL, reason TEXT NOT NULL,
        retry_status TEXT NOT NULL)""",
)

SCAN = (
    """CREATE TABLE inspections(
        sha256 TEXT NOT NULL REFERENCES blobs, analyzer TEXT NOT NULL,
        summary TEXT, error TEXT, PRIMARY KEY(sha256,analyzer),
        CHECK((summary IS NULL) <> (error IS NULL)))""",
    """CREATE TABLE inspection_claims(
        sha256 TEXT NOT NULL, analyzer TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES scan_runs,
        PRIMARY KEY(sha256,analyzer))""",
    """CREATE TRIGGER release_inspection AFTER UPDATE OF status ON scan_runs
        WHEN OLD.status='active' AND NEW.status<>'active'
        BEGIN DELETE FROM inspection_claims WHERE run_id=NEW.id; END""",
    "CREATE INDEX errors_by_run ON scan_errors(run_id)",
)

MIGRATIONS = (IDENTITY, HISTORY, V3, SCAN, V5, V6, V7)
