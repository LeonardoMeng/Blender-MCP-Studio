from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from blender_mcp_studio import library as store
from blender_mcp_studio.ledger import Ledger, Scope
from blender_mcp_studio.schema import MIGRATIONS
from test_library import fixture, component, SHA


class Temp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "studio.db"


class Upgrade(Temp):
    def setUp(self):
        super().setUp()
        with (
            patch.object(store, "MIGRATIONS", MIGRATIONS[:2]),
            store.library(self.path) as db,
        ):
            fixture(db)
            with store.transaction(db):
                self.record = component(db, "mesh", "0")
            db.execute(
                "INSERT INTO scan_runs(id,root_id,started_at,status) VALUES('old','r','2025','active')"
            )
            db.execute(
                "INSERT INTO scan_errors(run_id,stage,reason,retry_status) VALUES('old','read','io','pending')"
            )
            db.execute(
                "INSERT INTO legacy_reviews VALUES('event','shoes.glb',?,'reviewer','revise','notes','2025',?)",
                (SHA, b"original"),
            )
            self.before = self.snapshot(db)

    def snapshot(self, db):
        return [
            list(
                map(
                    tuple,
                    db.execute(
                        "SELECT " + fields + " FROM " + table + " ORDER BY rowid"
                    ),
                )
            )
            for table, fields in [
                ("roots", "id,path,last_success"),
                ("locations", "id,root_id,relative_path,sha256,valid_from,valid_until"),
                ("scan_runs", "id,root_id,started_at,status"),
                *(
                    (t, "*")
                    for t in (
                        "scan_errors",
                        "assets",
                        "asset_versions",
                        "version_sources",
                        "blobs",
                        "components",
                        "component_records",
                        "legacy_reviews",
                    )
                ),
            ]
        ]

    def test_m1_m2_rebuild_and_restore_m5(self):
        def schema(db):
            return list(
                map(
                    tuple,
                    db.execute(
                        "SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name"
                    ),
                )
            )

        with (
            store.library(self.path.with_name("fresh")) as fresh,
            store.library(self.path) as db,
        ):
            self.assertEqual(schema(fresh), schema(db))
            self.assertEqual(self.snapshot(db), self.before)
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(
                db.execute("SELECT count(*) FROM root_authorizations").fetchone()[0], 0
            )
            self.assertIsNone(
                db.execute("SELECT generation FROM scan_runs").fetchone()[0]
            )
            self.assertEqual(store.trace_component(db, self.record)["sha256"], SHA)
        with store.library(self.path) as db:
            self.assertEqual(
                db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS)
            )
        (backup,) = self.path.parent.glob("*.bak")
        restored = self.path.with_name("restore.db")
        shutil.copyfile(backup, restored)
        with (
            patch.object(store, "MIGRATIONS", MIGRATIONS[:2]),
            store.library(restored) as db,
        ):
            self.assertEqual(self.snapshot(db), self.before)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)

    def test_m3_normalization_conflict(self):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("INSERT INTO roots(id,path) VALUES('duplicate','/models/./')")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                store.migrate(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM roots").fetchone()[0], 3)

    def test_m4_faults(self):
        for prefix in (
            "DROP TABLE roots",
            "INSERT INTO locations_new",
            f"PRAGMA user_version={len(MIGRATIONS)}",
        ):
            with (
                self.subTest(prefix=prefix),
                closing(sqlite3.connect(self.path, isolation_level=None)) as db,
            ):

                def reject(action, arg, value, *_):
                    if (
                        prefix == "DROP TABLE roots"
                        and action == sqlite3.SQLITE_DROP_TABLE
                        and arg == "roots"
                        or prefix.startswith("INSERT")
                        and action == sqlite3.SQLITE_INSERT
                        and arg == "locations_new"
                        or prefix.startswith("PRAGMA")
                        and action == sqlite3.SQLITE_PRAGMA
                        and arg == "user_version"
                        and value == str(len(MIGRATIONS))
                    ):
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK

                db.set_authorizer(reject)
                with self.assertRaises(sqlite3.DatabaseError):
                    store.migrate(db)
                db.set_authorizer(None)
                self.assertEqual(db.execute("pragma user_version").fetchone()[0], 2)
                self.assertEqual(self.snapshot(db), self.before)
                self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)


class Rules(Temp):
    def setUp(self):
        super().setUp()
        self.db = self.enterContext(store.library(self.path))
        self.now = 1700000000
        self.l = Ledger(self.db, lambda: self.now)
        self.r = self.l.register("/models", "drive")
        self.g = self.l.grant(self.r, "human", "test")
        self.t = self.claim()
        self.l.observe(self.t, "a.glb", SHA, 10)

    def claim(self):
        return self.l.claim(self.r, self.g, "worker", hint="drive")[1]

    def scalar(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def count_current(self, n):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM locations WHERE valid_until IS NULL"), n
        )

    def test_r1_01_move(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE roots SET path='/new'")
        self.l.revoke(self.r, "move", archive=True)
        new = self.l.register("/new", previous=self.r)
        with self.assertRaises(PermissionError):
            self.l.check_access(new, self.g, "drive")
        self.assertEqual(
            self.scalar(
                "SELECT path FROM roots JOIN locations ON roots.id=locations.root_id"
            ),
            "/models",
        )

    def test_r1_02_device(self):
        with self.assertRaises(PermissionError):
            self.l.check_access(self.r, self.g, "other")
        with self.assertRaises(sqlite3.IntegrityError):
            self.l.register("/models/")
        self.l.revoke(self.r, "new device", archive=True)
        self.assertNotEqual(self.l.register("/models", "other"), self.r)

    def test_r1_03_revoke(self):
        self.l.revoke(self.r, "stop")
        self.g = self.l.grant(self.r, "human", "again")
        self.assertIsNotNone(self.claim())
        self.reject_stale()

    def reject_stale(self):
        with self.assertRaises(PermissionError):
            self.l.renew(self.t)
        with self.assertRaises(PermissionError):
            self.l.observe(self.t, "b.glb", SHA, 10)
        with self.assertRaises(PermissionError):
            self.l.finish(self.t, "completed", coverage_complete=True)
        self.count_current(1)

    def test_r1_04_offline(self):
        self.l.finish(self.t, "offline")
        with self.assertRaises(PermissionError):
            self.l.check_access(self.r, self.g, None)
        self.assertIsNotNone(self.claim())
        self.count_current(1)

    def test_r2_01_duplicate(self):
        self.l.observe(self.t, "other.glb", SHA, 10)
        self.count_current(2)
        self.assertEqual(self.scalar("SELECT count(*) FROM blobs"), 1)

    def test_r2_02_replace(self):
        self.l.observe(self.t, "a.glb", "b" * 64, 20)
        self.assertEqual(self.scalar("SELECT count(*) FROM asset_versions"), 0)
        self.assertEqual(
            self.scalar("SELECT end_reason FROM locations WHERE id=1"), "replaced"
        )

    def test_r2_03_restore(self):
        self.db.execute(
            "INSERT INTO legacy_reviews VALUES('a','a.glb',?,'A','approve','x','2025',?)",
            (SHA, b"x"),
        )
        self.l.observe(self.t, "a.glb", "b" * 64, 20)
        self.l.observe(self.t, "a.glb", SHA, 10)
        self.assertEqual(
            list(
                map(
                    tuple,
                    self.db.execute(
                        "SELECT location_id,is_current FROM review_candidates ORDER BY location_id"
                    ),
                )
            ),
            [(1, 0), (3, 1)],
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM annotations"), 0)

    def test_r2_04_sources(self):
        db = self.db
        root = self.l.register("/second")
        grant = self.l.grant(root, "test", "second")
        self.l.observe(self.l.claim(root, grant, "worker")[1], "a.glb", SHA, 10)
        for i in (1, 2):
            db.execute("INSERT INTO assets VALUES(?,?)", (str(i), "test"))
            db.execute(
                "INSERT INTO asset_versions VALUES(?,?,?,?,NULL)",
                (str(i), str(i), SHA, str(i)),
            )
            db.execute("INSERT INTO version_sources VALUES(?,?,?)", (str(i), i, SHA))
        db.execute(
            "INSERT INTO annotations(version_id,kind,value,source,author,reason,created_at) VALUES('1','license','private','x','a','x','2025')"
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM annotations WHERE version_id='2'"), 0
        )

    def test_r2_05_errors(self):
        self.l.finish(self.t, "completed", coverage_complete=True)
        t = self.claim()
        self.l.observe(t, "a.glb", error="read error")
        self.l.observe(t, "bad.glb", SHA, 10, error="parse error")
        self.assertEqual(self.l.finish(t, "completed", coverage_complete=True), 0)
        self.count_current(2)
        self.assertEqual(
            self.scalar("SELECT content_verified FROM locations WHERE id=1"), 0
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM scan_errors"), 2)

    def test_r3_01_cancel(self):
        self.l.finish(self.t, "completed", coverage_complete=True)
        self.l.finish(self.claim(), "cancelled")
        self.count_current(1)

    def test_r3_02_crash(self):
        with closing(sqlite3.connect(self.path)) as other:
            other.execute("UPDATE locations SET valid_until='2099'")
        self.now += 61
        self.assertIsNotNone(self.claim())
        self.count_current(1)

    def test_r3_03_concurrent(self):
        self.l.finish(self.t, "cancelled")
        barrier = threading.Barrier(2)

        def compete(worker):
            with store.library(self.path) as db:
                barrier.wait(timeout=5)
                return Ledger(db, lambda: self.now).claim(
                    self.r, self.g, worker, hint="drive"
                )

        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(compete, ("first", "second"))
        self.assertEqual(a[0], b[0])
        self.assertEqual(sum(x is not None for x in (a[1], b[1])), 1)

    def test_scope_and_lease(self):
        with self.assertRaises(RuntimeError):
            self.l.claim(
                self.r, self.g, "other", hint="drive", scope=Scope(recursive=False)
            )
        with self.assertRaises(PermissionError):
            self.l.claim(
                self.r,
                self.g,
                "other",
                hint="drive",
                scope=Scope(extensions=(".blend",)),
            )
        self.now += 50
        self.l.renew(self.t)
        self.now += 20
        self.assertIsNone(self.claim())
        with self.assertRaises(ValueError):
            self.l.observe(self.t, "../a.glb", SHA, 10)

    def test_newer_observation_survives(self):
        self.l.finish(self.t, "cancelled")
        t = self.claim()
        self.db.execute(
            "INSERT INTO locations(root_id,relative_path,sha256,valid_from) VALUES(?, 'late.glb',?, '2023')",
            (self.r, SHA),
        )
        self.assertEqual(self.l.finish(t, "completed", coverage_complete=True), 1)
        self.count_current(1)
        self.assertEqual(
            self.scalar(
                "SELECT relative_path FROM locations WHERE valid_until IS NULL"
            ),
            "late.glb",
        )

    def test_r3_04_expired(self):
        self.now += 61
        self.assertGreater(self.claim().generation, self.t.generation)
        self.reject_stale()

    def test_r3_05_frozen_and_positive(self):
        for name in ("skip/b.glb", "keep.glb"):
            self.l.observe(self.t, name, SHA, 10)
        self.l.revoke(self.r, "change")
        excluded = ["skip"]
        self.g = self.l.grant(self.r, "human", "filter", Scope(exclude=excluded))
        t = self.claim()
        excluded.clear()
        with self.assertRaises(PermissionError):
            self.l.observe(t, "skip/b.glb", SHA, 10)
        self.l.observe(t, "keep.glb", SHA, 10)
        self.assertEqual(self.l.finish(t, "completed", coverage_complete=True), 1)
        self.count_current(2)
        self.assertEqual(
            self.scalar(
                "SELECT relative_path FROM locations WHERE end_reason='missing'"
            ),
            "a.glb",
        )
        with self.assertRaises(PermissionError):
            self.l.finish(t, "completed", coverage_complete=True)

    def test_r3_06_partial(self):
        self.l.finish(self.t, "completed", coverage_complete=True)
        t = self.claim()
        with self.assertRaises(ValueError):
            self.l.finish(t, "partial", coverage_complete=True)
        self.l.finish(t, "partial")
        self.count_current(1)

    def test_r3_07_repeat(self):
        for _ in range(2):
            self.l.finish(self.t, "completed", coverage_complete=True)
            self.t = self.claim()
            self.l.observe(self.t, "a.glb", SHA, 10)
        self.assertEqual(self.scalar("SELECT count(*) FROM locations"), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM component_records"), 0)
