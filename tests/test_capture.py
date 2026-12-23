import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import archive, background as bg, bridge, library
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.scanner import Scan, add
from test_scene_graph import shoes


def live(mode, *args):
    script = Path(__file__).with_name("capture_upstream.py").resolve()
    with patch.dict(
        os.environ,
        STUDIO_UPSTREAM=sys.executable,
        STUDIO_UPSTREAM_ARGS=json.dumps([str(script), mode, *args]),
    ):
        return asyncio.run(bridge.scene("测试"))


class Active(unittest.TestCase):
    def test_d02_d04(self):
        result = live("normal")
        self.assertEqual(result["scene"], "测试")
        self.assertTrue(result["capturedAt"])
        self.assertEqual(result["enumeration"], "limited")
        self.assertFalse(result["truncated"])
        self.assertFalse(result["stateVerified"])
        result = live("long")
        self.assertEqual(len(result["untrustedText"]), 16384)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["enumeration"], "unknown")
        self.assertEqual(result["coverage"], "partial")
        with self.assertRaises(ValueError):
            live("switch")
        with self.assertRaises(RuntimeError):
            live("drop")
        with patch.dict(os.environ, STUDIO_UPSTREAM=""):
            with self.assertRaises(ValueError):
                asyncio.run(bridge.scene("测试"))


class Capture(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(tempfile, "tempdir", str(self.base)))
        self.file = self.base / "测试.blend"
        self.file.write_bytes(b"not a blend")
        self.program = self.base / "test-blender"
        self.pid = self.base / "pid"

    def glb(self):
        folder = self.base / "glb"
        folder.mkdir()
        (folder / "a.glb").write_bytes(shoes())
        with library.library(self.base / "test.db") as db:
            ledger = Ledger(db)
            root = add(ledger, folder, "test")
            Scan(ledger, root).run()
            item = archive.analyze_file(ledger, root, "a.glb")
            self.assertTrue(archive.history(db))
            self.assertTrue(archive.report(db, item["id"]))

    def test_d01(self):
        with patch.dict(os.environ, BLENDER_BIN=str(self.program)):
            self.assertFalse(bg.probe()["background"])
            self.assertIsNone(bridge.status()["version"])
            self.glb()

    def run_copy(self, **kwargs):
        return bg.offline(
            self.file,
            "测试",
            trusted=True,
            allowed=kwargs.pop("allowed", lambda: True),
            **kwargs,
        )

    def test_denied(self):
        with self.assertRaises(PermissionError):
            bg.offline(self.file, "测试", allowed=lambda: True)
        with self.assertRaises(PermissionError):
            self.run_copy(allowed=lambda: False)

    @unittest.skipUnless(os.name == "posix", "POSIX worker")
    def test_d23(self):
        for command, error in [
            ("sleep 10", TimeoutError),
            ("kill -9 $$", RuntimeError),
            ("sleep 10", PermissionError),
            ("yes x", RuntimeError),
            ("echo bad", RuntimeError),
        ]:
            with self.subTest(command=command, error=error):
                self.pid.unlink(missing_ok=True)
                self.program.write_text(
                    f"#!/bin/sh\necho $$ > '{self.pid}'\n{command}\n"
                )
                self.program.chmod(0o700)
                with self.assertRaises(error):
                    self.run_copy(
                        binary=self.program,
                        timeout=0.6 if error is TimeoutError else 4,
                        allowed=lambda: error is not PermissionError
                        or not self.pid.exists(),
                    )
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(self.pid.read_text()), 0)
                self.assertEqual(self.file.read_bytes(), b"not a blend")
                self.assertFalse(list(self.base.glob("studio-capture-*")))
        self.glb()

    @unittest.skipUnless(os.getenv("STUDIO_TEST_BLENDER"), "opt-in real Blender")
    def test_real(self):
        binary = os.environ["STUDIO_TEST_BLENDER"]
        self.assertTrue(bg.probe(binary)["background"])
        active = live("real", binary)
        self.assertTrue(active["stateVerified"])
        self.assertEqual(active["enumeration"], "limited")
        with self.assertRaises(RuntimeError):
            self.run_copy(binary=binary)
        self.assertEqual(self.file.read_bytes(), b"not a blend")
        self.file.unlink()
        subprocess.run(
            [
                binary,
                "--background",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "--python-exit-code",
                "7",
                "--python-expr",
                "import bpy, sys; bpy.context.scene.name='测试'; bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])",
                "--",
                str(self.file),
            ],
            check=True,
            timeout=20,
            stdout=subprocess.DEVNULL,
        )
        original = self.file.read_bytes()
        result = self.run_copy(binary=binary)
        self.assertEqual(result["scene"], "测试")
        self.assertEqual(result["objectCount"], 3)
        self.assertEqual(result["sha256"], result["copySha256"])
        with self.assertRaises(ValueError):
            bg.offline(
                self.file, "Other", trusted=True, allowed=lambda: True, binary=binary
            )
        self.assertEqual(original, self.file.read_bytes())
        self.assertFalse(list(self.base.glob("studio-capture-*")))
        self.glb()
