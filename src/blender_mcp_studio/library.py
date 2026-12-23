"""Local library storage. No MCP or Blender dependencies."""

import argparse
import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from .core import Review, library_path
from .schema import APPLICATION_ID, MIGRATIONS
from .schema_v3 import normalized


@contextmanager
def transaction(db):
    """Own the transaction, including transactional DDL and version changes."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _backup(db, version):
    # A separate reader sees a consistent committed snapshot while we own the write lock.
    filename = db.execute("PRAGMA database_list").fetchone()[2]
    if not filename:
        return
    target = Path(f"{filename}.v{version}-{uuid.uuid4().hex}.bak")
    target.touch(mode=0o600, exist_ok=False)
    with (
        closing(sqlite3.connect(filename)) as source,
        closing(sqlite3.connect(target)) as copy,
    ):
        source.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Backup failed validation")


def migrate(db):
    if db.in_transaction:
        raise ValueError("Migration requires an idle connection")
    db.create_function("studio_path", 1, normalized)
    # SQLite table replacement requires foreign_keys off before BEGIN.
    db.execute("PRAGMA foreign_keys=OFF")
    try:
        with transaction(db):
            _upgrade(db)
    finally:
        db.execute("PRAGMA foreign_keys=ON")
        db.create_function("studio_path", 1, None)


def _upgrade(db):
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (
        not app
        and not version
        and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
    ):
        db.execute(f"PRAGMA application_id={APPLICATION_ID}")
    elif app != APPLICATION_ID or not 1 <= version <= len(MIGRATIONS):
        raise ValueError("Not a supported Studio database")
    if version == len(MIGRATIONS):
        return
    if version:
        _backup(db, version)
    if version == 2:
        conflicts = db.execute("""SELECT group_concat(id) FROM roots
                GROUP BY studio_path(path) HAVING count(*)>1""").fetchall()
        if conflicts:
            raise ValueError(
                f"Conflicting normalized root IDs: {[r[0] for r in conflicts]}"
            )
    for number, migration in enumerate(MIGRATIONS[version:], version + 1):
        for statement in migration:
            db.execute(statement)
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Migration left invalid references")
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("Migration failed integrity check")
    db.execute(f"PRAGMA user_version={len(MIGRATIONS)}")


@contextmanager
def library(path=None):
    path = Path(path) if path is not None else library_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        migrate(db)
        yield db
    finally:
        db.close()


def register_component(
    db,
    version_id,
    kind,
    locator,
    structure,
    analyzer_version,
    evidence,
    *,
    component_id=None,
    basis="new",
):
    """Call inside the caller's asset transaction. Never match different versions by name."""
    if not db.in_transaction:
        raise RuntimeError("Component registration requires a transaction")
    if (component_id is None) != (basis == "new"):
        raise ValueError(
            "Reusing an identity requires a stable ID or human confirmation"
        )
    existing = db.execute(
        "SELECT id,component_id FROM component_records WHERE version_id=? AND kind=? AND locator=?",
        (version_id, kind, locator),
    ).fetchone()
    if existing:
        if component_id is not None and existing["component_id"] != component_id:
            raise ValueError("Conflicting component identity")
        return existing["id"]
    version = db.execute(
        "SELECT asset_id FROM asset_versions WHERE id=?", (version_id,)
    ).fetchone()
    if version is None:
        raise ValueError("Unknown asset version")
    asset_id = version["asset_id"]
    if component_id is None:
        component_id = uuid.uuid4().hex
        db.execute(
            "INSERT INTO components(id,asset_id,kind) VALUES(?,?,?)",
            (component_id, asset_id, kind),
        )
    record = uuid.uuid4().hex
    db.execute(
        """INSERT INTO component_records
        (id,asset_id,version_id,component_id,kind,locator,structure,analyzer_version,evidence,identity_basis)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            record,
            asset_id,
            version_id,
            component_id,
            kind,
            locator,
            json.dumps(structure, allow_nan=False),
            analyzer_version,
            evidence,
            basis,
        ),
    )
    return record


def trace_component(db, record_id):
    row = db.execute(
        """SELECT c.*,v.sha256,v.source,b.bytes
        FROM component_records c JOIN asset_versions v ON c.version_id=v.id
        JOIN blobs b ON b.sha256=v.sha256 WHERE c.id=?""",
        (record_id,),
    ).fetchone()
    if not row:
        raise ValueError("Unknown component record")
    result = dict(row)
    result["structure"] = json.loads(row["structure"])
    result["locations"] = [
        dict(r)
        for r in db.execute(
            """SELECT l.id,l.root_id,r.path AS root,s.location_id IS NOT NULL AS is_source,
        l.relative_path,l.valid_from,l.valid_until FROM locations l JOIN roots r ON l.root_id=r.id
        LEFT JOIN version_sources s ON s.location_id=l.id AND s.version_id=?
        WHERE l.sha256=? ORDER BY l.id""",
            (row["version_id"], row["sha256"]),
        )
    ]
    result["links"] = [
        dict(r)
        for r in db.execute(
            "SELECT relation,target FROM component_links WHERE origin=? ORDER BY relation,target",
            (record_id,),
        )
    ]
    return result


def _entries(root, pattern):
    for path in root.iterdir():
        if re.fullmatch(pattern, path.name):
            if (
                path.is_symlink()
                or getattr(path.lstat(), "st_file_attributes", 0) & 0x400
            ):
                raise ValueError("Linked review entry")
            yield path


def import_reviews(db, root):
    """Import immutable P0 events without assigning approvals to new asset versions."""
    digest_pattern = r"[a-f0-9]{64}"
    added = 0
    with transaction(db):
        for names in _entries(root, digest_pattern):
            for content in _entries(names, digest_pattern):
                for path in _entries(content, r"[0-9]+-[a-f0-9-]+\.json"):
                    if not path.is_file() or path.stat().st_size > 65536:
                        raise ValueError("Invalid review file")
                    raw = path.read_bytes()
                    review = Review.model_validate_json(raw)
                    datetime.fromisoformat(review.time)
                    if (
                        not re.fullmatch(
                            r"[^/\\:\x00-\x1f]{1,236}\.[gG][lL][bB]", review.file
                        )
                        or hashlib.sha256(review.file.encode()).hexdigest()
                        != names.name
                        or review.sha256 != content.name
                    ):
                        raise ValueError("Mismatched review scope")
                    key = path.relative_to(root).as_posix()
                    old = db.execute(
                        "SELECT original FROM legacy_reviews WHERE event_path=?", (key,)
                    ).fetchone()
                    if old:
                        if old[0] != raw:
                            raise ValueError("Existing review has changed")
                        continue
                    db.execute(
                        """INSERT INTO legacy_reviews
                        (event_path,filename,sha256,reviewer,decision,reason,reviewed_at,original)
                        VALUES(?,?,?,?,?,?,?,?)""",
                        (
                            key,
                            review.file,
                            review.sha256,
                            review.reviewer,
                            review.decision,
                            review.reason,
                            review.time,
                            raw,
                        ),
                    )
                    added += 1
    return added


def main():
    parser = argparse.ArgumentParser(
        description="Initialize Studio storage or import legacy reviews"
    )
    parser.add_argument("--db", type=Path)
    parser.add_argument("--import-reviews", type=Path, metavar="P0_LEDGER")
    args = parser.parse_args()
    try:
        with library(args.db) as db:
            added = (
                import_reviews(db, args.import_reviews) if args.import_reviews else 0
            )
            print(
                json.dumps(
                    dict(
                        schema=len(MIGRATIONS),
                        imported=added,
                        unassigned=db.execute(
                            "SELECT count(*) FROM legacy_reviews"
                        ).fetchone()[0],
                    )
                )
            )
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
