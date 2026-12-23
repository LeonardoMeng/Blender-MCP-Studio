import asyncio
import copy
import json
import os
import runpy
from types import SimpleNamespace
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import background, bridge, animation_capture as capture
from blender_mcp_studio.analysis import analyze

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
WORKER = str(background.WORKER.with_name("_blender_animation.py"))


class Contract(unittest.TestCase):
    def test_legacy(self):
        action = runpy.run_path(WORKER)["action"]
        f = SimpleNamespace(
            data_path="location",
            array_index=1,
            mute=False,
            extrapolation="CONSTANT",
            keyframe_points=[],
            sampled_points=[SimpleNamespace(co=(1, 0)), SimpleNamespace(co=(2, 1))],
            modifiers=[],
        )
        result = action(SimpleNamespace(name="旧动作", frame_range=(1, 2), fcurves=[f]))
        self.assertEqual(result["layout"], "legacy")
        self.assertIsNone(result["channels"][0]["slot"])
        self.assertEqual(
            result["channels"][0]["curves"][0]["samples"], [[1, 0], [2, 1]]
        )

    def test_malformed(self):
        for data in (None, {}, {"graph": {}, "animation": {}}):
            with self.assertRaises(ValueError):
                capture.validate(data)

    def test_scope(self):
        with self.assertRaises(ValueError):
            asyncio.run(bridge.scene(level="animation", object_name="脸"))


@unittest.skipUnless(BIN, "opt-in real Blender")
class Animation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "表演.blend"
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
                str(HERE / "animation_fixture.py"),
                "--",
                WORKER,
                str(path),
            ],
            check=True,
            timeout=40,
            env={**os.environ, "HOME": str(base)},
        )
        original = path.read_bytes()
        cls.data = background.offline(
            path,
            "表演",
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="animation",
        )
        if original != path.read_bytes():
            raise AssertionError("Source changed")
        cls.glb = path.with_suffix(".glb")
        cls.r = cls.data["animation"]
        cls.ids = {
            v["name"]: k
            for k, v in cls.data["graph"]["nodes"].items()
            if v["kind"] == "OBJECT"
        }
        cls.face = cls.ids["脸"]

    def test_d17(self):
        key = self.r["objects"][self.face]["shapeKeys"]
        shapes = self.r["shapeKeys"][key]
        self.assertEqual(shapes["basis"], "基准")
        _, left, right = shapes["blocks"]
        self.assertEqual(right["relativeTo"], left["name"])
        self.assertEqual((left["minimum"], left["maximum"]), (-0.5, 1.5))
        drivers = self.r["owners"][key]["drivers"]
        self.assertEqual({d["path"] for d in drivers}, {left["path"], right["path"]})
        for d in drivers:
            self.assertTrue(d["muted"])
            self.assertEqual(d["verification"], "unverified")
            t = d["variables"][0]["targets"][0]
            self.assertEqual((t["source"]["id"], t["path"]), (self.face, '["smile"]'))

    def test_d18(self):
        a, b, silent = self.r["owners"][self.face]["tracks"]
        self.assertTrue(silent["muted"] and silent["strips"][0]["muted"])
        one, two = a["strips"]
        mix = b["strips"][0]
        self.assertEqual(one["binding"], two["binding"])
        self.assertNotEqual(one["id"], two["id"])
        self.assertNotEqual(one["binding"]["action"], mix["binding"]["action"])
        self.assertEqual(
            (one["start"], one["end"], one["scale"], one["repeat"]), (1, 31, 1.5, 2)
        )
        self.assertEqual(
            (mix["blend"], mix["blendIn"], mix["blendOut"], mix["reverse"]),
            ("ADD", 2, 2, True),
        )
        action = self.r["actions"][one["binding"]["action"]]
        if action["layout"] == "layered":
            self.assertEqual(len(action["slots"]), 2)
            self.assertNotEqual(action["channels"][1]["slot"], one["binding"]["slot"])
        ch = action["channels"][0]
        self.assertEqual(ch["slot"], one["binding"]["slot"])
        self.assertEqual(ch["curves"][0]["keys"][0]["interpolation"], "LINEAR")
        self.assertEqual([k["frame"] for k in ch["curves"][0]["keys"]], [1, 11])

    def test_context(self):
        timeline = self.r["timeline"]
        self.assertAlmostEqual(timeline["effectiveFps"], 30 / 1.001, places=5)
        self.assertEqual(timeline["current"], 12)
        self.assertIn(dict(name="微笑", frame=12), timeline["markers"])
        jaw = self.r["objects"][self.ids["面部骨架"]]["bones"][0]
        self.assertEqual(jaw["name"], "下颌")
        self.assertIn("jaw", jaw["customProperties"])
        face = self.r["objects"][self.face]
        self.assertIn("脸UV", face["uvLayers"])
        tree = self.r["owners"][face["materials"][0]["tree"]]
        self.assertIn(
            "inputs",
            self.r["actions"][tree["active"]["action"]]["channels"][0]["curves"][0][
                "path"
            ],
        )

    def test_export(self):
        with self.glb.open("rb") as f:
            glb = analyze(self.glb.name, f, animations=True)
        result = capture.compare_export(self.data, glb)
        self.assertTrue(result["measuredChannels"], glb["diagnostics"])
        self.assertIn(
            "translation", {c["property"] for c in result["measuredChannels"]}
        )
        self.assertTrue(
            {"driver", "nla", "shapeKeyDefinition"}
            <= {x["kind"] for x in result["unverifiedSourceControls"]}
        )
        self.assertEqual(result["correspondence"], "unverified")

    def test_active(self):
        args = [str(HERE / "structure_upstream.py"), BIN, WORKER]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            live = asyncio.run(bridge.scene("表演", level="animation"))
        self.assertEqual(live["animation"]["timeline"], self.r["timeline"])
        self.assertEqual(
            live["animation"]["owners"][self.face]["tracks"],
            self.r["owners"][self.face]["tracks"],
        )

    def test_reject(self):
        for change in (
            lambda r: r["actions"].clear(),
            lambda r: r["timeline"].update(fpsBase=0),
            lambda r: next(iter(r["shapeKeys"].values())).update(basis="无"),
            lambda r: r["owners"][self.face]["tracks"][0]["strips"][0][
                "binding"
            ].update(slot=-999),
        ):
            damaged = copy.deepcopy(self.data)
            change(damaged["animation"])
            with self.assertRaises(ValueError):
                capture.validate(damaged)
