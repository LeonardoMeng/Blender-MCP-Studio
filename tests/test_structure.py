import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import background, bridge, structure

BIN = os.getenv("STUDIO_TEST_BLENDER")
WORKER = str(background.WORKER.with_name("_blender_structure.py"))
HERE = Path(__file__).resolve().parent


def active(first, second=""):
    args = [str(HERE / "structure_upstream.py"), BIN, WORKER, first, second]
    with patch.dict(
        os.environ,
        STUDIO_UPSTREAM=sys.executable,
        STUDIO_UPSTREAM_ARGS=json.dumps(args),
    ):
        return asyncio.run(bridge.scene(first, level="structure"))


class Contract(unittest.TestCase):
    def test_invalid(self):
        for data in (None, {}, dict(nodes={}, sceneId="x", layers=[])):
            with self.assertRaises(ValueError):
                structure.validate(data, "甲", 0)

    def test_summary_only(self):
        args = [str(HERE / "capture_upstream.py"), "normal"]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(bridge.scene("测试", level="structure"))


@unittest.skipUnless(BIN, "opt-in real Blender")
class Blender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "双场景.blend"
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
                str(HERE / "structure_fixture.py"),
                "--",
                WORKER,
                str(path),
            ],
            check=True,
            timeout=25,
            env={**os.environ, "HOME": str(base)},
        )
        original = path.read_bytes()
        cls.a, cls.b = [
            background.offline(
                path,
                name,
                allowed=lambda: True,
                trusted=True,
                binary=BIN,
                level="structure",
            )
            for name in ("甲", "乙")
        ]
        if original != path.read_bytes():
            raise AssertionError("source changed")

    def setUp(self):
        self.g = self.a["graph"]
        self.ids = {
            n["name"]: uid
            for uid, n in self.g["nodes"].items()
            if n["kind"] in ("OBJECT", "VIEW_LAYER", "COLLECTION")
        }

    def links(self, kind):
        return [e for e in self.g["edges"] if e["relation"] == kind]

    def check_pair(self, a, b):
        self.assertEqual([a["scene"], b["scene"]], ["甲", "乙"])
        self.assertNotEqual(a["snapshotId"], b["snapshotId"])
        self.assertNotEqual(a["graph"]["sceneId"], b["graph"]["sceneId"])

        def objects(r):
            g = r["graph"]
            return {
                g["nodes"][e["target"]]["name"]: e["target"]
                for e in g["edges"]
                if e["relation"] == "reachable"
            }

        left, right = objects(a), objects(b)
        self.assertEqual(left["Cube"], right["Cube"])
        self.assertNotIn("独有", left)
        self.assertEqual(set(right), {"独有", "Cube"})

    def test_d03(self):
        self.check_pair(self.a, self.b)
        self.check_pair(active("甲"), active("乙"))
        with self.assertRaises(RuntimeError):
            active("甲", "乙")

    def test_d05(self):
        ids = self.ids
        cube, clone = ids["Cube"], ids["副本"]
        self.assertNotEqual(cube, clone)
        self.assertEqual(
            {n["kind"] for n in self.g["nodes"].values() if n["name"] == "Cube"},
            {"OBJECT", "MESH"},
        )
        self.assertNotEqual(
            self.g["nodes"][cube]["localMatrix"], self.g["nodes"][clone]["localMatrix"]
        )
        for kind in ("data", "material"):
            refs = {e["source"]: e["target"] for e in self.links(kind)}
            self.assertEqual(refs[cube], refs[clone])
        self.assertTrue(
            {"ARMATURE", "MESH", "IMAGE", "MATERIAL", "NODETREE", "ACTION"}
            <= {n["kind"] for n in self.g["nodes"].values()}
        )
        self.assertTrue(
            any(
                e["source"] == clone and e["target"] == cube
                for e in self.links("parent")
            )
        )
        self.assertEqual(self.links("instance")[0]["target"], ids["附加"])

    def test_d06(self):
        cube = self.ids["Cube"]
        self.assertEqual(
            len({e["source"] for e in self.links("member") if e["target"] == cube}), 2
        )
        self.assertEqual(sum(e["target"] == cube for e in self.links("reachable")), 1)

    def test_reject_partial(self):
        for field in ("edges", "paths"):
            damaged = {**self.g, field: self.g[field][:-1]}
            with self.assertRaises(ValueError):
                structure.validate(damaged, "甲", self.a["objectCount"])

    def test_d07(self):
        ids = self.ids
        vis = {
            e["source"]: e
            for e in self.links("visibility")
            if e["target"] == ids["副本"]
        }
        self.assertTrue(vis[ids["ViewLayer"]]["hidden"])
        self.assertFalse(vis[ids["ViewLayer"]]["visible"])
        self.assertIsNone(vis[ids["排除"]]["visible"])
        self.assertTrue(self.g["nodes"][ids["副本"]]["renderDisabled"])
        self.assertTrue(
            any(
                p["layer"] == ids["排除"]
                and p["path"][-1] == ids["附加"]
                and p["excluded"]
                for p in self.g["paths"]
            )
        )
