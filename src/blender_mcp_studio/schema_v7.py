"""Human part marks on one observed component or on material regions of its mesh."""

V7 = (
    """CREATE TABLE part_marks(
        id TEXT PRIMARY KEY NOT NULL,
        snapshot TEXT REFERENCES scene_snapshots, run TEXT REFERENCES analysis_runs(id),
        subject TEXT NOT NULL, terms TEXT NOT NULL, regions TEXT NOT NULL DEFAULT '[]',
        author TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL,
        revoked TEXT, revoked_by TEXT, revoke_reason TEXT,
        CHECK((snapshot IS NULL)<>(run IS NULL)),
        CHECK(length(trim(author))>0 AND length(trim(reason))>0),
        CHECK((revoked IS NULL)=(revoked_by IS NULL)
          AND (revoked IS NULL)=(revoke_reason IS NULL)))""",
    "CREATE INDEX marks_by_snapshot ON part_marks(snapshot)",
    "CREATE INDEX marks_by_run ON part_marks(run)",
    """CREATE TRIGGER fixed_mark BEFORE UPDATE ON part_marks
        WHEN OLD.revoked IS NOT NULL OR NEW.revoked IS NULL
        OR NEW.id<>OLD.id OR NEW.snapshot IS NOT OLD.snapshot OR NEW.run IS NOT OLD.run
        OR NEW.subject<>OLD.subject OR NEW.terms<>OLD.terms OR NEW.regions<>OLD.regions
        OR NEW.author<>OLD.author OR NEW.reason<>OLD.reason OR NEW.created<>OLD.created
        BEGIN SELECT RAISE(ABORT,'Mark can only be revoked'); END""",
    """CREATE TRIGGER kept_mark BEFORE DELETE ON part_marks
        BEGIN SELECT RAISE(ABORT,'Mark can only be revoked'); END""",
)
