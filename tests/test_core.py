import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from blender_mcp_studio import core


class CoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(
            patch.dict(os.environ, STUDIO_ASSETS=temp.name, STUDIO_REVIEWS=temp.name)
        )

    def write(self, tail=b""):
        raw = json.dumps({"asset": {"version": "2.0"}}).encode()
        raw += b" " * (-len(raw) % 4)
        header = struct.pack(
            "<4sIII4s", b"glTF", 2, 20 + len(raw) + len(tail), len(raw), b"JSON"
        )
        (self.root / "test.glb").write_bytes(header + raw + tail)

    def test_standalone(self):
        # Discovery can import the bridge first. Test the core in a fresh runtime.
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; from blender_mcp_studio import core, capture, background; "
                "sys.exit(bool({'mcp', 'bpy'} & sys.modules.keys()))",
            ],
            check=True,
        )
        self.write(struct.pack("<I4s", 65540, b"BIN\0") + bytes(65540))
        info = core.inspect("test.glb")
        self.assertEqual(info["nodes"], 0)
        self.assertIsNone(info["review"])

    def test_invalid_chunks(self):
        for tail in [
            b"bad",
            struct.pack("<I4s", 0, b"JSON"),
            struct.pack("<I4s", 4, b"BIN\0"),
        ]:
            self.write(tail)
            with self.assertRaises(ValueError):
                core.inspect("test.glb")

    def test_wrong_review_scope(self):
        self.write()
        digest = core.measure("test.glb")["sha256"]
        item = core.record_review("test.glb", digest, "revise", "Test", "Fixture")
        item["file"] = "other.glb"
        next(self.root.rglob("*.json")).write_text(json.dumps(item))
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            core.inspect("test.glb")
