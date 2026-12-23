import asyncio
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import background, bridge, mesh_capture

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
WORKER = str(background.WORKER.with_name("_blender_geometry.py"))


class Contract(unittest.TestCase):
    def test_options(self):
        for args in [
            ("geometry", None),
            ("geometry", "X", False),
            ("structure", "X"),
            ("geometry", "X", 1, ""),
        ]:
            with self.assertRaises(ValueError):
                mesh_capture.request(*args)

    def test_empty(self):
        mesh_capture._bounds(None, 0)
        with self.assertRaises(ValueError):
            mesh_capture.validate({}, "X")


@unittest.skipUnless(BIN, "opt-in real Blender")
class Mesh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "网格.blend"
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
                str(HERE / "mesh_fixture.py"),
                "--",
                WORKER,
                str(path),
            ],
            check=True,
            timeout=25,
            env={**os.environ, "HOME": str(base)},
        )
        original = path.read_bytes()
        cls.path = path
        cls.result = background.offline(
            path,
            "测量",
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="geometry",
            object_name="样本",
            frame=12,
            view_layer="第二层",
        )
        if original != path.read_bytes():
            raise AssertionError("Source changed")

    def test_d08(self):
        g = self.result["geometry"]
        for item, counts, size in [
            (g["source"], [4, 4, 1, 2], [2, 2, 0]),
            (g["evaluated"], [18, 24, 8, 16], [6, 2, 0]),
        ]:
            self.assertEqual(
                [item[k] for k in ("vertices", "edges", "faces", "triangles")], counts
            )
            for actual, expected in zip(item["localBounds"]["size"], size, strict=True):
                self.assertAlmostEqual(actual, expected, delta=1e-5)
            self.assertIn("纹理", item["uvLayers"])
            self.assertIn("颜色", [c["name"] for c in item["colors"]])
        self.assertEqual(g["source"]["vertexGroups"], ["固定"])
        self.assertEqual(g["source"]["shapeKeys"], ["Basis", "微调"])
        self.assertEqual(
            [(m["type"], m["viewport"]) for m in g["modifiers"]],
            [("MIRROR", True), ("SUBSURF", True), ("SOLIDIFY", False)],
        )
        self.assertAlmostEqual(g["metersPerUnit"], 0.01)

    def test_d09(self):
        self.assertEqual(
            (self.result["frame"], self.result["viewLayer"]), (12, "第二层")
        )
        g = self.result["geometry"]
        self.assertEqual([r[3] for r in g["source"]["localMatrix"]][:3], [2, 3, 1])
        e = g["evaluated"]
        self.assertEqual([r[3] for r in e["worldMatrix"]][:3], [12, 9, 1])
        for field, values in dict(
            min=[6, 9, 1], max=[18, 11, 1], size=[12, 2, 0]
        ).items():
            for actual, expected in zip(e["worldBounds"][field], values, strict=True):
                self.assertAlmostEqual(actual, expected, delta=1e-5)
        self.assertEqual(g["constraints"][0]["target"]["name"], "目标")

    def test_active(self):
        args = [str(HERE / "structure_upstream.py"), BIN, WORKER]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            result = asyncio.run(
                bridge.scene("测量", level="geometry", object_name="样本")
            )
        self.assertEqual(result["frame"], 1)
        self.assertEqual(result["geometry"]["evaluated"]["worldMatrix"][1][3], 5)
        self.assertEqual(
            result["geometry"]["source"]["meshId"],
            self.result["geometry"]["source"]["meshId"],
        )

    def test_reject(self):
        for name in ("不存在", "Camera"):
            with self.assertRaises(RuntimeError):
                background.offline(
                    self.path,
                    "测量",
                    allowed=lambda: True,
                    trusted=True,
                    binary=BIN,
                    level="geometry",
                    object_name=name,
                )
        for key, value in [("faces", -1), ("localBounds", None), ("worldMatrix", [])]:
            data = copy.deepcopy(self.result)
            data["geometry"]["evaluated"][key] = value
            with self.assertRaises(ValueError):
                mesh_capture.validate(data, "样本")
        for args in [("其他",), ("样本", 11), ("样本", 12, "错误层")]:
            with self.assertRaises(ValueError):
                mesh_capture.validate(self.result, *args)
