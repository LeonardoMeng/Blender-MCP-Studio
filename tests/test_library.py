import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from blender_mcp_studio import library as store
from blender_mcp_studio.schema import IDENTITY, MIGRATIONS

SHA = "a" * 64


def fixture(db):
    if db.execute("PRAGMA user_version").fetchone()[0] >= 3:
        db.execute(
            "INSERT INTO roots(id,path,normalized_path) VALUES('r','/models','/models'),('s','/backup','/backup')"
        )
    else:
        db.execute("INSERT INTO roots(id,path) VALUES('r','/models'),('s','/backup')")
    db.execute("INSERT INTO blobs VALUES(?,10),(?,20)", (SHA, "b" * 64))
    db.execute(
        """INSERT INTO locations(root_id,relative_path,sha256,valid_from,valid_until)
        VALUES ('r','shoes.glb',?,'2025','2026'),('s','sub/shoes.glb',?,'2025',NULL),
        ('r','shoes.glb',?,'2026',NULL)""",
        (SHA, SHA, "b" * 64),
    )
    db.execute("INSERT INTO assets VALUES('a','Shoes')")
    db.execute(
        "INSERT INTO asset_versions VALUES('v1','a',?,'fixture',NULL),('v2','a',?,'fixture','v1')",
        (SHA, "b" * 64),
    )

    db.execute("INSERT INTO version_sources VALUES('v1',1,?)", (SHA,))


def component(db, kind, locator, version="v1", **kw):
    return store.register_component(
        db, version, kind, locator, {"name": "shoe"}, "1", "fixture", **kw
    )


class LibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "test.db"

    def event(self, name="1-ab.json"):
        filename = "shoes.glb"
        path = self.root / hashlib.sha256(filename.encode()).hexdigest() / SHA / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                dict(
                    file=filename,
                    sha256=SHA,
                    decision="approve",
                    reviewer="Ann",
                    time="2025-01-01T12:00:00.000Z",
                    reason="Fixture",
                )
            )
        )
        return path

    def test_upgrade_interrupt_reopen(self):
        with (
            patch.object(store, "MIGRATIONS", (IDENTITY,)),
            store.library(self.path) as db,
        ):
            fixture(db)
        broken = (IDENTITY, MIGRATIONS[1] + ("INSERT INTO no_table VALUES(1)",))
        with (
            patch.object(store, "MIGRATIONS", broken),
            self.assertRaises(sqlite3.OperationalError),
        ):
            with store.library(self.path):
                pass
        with (
            patch.object(store, "MIGRATIONS", (IDENTITY,)),
            store.library(self.path) as db,
        ):
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIsNone(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name='legacy_reviews'"
                ).fetchone()
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM locations").fetchone()[0], 3
            )
        for _ in range(2):
            with store.library(self.path) as db:
                self.assertEqual(
                    db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS)
                )
                self.assertEqual(
                    db.execute("SELECT count(*) FROM locations").fetchone()[0], 3
                )
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_unrelated_and_future_database_rejected(self):
        db = sqlite3.connect(self.path)
        self.addCleanup(db.close)
        db.execute("CREATE TABLE unrelated(id)")
        for version in (0, 99):
            if version:
                db.execute("PRAGMA user_version=99")
                db.execute(f"PRAGMA application_id={store.APPLICATION_ID}")
            with self.assertRaises(ValueError), store.library(self.path):
                pass
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], version)

    def test_trace_shared_mesh_and_history(self):
        with store.library(self.path) as db, store.transaction(db):
            fixture(db)
            mesh = component(db, "mesh", "0")
            left, right = (component(db, "node", str(i)) for i in (0, 1))
            self.assertNotEqual(left, right)
            self.assertEqual(component(db, "node", "1"), right)
            for node in (left, right):
                db.execute(
                    "INSERT INTO component_links VALUES('v1',?,'mesh',?)", (node, mesh)
                )
        with store.library(self.path) as db:
            r = store.trace_component(db, right)
            self.assertEqual(
                (
                    r["asset_id"],
                    r["version_id"],
                    r["sha256"],
                    r["locator"],
                    r["analyzer_version"],
                ),
                ("a", "v1", SHA, "1", "1"),
            )
            self.assertEqual(r["structure"], {"name": "shoe"})
            self.assertEqual(r["links"], [{"relation": "mesh", "target": mesh}])
            self.assertEqual(
                [x["root"] for x in r["locations"]], ["/models", "/backup"]
            )
            self.assertEqual([x["is_source"] for x in r["locations"]], [1, 0])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO version_sources VALUES('v1',3,?)", (SHA,))
            db.execute("UPDATE locations SET valid_until='2026' WHERE root_id='s'")
            self.assertTrue(
                all(
                    x["valid_until"]
                    for x in store.trace_component(db, right)["locations"]
                )
            )

    def test_explicit_identity_and_relation_scope(self):
        with store.library(self.path) as db, store.transaction(db):
            fixture(db)
            a = component(db, "node", "0")
            logical = store.trace_component(db, a)["component_id"]
            b = component(db, "node", "0", "v2")
            self.assertNotEqual(store.trace_component(db, b)["component_id"], logical)
            with self.assertRaises(ValueError):
                component(db, "node", "1", "v2", component_id=logical)
            c = component(db, "node", "1", "v2", component_id=logical, basis="human")
            self.assertEqual(store.trace_component(db, c)["component_id"], logical)
            for target in (c, "missing"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(
                        "INSERT INTO component_links VALUES('v1',?,'child',?)",
                        (a, target),
                    )

    def test_import_twice_before_paths_known(self):
        path = self.event()
        self.event("2-ab.json")
        with store.library(self.path) as db:
            self.assertEqual(store.import_reviews(db, self.root), 2)
            fixture(db)
        with store.library(self.path) as db:
            self.assertEqual(store.import_reviews(db, self.root), 0)
            row = db.execute("SELECT * FROM legacy_reviews").fetchone()
            self.assertEqual(row["original"], path.read_bytes())
            self.assertEqual(
                tuple(row)[1:7],
                (
                    "shoes.glb",
                    SHA,
                    "Ann",
                    "approve",
                    "Fixture",
                    "2025-01-01T12:00:00.000Z",
                ),
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM review_candidates").fetchone()[0], 4
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM annotations").fetchone()[0], 0
            )
            path.write_text(path.read_text().replace("approve", "reject"))
            with self.assertRaises(ValueError):
                store.import_reviews(db, self.root)
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM legacy_reviews WHERE decision='approve'"
                ).fetchone()[0],
                2,
            )

    def test_invalid_batch_and_transaction_rollback(self):
        self.event()
        bad = self.event("2-ab.json")
        bad.write_text(bad.read_text().replace("shoes", "hands"))
        with store.library(self.path) as db:
            with self.assertRaises(ValueError):
                store.import_reviews(db, self.root)
            self.assertEqual(
                db.execute("SELECT count(*) FROM legacy_reviews").fetchone()[0], 0
            )
            with self.assertRaises(KeyboardInterrupt), store.transaction(db):
                fixture(db)
                raise KeyboardInterrupt
            self.assertEqual(db.execute("SELECT count(*) FROM assets").fetchone()[0], 0)
