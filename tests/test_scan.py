import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import time

from blender_mcp_studio import scanner as s
from blender_mcp_studio.library import library
from blender_mcp_studio.ledger import Ledger, Scope


def glb(n=0):
    data = b'{"asset":{"version":"2.0"}} ' + b"    " * n
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 20 + len(data), len(data), b"JSON") + data
    )


class Files(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = base / "db"
        self.db = self.enterContext(library(self.path))
        self.l = Ledger(self.db)
        self.a = base / "目录"
        self.a.mkdir()
        self.b = base / "b"
        self.b.mkdir()
        self.x = self.a / "手.glb"
        self.x.write_bytes(glb())
        self.root = s.add(self.l, self.a, "user")

    def scan(self, **kw):
        return s.Scan(self.l, self.root, **kw).run()

    def num(self, table):
        return self.db.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def test_incremental(self):
        sub = self.a / "nested"
        sub.mkdir()
        y = sub / "手.GLB"
        y.write_bytes(glb())
        with patch.object(s, "measure_stream", wraps=s.measure_stream) as parse:
            self.assertEqual(self.scan()["hashed"], 2)
            self.assertEqual(self.scan()["unchanged"], 2)
            self.assertEqual(self.scan(verify=True)["hashed"], 2)
            self.assertEqual(parse.call_count, 1)
        self.assertEqual((self.num("locations"), self.num("blobs")), (2, 1))
        self.assertEqual(self.x.read_bytes(), y.read_bytes())
        self.x.write_bytes(glb(1))
        self.scan()
        self.x.write_bytes(glb())
        self.scan()
        y.rename(sub / "new.glb")
        self.assertEqual(self.scan()["missing"], 1)
        self.assertEqual(self.num("locations"), 5)
        self.assertEqual(self.num("locations WHERE end_reason='replaced'"), 2)
        for table in (
            "annotations",
            "asset_versions",
            "component_records",
            "legacy_reviews",
        ):
            self.assertEqual(self.num(table), 0)

    def test_concurrent_roots(self):
        (self.b / "copy.glb").write_bytes(glb())
        other = s.add(self.l, self.b, "user")

        def worker(root):
            with library(self.path) as db:
                return s.Scan(Ledger(db), root).run()

        measure = s.measure_stream

        def slow(*args):
            time.sleep(0.1)
            return measure(*args)

        with (
            patch.object(s, "measure_stream", side_effect=slow) as parse,
            ThreadPoolExecutor(2) as pool,
        ):
            results = list(pool.map(worker, [other, self.root]))
            self.assertEqual(parse.call_count, 1)
            self.assertEqual(sum(r["errors"] for r in results), 0)
        self.assertEqual(self.num("locations"), 2)

    def test_retry(self):
        y = self.a / "bad.glb"
        y.write_bytes(b"bad")
        self.assertEqual(self.scan()["errors"], 1)
        self.x.unlink()
        self.assertEqual(self.scan(retry=y.name)["parsed"], 1)
        y.write_bytes(glb(1))
        self.assertEqual(self.scan(retry=y.name)["errors"], 0)
        self.assertEqual(self.num("scan_errors WHERE retry_status='pending'"), 0)
        self.assertEqual(self.scan()["missing"], 1)

    def test_unstable(self):
        self.scan()
        self.x.write_bytes(glb(1))
        measure = s.measure_stream

        def change(*args):
            result = measure(*args)
            self.x.write_bytes(glb(2))
            return result

        with patch.object(s, "measure_stream", change):
            self.assertEqual(self.scan()["errors"], 1)
        self.assertEqual(self.num("locations WHERE content_verified=0"), 1)
        self.assertEqual(self.num("blobs"), 1)
        self.assertEqual(self.scan()["parsed"], 1)

    def test_offline_and_replaced(self):
        self.scan()
        self.a.rename(self.b / "old")
        self.assertEqual(self.scan()["status"], "offline")
        self.a.mkdir()
        self.assertEqual(self.scan()["status"], "offline")
        self.assertEqual(self.num("locations WHERE valid_until IS NULL"), 1)
        self.l.revoke(self.root, "gone", archive=True)
        new = s.add(self.l, self.a, "user", previous=self.root)
        self.assertNotEqual(new, self.root)

    def test_rules(self):
        self.scan()
        self.x.unlink()
        self.l.revoke(self.root, "change")
        with self.assertRaises(PermissionError):
            self.scan()
        self.l.grant(self.root, "u", "change", Scope(exclude=(self.x.name, "skip")))
        (self.a / "skip").mkdir()
        (self.a / "skip/x.glb").write_bytes(glb())
        self.assertEqual(self.scan()["missing"], 0)
        for path in ("../x.glb", "/x.glb", "skip/x.glb", self.x.name, "C:/x.glb"):
            with self.assertRaises((PermissionError, ValueError)):
                self.scan(retry=path)
        self.assertEqual(self.num("locations"), 1)

    def test_links(self):
        (self.b / "other.glb").write_bytes(glb(1))
        (self.a / "outside").symlink_to(self.b, target_is_directory=True)
        (self.a / "link.glb").symlink_to(self.b / "other.glb")
        with self.assertRaises(PermissionError):
            s.add(self.l, self.a / "outside", "user")
        self.assertEqual(self.scan()["status"], "partial")
        self.assertEqual(self.num("blobs"), 1)

    @unittest.skipIf(
        os.name == "nt" or getattr(os, "geteuid", lambda: 0)() == 0,
        "requires unprivileged POSIX",
    )
    def test_permission(self):
        self.scan()
        self.x.unlink()
        sub = self.a / "denied"
        sub.mkdir()
        sub.chmod(0)
        try:
            self.assertEqual(self.scan()["status"], "partial")
        finally:
            sub.chmod(0o700)
        self.assertEqual(self.scan()["missing"], 1)

    def test_cancel_and_revoke(self):
        self.scan()
        self.x.unlink()
        (self.a / "new.glb").write_bytes(glb(1))
        with patch.object(s, "measure_stream", side_effect=KeyboardInterrupt):
            self.assertEqual(self.scan()["status"], "cancelled")
        with library(self.path) as db:

            def revoke(*args):
                Ledger(db).revoke(self.root, "stop")
                raise PermissionError()

            with (
                patch.object(s, "measure_stream", revoke),
                self.assertRaises(PermissionError),
            ):
                self.scan()
        self.assertEqual(self.num("locations WHERE valid_until IS NULL"), 1)
        self.assertEqual(self.num("scan_runs WHERE status='interrupted'"), 1)

    def test_crash(self):
        self.scan()
        self.x.unlink()
        for name in ("1.glb", "2.glb"):
            (self.a / name).write_bytes(glb(1))
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import os,sys
from blender_mcp_studio.scanner import Scan
from blender_mcp_studio.library import library
from blender_mcp_studio.ledger import Ledger
class Crash(Ledger):
    def observe(self,*a,**kw):
        super().observe(*a,**kw)
        os._exit(42)
with library(sys.argv[1]) as db:
    Scan(Crash(db),sys.argv[2]).run()
""",
                str(self.path),
                self.root,
            ]
        )
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.num("locations WHERE valid_until IS NULL"), 2)
        self.assertEqual(self.scan()["status"], "active")
        self.l.clock = lambda: time.time() + 70
        self.assertEqual(self.scan()["missing"], 1)
        self.assertEqual(self.num("scan_runs WHERE finished_reason='expired'"), 1)
        self.assertEqual(self.num("inspection_claims"), 0)

    def test_upgrade_v3(self):
        from blender_mcp_studio import library as store

        path = self.path.with_name("old.db")
        with (
            patch.object(store, "MIGRATIONS", store.MIGRATIONS[:3]),
            library(path) as db,
        ):
            root = s.add(Ledger(db), self.a, "user")
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 3)
        with library(path) as db:
            self.assertEqual(
                db.execute("PRAGMA user_version").fetchone()[0], len(store.MIGRATIONS)
            )
            self.assertEqual(s.Scan(Ledger(db), root).run()["parsed"], 1)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(len(list(path.parent.glob("old.db*.bak"))), 1)

    def test_mid_scan_replacement(self):
        self.scan()
        self.x.unlink()
        (self.a / "new.glb").write_bytes(glb(2))
        measure = s.measure_stream

        def move(*args):
            result = measure(*args)
            self.a.rename(self.b / "old")
            self.a.mkdir()
            return result

        with patch.object(s, "measure_stream", move):
            self.assertEqual(self.scan()["status"], "offline")
        self.assertEqual(self.num("locations WHERE valid_until IS NULL"), 1)

    def test_review_bound_to_filename_and_hash(self):
        import hashlib

        self.db.execute(
            "INSERT INTO legacy_reviews VALUES(?,?,?,?,?,?,?,?)",
            (
                "e",
                self.x.name,
                hashlib.sha256(glb()).hexdigest(),
                "u",
                "approve",
                "ok",
                "date",
                b"original",
            ),
        )
        self.scan()
        self.assertEqual(self.num("review_candidates WHERE is_current"), 1)
        self.x.rename(self.a / "other.glb")
        self.x.write_bytes(glb(1))
        self.scan()
        self.assertEqual(self.num("review_candidates WHERE is_current"), 0)
        self.assertEqual(self.num("review_candidates"), 1)
        self.assertEqual(self.num("legacy_reviews"), 1)
