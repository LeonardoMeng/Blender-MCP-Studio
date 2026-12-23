"""Scene observations have their own identity, even without a source file."""

V6 = (
    """CREATE TABLE capture_sessions(
        id TEXT PRIMARY KEY NOT NULL, upstream TEXT, blender TEXT,
        route TEXT NOT NULL CHECK(route IN ('active','offline')),
        UNIQUE(id,route))""",
    """CREATE TABLE scene_snapshots(
        id TEXT PRIMARY KEY NOT NULL, session TEXT NOT NULL, route TEXT NOT NULL,
        captured TEXT NOT NULL, scene TEXT, layer TEXT, frame INTEGER, subframe REAL,
        level TEXT NOT NULL, coverage TEXT NOT NULL,
        save_state TEXT NOT NULL CHECK(save_state IN ('disk','unsaved','dirty','saved','unknown')),
        source_path TEXT, source_sha256 TEXT REFERENCES blobs(sha256),
        baseline TEXT REFERENCES scene_snapshots(id), collector TEXT NOT NULL,
        settings TEXT NOT NULL, cache_key TEXT, report TEXT NOT NULL,
        FOREIGN KEY(session,route) REFERENCES capture_sessions(id,route),
        CHECK((route='offline' AND source_path IS NOT NULL AND source_sha256 IS NOT NULL AND save_state='disk')
           OR (route='active' AND source_path IS NULL AND source_sha256 IS NULL AND save_state<>'disk' AND cache_key IS NULL)),
        CHECK(baseline IS NULL OR (save_state IN ('dirty','saved') AND baseline<>id)))""",
    """CREATE TRIGGER snapshot_baseline BEFORE INSERT ON scene_snapshots
        WHEN NEW.baseline IS NOT NULL AND NOT EXISTS(
        SELECT 1 FROM scene_snapshots WHERE id=NEW.baseline AND route='offline')
        BEGIN SELECT RAISE(ABORT,'Invalid disk baseline'); END""",
    "CREATE INDEX snapshots_by_scene ON scene_snapshots(scene,captured)",
    "CREATE INDEX snapshots_by_key ON scene_snapshots(cache_key,captured)",
    """CREATE TABLE dependency_records(
        snapshot TEXT NOT NULL REFERENCES scene_snapshots, resource TEXT NOT NULL,
        kind TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT NOT NULL,
        PRIMARY KEY(snapshot,resource))""",
    """CREATE TABLE derivation_links(
        snapshot TEXT NOT NULL REFERENCES scene_snapshots,
        run TEXT NOT NULL REFERENCES analysis_runs(id), operator TEXT NOT NULL,
        reason TEXT NOT NULL, settings TEXT NOT NULL, confirmed TEXT NOT NULL,
        PRIMARY KEY(snapshot,run),
        CHECK(length(trim(operator))>0 AND length(trim(reason))>0))""",
    "CREATE INDEX derived_by_run ON derivation_links(run)",
    """CREATE VIEW analysis_inputs AS
        SELECT 'glb' kind,id observation,sha256 file_sha256,NULL snapshot FROM analysis_runs WHERE sha256 IS NOT NULL
        UNION ALL SELECT 'scene',id,NULL,id FROM scene_snapshots""",
)
