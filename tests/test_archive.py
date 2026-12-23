from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from blender_mcp_studio import archive as a, library as store
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.scanner import Scan, add
from test_scene_graph import shoes
from test_geometry import cube
from test_animations import mixed
from test_preflight import glb


class Archive(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.base / "library.db"
        self.db = self.enterContext(store.library(self.path))
        self.ledger = Ledger(self.db)
        self.folder = self.base / "models"
        self.folder.mkdir()
        self.root = add(self.ledger, self.folder, "tester")
        self.file = self.folder / "角色.glb"
        self.file.write_bytes(shoes())

    def analyze(self, **kwargs):
        return a.analyze_file(self.ledger, self.root, self.file.name, **kwargs)

    def bind(self, item, asset="a", version="v", **kwargs):
        return a.bind(
            self.db,
            item["id"],
            asset,
            version,
            "tester",
            "confirmed fixture",
            name=asset,
            **kwargs,
        )

    def count(self, table):
        return self.db.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def annotate(self, version, record):
        self.db.execute(
            """INSERT INTO annotations(version_id,record_id,kind,value,source,author,reason,created_at)
            VALUES(?,?,'review','approve','manual','tester','approved','2026')""",
            (version, record),
        )

    def test_c17_reopen(self):
        self.file.write_bytes(mixed())
        first = self.analyze()
        self.assertEqual(self.count("assets"), 0)
        self.assertEqual(first["quality"], "valid")
        with (
            store.library(self.path) as db,
            patch.object(a.analysis, "analyze", side_effect=AssertionError),
        ):
            second = a.analyze_file(Ledger(db), self.root, self.file.name)
            self.assertEqual(second["result_id"], first["result_id"])
            self.assertEqual(second["reused"], 1)
            facts = a.report(db, second["id"])["report"]["facts"]
            self.assertTrue(
                {"rig", "materials", "geometry", "animations", "graph"} <= facts.keys()
            )
        self.bind(first)
        tables = (
            "components",
            "component_records",
            "component_links",
            "observations",
            "analysis_results",
            "analysis_components",
            "analysis_bindings",
        )
        before = [self.count(t) for t in tables]
        self.bind(second)
        self.assertEqual(before, [self.count(t) for t in tables])
        self.assertTrue(all(before))
        self.assertEqual(self.count("locations"), 1)
        self.assertEqual(self.count("analysis_runs"), 2)

    def test_c18_upgrade(self):
        old = self.analyze()
        records = self.bind(old)["records"]
        record = next(iter(records.values()))
        self.annotate("v", record)
        with patch.object(a, "REVISION", "next"):
            new = self.analyze()
            self.assertEqual(self.bind(new)["records"], records)
        self.assertNotEqual(old["result_id"], new["result_id"])
        self.assertEqual(len(a.trace(self.db, record)["evidence_reports"]), 2)
        self.assertEqual(self.count("observations"), 2)
        self.assertEqual(self.count("annotations WHERE value='approve'"), 1)
        self.assertEqual(a.report(self.db, old["id"])["analyzer"], old["analyzer"])
        third = self.analyze(limits=a.analysis.Limits(depth=42))
        self.assertNotEqual(third["config_hash"], old["config_hash"])
        self.assertEqual(self.count("analysis_results"), 3)

    def test_c19_rollback(self):
        old = self.analyze()
        self.file.write_bytes(cube())
        self.db.execute(
            """CREATE TRIGGER inject BEFORE INSERT ON analysis_components
            BEGIN SELECT RAISE(ABORT,'injected'); END"""
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.analyze()
        self.assertEqual(self.count("analysis_results"), 1)
        self.assertEqual(
            self.count("analysis_history WHERE status='failed' AND result_id IS NULL"),
            1,
        )
        self.assertEqual(a.report(self.db, old["id"])["quality"], "valid")
        self.db.execute("DROP TRIGGER inject")
        self.assertEqual(self.analyze()["status"], "completed")
        self.assertEqual(self.analyze()["reused"], 1)
        self.assertEqual(self.count("analysis_results"), 2)

    def test_c19_crash_inside_publish(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import os,sys
from blender_mcp_studio import archive as a
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.library import library
original=a._insert
def crash(*args):
    original(*args)
    os._exit(42)
a._insert=crash
with library(sys.argv[1]) as db:
    a.analyze_file(Ledger(db),sys.argv[2],sys.argv[3])
""",
                str(self.path),
                self.root,
                self.file.name,
            ]
        )
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.count("analysis_results"), 0)
        self.assertEqual(self.count("analysis_components"), 0)
        self.ledger.clock = lambda: time.time() + 70
        self.assertEqual(self.analyze()["status"], "completed")
        self.assertEqual(self.count("analysis_results"), 1)
        self.assertEqual(
            self.count(
                "analysis_history WHERE status='interrupted' AND result_id IS NULL"
            ),
            1,
        )

    def test_c20_separate_assets(self):
        left = self.analyze()
        other = self.folder / "copy.glb"
        other.write_bytes(self.file.read_bytes())
        right = a.analyze_file(self.ledger, self.root, other.name)
        ra = self.bind(left)["records"]
        rb = self.bind(right, "b", "w")["records"]
        self.assertEqual(ra.keys(), rb.keys())
        self.assertTrue(set(ra.values()).isdisjoint(rb.values()))
        self.annotate("v", next(iter(ra.values())))
        self.assertEqual(self.count("annotations WHERE version_id='w'"), 0)
        self.assertEqual(self.count("analysis_results"), 1)
        for records, item in ((ra, left), (rb, right)):
            trace = a.trace(self.db, next(iter(records.values())))
            evidence = trace["evidence_reports"][0]
            self.assertEqual(evidence["report_run"], item["id"])
            linked = a.report(self.db, evidence["report_run"])
            self.assertEqual(linked["location_id"], item["location_id"])
            self.assertEqual(len(linked["bindings"]), 1)
            self.assertEqual(
                [l["id"] for l in trace["locations"] if l["is_source"]],
                [item["location_id"]],
            )
        with self.assertRaises(ValueError):
            self.bind(right, "b", "v")
        self.assertEqual(self.count("version_sources"), 2)
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_c13_reorder_and_history(self):
        first = self.analyze()
        old = self.bind(first)["records"]
        self.file.write_bytes(shoes(True))
        second = self.analyze()
        new = self.bind(second, version="v2", previous="v")["records"]
        self.assertTrue(set(old).isdisjoint(new))
        self.assertEqual(self.count("components"), len(old) + len(new))
        record = next(iter(old.values()))
        self.assertIsNotNone(a.trace(self.db, record)["locations"][0]["valid_until"])
        self.assertEqual(
            a.report(self.db, first["id"])["report"]["facts"]["graph"]["sha256"],
            first["sha256"],
        )
        self.file.unlink()
        Scan(self.ledger, self.root).run()
        self.assertTrue(a.trace(self.db, record)["evidence_reports"])

    def test_partial_and_retry(self):
        self.file.write_bytes(glb(images=[dict(uri="../unresolved.png")]))
        partial = self.analyze()
        self.assertEqual(partial["quality"], "unknown")
        self.assertEqual(partial["status"], "partial")
        retry = self.analyze()
        self.assertEqual(retry["reused"], 0)
        self.assertEqual(retry["result_id"], partial["result_id"])
        self.assertEqual(self.count("analysis_results"), 1)
        self.file.write_bytes(b"bad")
        bad = self.analyze()
        self.assertEqual(bad["quality"], "invalid")
        with self.assertRaises(ValueError):
            self.bind(bad)
        self.assertEqual(self.count("locations WHERE valid_until IS NULL"), 1)
        self.assertEqual(self.count("analysis_results WHERE quality='valid'"), 0)

    def test_concurrent_reuse(self):
        second = self.base / "other"
        second.mkdir()
        (second / self.file.name).write_bytes(self.file.read_bytes())
        root = add(self.ledger, second, "tester")

        def worker(key):
            with store.library(self.path) as db:
                return a.analyze_file(Ledger(db), key, self.file.name)

        original = a.analysis.analyze

        def slow(*args, **kwargs):
            time.sleep(0.1)
            return original(*args, **kwargs)

        with (
            patch.object(a.analysis, "analyze", side_effect=slow) as analyze,
            ThreadPoolExecutor(2) as pool,
        ):
            runs = list(pool.map(worker, [root, self.root]))
        self.assertEqual(analyze.call_count, 1)
        self.assertEqual(runs[0]["result_id"], runs[1]["result_id"])

    def test_revoke_cancel_and_change(self):
        with patch.object(a.analysis, "analyze", side_effect=KeyboardInterrupt):
            self.assertEqual(self.analyze()["status"], "cancelled")
        original = a._insert

        def change(*args):
            original(*args)
            self.file.write_bytes(cube())

        with patch.object(a, "_insert", change), self.assertRaises(OSError):
            self.analyze()
        analyze = a.analysis.analyze

        def revoke(*args, **kwargs):
            self.ledger.revoke(self.root, "test")
            return analyze(*args, **kwargs)

        with (
            patch.object(a.analysis, "analyze", revoke),
            self.assertRaises(PermissionError),
        ):
            self.analyze()
        self.assertEqual(self.count("analysis_results"), 0)
        self.assertEqual(self.count("analysis_history WHERE status='interrupted'"), 1)

    def test_v4_restore(self):
        path = self.base / "old.db"
        with (
            patch.object(store, "MIGRATIONS", store.MIGRATIONS[:4]),
            store.library(path) as db,
        ):
            ledger = Ledger(db)
            root = add(ledger, self.folder, "tester")
            Scan(ledger, root).run()
            db.execute(
                "INSERT INTO legacy_reviews VALUES('e','x',?,'tester','approve','ok','t',?)",
                ("a" * 64, b"original"),
            )
        with patch.object(
            store,
            "MIGRATIONS",
            store.MIGRATIONS[:4]
            + (store.MIGRATIONS[4] + ("INSERT INTO missing VALUES(1)",),),
        ):
            with self.assertRaises(sqlite3.DatabaseError), store.library(path):
                pass
        with (
            patch.object(store, "MIGRATIONS", store.MIGRATIONS[:4]),
            store.library(path) as db,
        ):
            self.assertFalse(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='analysis_results'"
                ).fetchone()
            )
        for _ in range(2):
            with store.library(path) as db:
                self.assertEqual(
                    db.execute("PRAGMA user_version").fetchone()[0],
                    len(store.MIGRATIONS),
                )
                self.assertEqual(
                    db.execute("SELECT count(*) FROM inspections").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("SELECT original FROM legacy_reviews").fetchone()[0],
                    b"original",
                )
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                self.assertEqual(
                    db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
        backups = list(self.base.glob("old.db.v4-*.bak"))
        self.assertEqual(len(backups), 2)
        restored = shutil.copyfile(backups[0], self.base / "restored.db")
        with (
            patch.object(store, "MIGRATIONS", store.MIGRATIONS[:4]),
            store.library(restored) as db,
        ):
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
            self.assertEqual(
                db.execute("SELECT original FROM legacy_reviews").fetchone()[0],
                b"original",
            )
            self.assertEqual(Scan(Ledger(db), root).run()["unchanged"], 1)

    def test_expired_publish(self):
        now = time.time()
        self.ledger.clock = lambda: now
        original = a._insert

        def expire(*args):
            nonlocal now
            original(*args)
            now += 61

        with patch.object(a, "_insert", expire), self.assertRaises(PermissionError):
            self.analyze()
        self.assertEqual(self.count("analysis_results"), 0)
        self.assertEqual(self.analyze()["status"], "completed")
        self.assertEqual(self.count("analysis_history WHERE status='interrupted'"), 1)

    def test_binding_rollback_and_no_cross_source(self):
        first = self.analyze()
        self.db.execute(
            """CREATE TRIGGER reject_link BEFORE INSERT ON component_links
            BEGIN SELECT RAISE(ABORT,'binding fault'); END"""
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.bind(first)
        for table in (
            "assets",
            "asset_versions",
            "version_sources",
            "components",
            "component_records",
            "analysis_bindings",
            "observations",
        ):
            self.assertEqual(self.count(table), 0)
        self.db.execute("DROP TRIGGER reject_link")
        self.bind(first)
        self.assertEqual(a.report(self.db, first["id"])["bindings"][0]["asset_id"], "a")
        self.file.rename(self.folder / "new.glb")
        second = a.analyze_file(self.ledger, self.root, "new.glb")
        self.assertEqual(a.report(self.db, second["id"])["bindings"], [])
        self.assertEqual(second["reused"], 1)

    def test_trace_multiple_confirmed_locations(self):
        first = self.analyze()
        record = next(iter(self.bind(first)["records"].values()))
        copy = self.folder / "second.glb"
        copy.write_bytes(self.file.read_bytes())
        second = a.analyze_file(self.ledger, self.root, copy.name)
        self.bind(second)
        self.bind(a.analyze_file(self.ledger, self.root, copy.name))
        evidence = a.trace(self.db, record)["evidence_reports"]
        self.assertEqual(
            [(e["location_id"], e["report_run"]) for e in evidence],
            [(r["location_id"], r["id"]) for r in (first, second)],
        )
        self.assertEqual(self.count("analysis_results"), 1)
        self.assertEqual(self.count("observations"), 1)
