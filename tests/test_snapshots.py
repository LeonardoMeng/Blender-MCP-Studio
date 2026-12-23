import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import archive, background, library as store, snapshots as s
from blender_mcp_studio.capture import summary
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.scanner import add
from test_scene_graph import shoes

HERE = Path(__file__).resolve().parent
BIN = os.getenv("STUDIO_TEST_BLENDER")


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.base / "library.db"
        self.folder = self.base / "assets"
        self.folder.mkdir()

    def analyze(self, db, file):
        ledger = Ledger(db)
        root = add(ledger, file.parent, "test")
        return archive.analyze_file(ledger, root, file.name)["id"]


class Migration(Base):
    def test_d24_migrate_and_restore(self):
        legacy = store.MIGRATIONS[:5]

        def evidence(db):
            return [
                archive.report(db, run),
                archive.history(db),
                archive.trace(db, record),
                [tuple(r) for r in db.execute("SELECT * FROM legacy_reviews")],
            ]

        with patch.object(store, "MIGRATIONS", legacy), store.library(self.path) as db:
            file = self.folder / "old.glb"
            file.write_bytes(shoes())
            run = self.analyze(db, file)
            info = archive.bind(
                db, run, "asset", "version", "tester", "source", name="old"
            )
            record = next(iter(info["records"].values()))
            db.execute(
                "INSERT INTO legacy_reviews VALUES('e','old.glb',?,'tester','approve','ok','t',?)",
                ("a" * 64, b"review"),
            )
            before = evidence(db)
        broken = legacy + (store.MIGRATIONS[5] + ("INSERT INTO missing VALUES(1)",),)
        with (
            patch.object(store, "MIGRATIONS", broken),
            self.assertRaises(sqlite3.DatabaseError),
            store.library(self.path),
        ):
            pass
        with patch.object(store, "MIGRATIONS", legacy), store.library(self.path) as db:
            self.assertEqual(evidence(db), before)
            self.assertFalse(
                db.execute(
                    "SELECT name FROM sqlite_master WHERE name='scene_snapshots'"
                ).fetchone()
            )
        for _ in range(2):
            with store.library(self.path) as db:
                self.assertEqual(
                    db.execute("PRAGMA user_version").fetchone()[0],
                    len(store.MIGRATIONS),
                )
                self.assertEqual(evidence(db), before)
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
                self.assertEqual(
                    db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
        backups = list(self.base.glob("library.db.v5-*.bak"))
        self.assertEqual(len(backups), 2)
        restored = shutil.copyfile(backups[-1], self.base / "restored.db")
        with patch.object(store, "MIGRATIONS", legacy), store.library(restored) as db:
            self.assertEqual(evidence(db), before)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 5)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_atomic(self):
        def observation():
            return summary(
                "active",
                "A",
                "A",
                sessionId="session",
                connectionId="link",
                saveState="unsaved",
            )

        with store.library(self.path) as db:
            db.execute(
                "CREATE TEMP TRIGGER interrupt AFTER INSERT ON scene_snapshots BEGIN SELECT RAISE(ABORT,'interrupt'); END"
            )
            with self.assertRaises(sqlite3.DatabaseError):
                s.save_active(db, observation(), allowed=lambda: True)
            self.assertFalse(s.history(db))
            self.assertEqual(
                db.execute("SELECT count(*) FROM capture_sessions").fetchone()[0], 0
            )
            db.execute("DROP TRIGGER interrupt")
            with self.assertRaises(PermissionError):
                s.save_active(
                    db, observation(), allowed=iter([True, True, False]).__next__
                )
            self.assertFalse(s.history(db))
            for _ in range(2):
                s.save_active(db, observation(), allowed=lambda: True)
            self.assertEqual(len(s.history(db)), 2)
            with self.assertRaises(ValueError):
                s.save_active(
                    db, dict(observation(), sha256="a" * 64), allowed=lambda: True
                )
            with self.assertRaises(ValueError):
                s.save_active(
                    db,
                    dict(observation(), sessionId="replacement"),
                    allowed=lambda: True,
                )
            self.assertFalse(db.execute("SELECT * FROM blobs").fetchall())
        output = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "blender_mcp_studio.scene_cli",
                "--db",
                str(self.path),
                "history",
            ]
        )
        self.assertEqual(len(json.loads(output)), 2)


@unittest.skipUnless(BIN, "opt-in real Blender")
class Blender(Base):
    def setUp(self):
        super().setUp()
        self.db = self.enterContext(store.library(self.path))
        self.file = self.folder / "场景.blend"

    def build(self, fixture, worker):
        subprocess.run(
            [
                BIN,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "--python-exit-code",
                "7",
                "--python",
                str(HERE / (fixture + "_fixture.py")),
                "--",
                str(background.WORKER.with_name("_blender_" + worker + ".py")),
                str(self.file),
            ],
            env={**os.environ, "HOME": str(self.base)},
            timeout=45,
            check=True,
        )

    def capture(self, **kwargs):
        return s.capture_file(
            self.db, self.file, trusted=True, allowed=lambda: True, binary=BIN, **kwargs
        )

    def test_d19(self):
        self.build("snapshot", "structure")

        def live(name):
            data = json.loads((self.folder / name).read_text())
            scene = data.pop("scene")
            result = summary(
                "active",
                scene,
                scene,
                connectionId="connection",
                stateVerified=True,
                **data,
            )
            result["level"] = "structure"
            return result

        new = live("new.json")
        dirty = live("dirty.json")
        first = s.save_active(self.db, new, allowed=lambda: True)["snapshotId"]
        baseline = self.capture()["snapshotId"]
        with self.assertRaises(ValueError):
            s.save_active(self.db, new, allowed=lambda: True, baseline=baseline)
        second = s.save_active(
            self.db,
            dirty,
            allowed=lambda: True,
            baseline=baseline,
            baseline_allowed=lambda p: p == self.file,
        )["snapshotId"]
        self.assertNotEqual(first, second)
        a, b = [s.report(self.db, key) for key in (first, second)]
        self.assertEqual((a["save_state"], b["save_state"]), ("unsaved", "dirty"))
        self.assertEqual(b["baseline"], baseline)
        self.assertIsNone(a["baseline"])
        for item in (a, b):
            self.assertIsNone(item["source_sha256"])
            self.assertNotIn("sha256", item["report"])
        self.assertNotEqual(a["report"]["objectCount"], b["report"]["objectCount"])
        dirty["snapshotId"] = "changed-baseline"
        self.file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            s.save_active(
                self.db,
                dirty,
                allowed=lambda: True,
                baseline=baseline,
                baseline_allowed=lambda p: p == self.file,
            )
        self.assertEqual(len(s.history(self.db)), 3)

    def test_d20(self):
        self.build("mesh", "geometry")

        def frame(n):
            return self.capture(
                level="geometry",
                target="测量",
                frame=n,
                object_name="样本",
                view_layer="第二层",
                reuse=True,
            )

        a, b = frame(1), frame(12)
        self.assertNotEqual(a["snapshotId"], b["snapshotId"])
        self.assertEqual(frame(1), dict(snapshotId=a["snapshotId"], reused=True))
        with patch.dict(os.environ, BLENDER_BIN=BIN):
            command = [
                sys.executable,
                "-m",
                "blender_mcp_studio.scene_cli",
                "--db",
                str(self.path),
            ]
            response = json.loads(
                subprocess.check_output(
                    command
                    + [
                        "capture",
                        str(self.file),
                        "--trusted",
                        "--scene",
                        "测量",
                        "--frame",
                        "12",
                        "--layer",
                        "第二层",
                        "--level",
                        "geometry",
                        "--object",
                        "样本",
                        "--reuse",
                    ]
                )
            )
            self.assertEqual(response, dict(snapshotId=b["snapshotId"], reused=True))
            self.assertEqual(
                json.loads(
                    subprocess.check_output(command + ["report", b["snapshotId"]])
                )["frame"],
                12,
            )
        for item, n, y in ((a, 1, 5), (b, 12, 9)):
            row = s.report(self.db, item["snapshotId"])
            self.assertEqual(row["frame"], n)
            self.assertEqual(row["settings"]["mode"], "VIEWPORT")
            self.assertEqual(
                row["report"]["geometry"]["evaluated"]["worldMatrix"][1][3], y
            )

    def test_d21(self):
        self.build("animation", "animation")
        sid = self.capture(level="animation")["snapshotId"]
        file = self.file.with_suffix(".glb")
        run = self.analyze(self.db, file)
        other = self.base / "other"
        other.mkdir()
        unrelated = other / file.name
        unrelated.write_bytes(shoes())
        wrong = self.analyze(self.db, unrelated)
        self.assertFalse(s.links(self.db, snapshot=sid))
        with self.assertRaises(ValueError):
            s.confirm_export(self.db, sid, run, "tester", "")
        result = s.confirm_export(
            self.db, sid, run, "tester", "observed fixture export", {"mode": "SCENE"}
        )
        # D24: a fresh interpreter must see the same snapshot and manual link.
        command = [
            sys.executable,
            "-m",
            "blender_mcp_studio.scene_cli",
            "--db",
            str(self.path),
        ]
        for args, expected in (
            (["report", sid], s.report(self.db, sid)),
            (["sources", run], s.links(self.db, run=run)),
        ):
            actual = json.loads(subprocess.check_output(command + args))
            self.assertEqual(actual, json.loads(json.dumps(expected)))
        self.assertTrue(result["controls"]["measuredChannels"])
        self.assertIn(
            "driver",
            {x["kind"] for x in result["controls"]["unverifiedSourceControls"]},
        )
        with store.library(self.path) as db:
            self.assertEqual(s.links(db, run=run)[0]["snapshot"], sid)
            self.assertFalse(s.links(db, run=wrong))
            self.assertEqual(
                s.report(db, sid)["exports"][0]["settings"]["mode"], "SCENE"
            )
            with self.assertRaises(ValueError):
                s.comparison(db, sid, wrong)

    def test_d22(self):
        self.build("dependency", "materials")
        original = self.file.read_bytes()

        def grab():
            return self.capture(
                level="materials",
                reuse=True,
                dependency_allowed=lambda p: p.parent == self.folder,
            )

        previous = grab()
        self.assertTrue(grab()["reused"])
        for name in ("map.png", "source.blend", "sample.mdd"):
            file = self.folder / name
            before = s.report(self.db, previous["snapshotId"])
            file.write_bytes(
                (self.folder / "replacement.blend").read_bytes()
                if name.endswith(".blend")
                else file.read_bytes() + b"changed"
            )
            current = grab()
            self.assertFalse(current["reused"])
            after = s.report(self.db, current["snapshotId"])
            self.assertEqual(before, s.report(self.db, previous["snapshotId"]))
            self.assertNotEqual(before["dependencies"], after["dependencies"])
            previous = current
        self.assertEqual(self.file.read_bytes(), original)
        self.assertFalse(
            self.capture(
                level="materials", reuse=True, dependency_allowed=lambda p: False
            )["reused"]
        )
        (self.folder / "sample.mdd").unlink()
        missing = grab()
        self.assertFalse(missing["reused"])
        self.assertIn(
            "missing",
            {
                r["status"]
                for r in s.report(self.db, missing["snapshotId"])["dependencies"]
            },
        )
        self.assertFalse(grab()["reused"])
