"""Content reports, attempts and explicit version/source associations."""

V5 = (
    """CREATE TABLE analysis_results(
        id TEXT PRIMARY KEY NOT NULL, sha256 TEXT NOT NULL REFERENCES blobs,
        analyzer TEXT NOT NULL, config_hash TEXT NOT NULL,
        quality TEXT NOT NULL CHECK(quality IN ('valid','unknown','unsupported','invalid','skipped')),
        report TEXT NOT NULL, published_at TEXT NOT NULL,
        UNIQUE(id,sha256,analyzer,config_hash), UNIQUE(id,sha256))""",
    """CREATE UNIQUE INDEX complete_analysis ON analysis_results(sha256,analyzer,config_hash)
        WHERE quality='valid'""",
    """CREATE TABLE analysis_runs(
        id TEXT PRIMARY KEY NOT NULL REFERENCES scan_runs,
        relative_path TEXT NOT NULL, analyzer TEXT NOT NULL, config TEXT NOT NULL,
        config_hash TEXT NOT NULL, location_id INTEGER, sha256 TEXT, result_id TEXT,
        reused INTEGER NOT NULL DEFAULT 0 CHECK(reused IN (0,1)),
        CHECK((location_id IS NULL)=(sha256 IS NULL)),
        CHECK(result_id IS NULL OR sha256 IS NOT NULL),
        FOREIGN KEY(location_id,sha256) REFERENCES locations(id,sha256),
        FOREIGN KEY(result_id,sha256,analyzer,config_hash)
            REFERENCES analysis_results(id,sha256,analyzer,config_hash))""",
    "CREATE INDEX runs_by_result ON analysis_runs(result_id)",
    """CREATE VIEW analysis_history AS SELECT a.*,s.root_id,s.started_at,s.ended_at,
        s.status,s.finished_reason,s.counts,r.quality FROM analysis_runs a JOIN scan_runs s ON s.id=a.id
        LEFT JOIN analysis_results r ON a.result_id=r.id""",
    """CREATE TABLE analysis_components(
        result_id TEXT NOT NULL REFERENCES analysis_results, source_id TEXT NOT NULL,
        kind TEXT NOT NULL, locator TEXT NOT NULL, ordinal INTEGER NOT NULL CHECK(ordinal>=0),
        PRIMARY KEY(result_id,source_id), UNIQUE(result_id,kind,locator))""",
    """CREATE TABLE analysis_bindings(
        version_id TEXT NOT NULL, result_id TEXT NOT NULL, sha256 TEXT NOT NULL,
        location_id INTEGER NOT NULL, operator TEXT NOT NULL, reason TEXT NOT NULL,
        bound_at TEXT NOT NULL, PRIMARY KEY(version_id,result_id,location_id),
        FOREIGN KEY(version_id,sha256) REFERENCES asset_versions(id,sha256),
        FOREIGN KEY(result_id,sha256) REFERENCES analysis_results(id,sha256),
        FOREIGN KEY(version_id,location_id) REFERENCES version_sources(version_id,location_id))""",
    "CREATE INDEX bindings_by_result ON analysis_bindings(result_id)",
    """CREATE VIEW component_evidence AS SELECT DISTINCT c.id record_id,c.version_id,
        b.result_id,a.source_id,a.ordinal FROM component_records c
        JOIN analysis_bindings b ON b.version_id=c.version_id
        JOIN analysis_components a ON a.result_id=b.result_id AND a.kind=c.kind AND a.locator=c.locator""",
)
