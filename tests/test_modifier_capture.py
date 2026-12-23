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

from blender_mcp_studio import background, bridge, modifier_capture

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
WORKER = str(background.WORKER.with_name("_blender_modifiers.py"))


class Contract(unittest.TestCase):
    def test_malformed(self):
        for bad in (None, {}, {"graph": {}, "modifiers": {"value": float("inf")}}):
            with self.assertRaises(ValueError):
                modifier_capture.validate(bad)

    def test_scope(self):
        with self.assertRaises(ValueError):
            asyncio.run(bridge.scene(level="modifiers", object_name="Cube"))


@unittest.skipUnless(BIN, "opt-in real Blender")
class Modifiers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "制作.blend"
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
                str(HERE / "modifier_fixture.py"),
                "--",
                WORKER,
                str(path),
            ],
            check=True,
            timeout=25,
            env={**os.environ, "HOME": str(base)},
        )
        original = path.read_bytes()
        cls.data = background.offline(
            path,
            "制作",
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="modifiers",
        )
        if original != path.read_bytes():
            raise AssertionError("Source changed")
        cls.ids = {
            v["name"]: k
            for k, v in cls.data["graph"]["nodes"].items()
            if v["kind"] == "OBJECT"
        }
        cls.r = cls.data["modifiers"]
        cls.s = cls.r["stacks"]

    def test_d12(self):
        uid = self.ids["模拟裙"]
        c = self.s[uid][0]["cloth"]
        self.assertEqual(c["pin"], dict(index=0, name="腰部", positiveVertices=8))
        self.assertEqual(c["settings"]["quality"], 7)
        self.assertAlmostEqual(c["settings"]["mass"], 0.4)
        self.assertTrue(c["collision"]["use_self_collision"])
        self.assertEqual(c["colliderCandidates"], [self.ids["碰撞代理"]])
        self.assertIn(self.ids["范围外"], self.r["colliders"])
        self.assertEqual(c["cache"]["frame_end"], 81)
        self.assertFalse(c["cache"]["is_baked"] or c["cache"]["is_baking"])
        self.assertEqual(
            self.r["simulationProxies"],
            [dict(owner=self.ids["外裙"], index=0, proxy=uid, bound=True)],
        )

    def test_stack(self):
        stack = self.s[self.ids["外裙"]]
        self.assertEqual(
            [m["type"] for m in stack],
            "SURFACE_DEFORM MIRROR ARRAY SOLIDIFY SUBSURF BEVEL ARMATURE LATTICE CURVE SHRINKWRAP BOOLEAN".split(),
        )
        self.assertEqual(stack[2]["parameters"]["count"], 4)
        self.assertFalse(stack[2]["viewport"])
        self.assertTrue(stack[2]["render"])
        self.assertEqual(stack[-1]["parameters"]["object"]["id"], self.ids["碰撞代理"])

    def test_d14(self):
        a, b = [self.s[self.ids[n]][0] for n in ("甲", "乙")]
        self.assertEqual(a["group"], b["group"])
        groups = self.r["groups"]
        self.assertEqual(len(groups), 2)
        root = groups[a["group"]]
        p = next(s for s in root["interface"] if s["name"] == "尺寸")
        self.assertEqual(p["default_value"], 1.5)
        self.assertEqual(
            [m["inputs"][p["identifier"]]["value"] for m in (a, b)], [2.0, 0.0]
        )
        nested = next(n["group"] for n in root["nodes"].values() if "group" in n)
        self.assertEqual(groups[nested]["name"], "内层")
        for group in groups.values():
            self.assertEqual(len(group["links"]), 3)
            self.assertTrue(any(s["in_out"] == "OUTPUT" for s in group["interface"]))

    def test_active(self):
        args = [str(HERE / "structure_upstream.py"), BIN, WORKER]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            live = asyncio.run(bridge.scene("制作", level="modifiers"))
        r = live["modifiers"]
        self.assertEqual(r["groups"], self.r["groups"])
        self.assertEqual(r["simulationProxies"], self.r["simulationProxies"])
        self.assertFalse(
            r["stacks"][self.ids["模拟裙"]][0]["cloth"]["cache"]["is_baked"]
        )

    def test_reject(self):
        for mutate in (
            lambda r: r["stacks"][self.ids["外裙"]][0].update(index=3),
            lambda r: r["stacks"][self.ids["模拟裙"]][0]["cloth"][
                "colliderCandidates"
            ].append(self.ids["范围外"]),
            lambda r: r["stacks"][self.ids["甲"]][0]["inputs"].clear(),
            lambda r: next(iter(r["groups"].values()))["links"][0].update(
                target=["无", "无"]
            ),
            lambda r: r["groups"].clear(),
        ):
            data = copy.deepcopy(self.data)
            mutate(data["modifiers"])
            with self.assertRaises(ValueError):
                modifier_capture.validate(data)
