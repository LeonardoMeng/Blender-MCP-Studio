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

from blender_mcp_studio import background, bridge, rig_capture

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
WORKER = str(background.WORKER.with_name("_blender_rig.py"))


class Contract(unittest.TestCase):
    def test_incomplete(self):
        for bad in ({}, {"rig": {}}, None):
            with self.assertRaises(ValueError):
                rig_capture.validate(bad)

    def test_scope(self):
        with self.assertRaises(ValueError):
            asyncio.run(bridge.scene(level="rig", object_name="Cube"))


@unittest.skipUnless(BIN, "opt-in real Blender")
class Rig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "骨架.blend"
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
                str(HERE / "rig_fixture.py"),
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
            path, "绑定", allowed=lambda: True, trusted=True, binary=BIN, level="rig"
        )
        if original != path.read_bytes():
            raise AssertionError("Source changed")
        cls.ids = {
            v["name"]: k
            for k, v in cls.data["graph"]["nodes"].items()
            if v["kind"] == "OBJECT"
        }
        cls.r = cls.data["rig"]

    def test_d10(self):
        body = self.ids["人体"]
        control = body + "/控制"
        bones = self.r["bones"]
        self.assertTrue(bones[body + "/腿"]["deform"])
        self.assertFalse(bones[control]["deform"])
        self.assertNotEqual(bones[control]["rest"], bones[control]["pose"])
        self.assertIn("控件", bones[control]["collections"])
        self.assertIn("ikTarget", bones[control]["controllerEvidence"])
        c = self.r["constraints"]
        self.assertEqual(
            [x["type"] for x in c],
            [
                "IK",
                "COPY_LOCATION",
                "COPY_ROTATION",
                "COPY_TRANSFORMS",
                "CHILD_OF",
                "TRACK_TO",
                "LIMIT_LOCATION",
                "LIMIT_ROTATION",
                "LIMIT_SCALE",
                "STRETCH_TO",
                "TRANSFORM",
            ],
        )
        self.assertEqual(c[0]["owner"], body + "/腿")
        self.assertEqual(c[0]["targets"][0]["bone"], control)
        self.assertEqual(c[0]["influence"], 0.75)
        self.assertTrue(c[1]["muted"])
        self.assertEqual((c[1]["ownerSpace"], c[1]["targetSpace"]), ("LOCAL", "POSE"))

    def test_driver(self):
        d = self.r["drivers"][0]
        self.assertEqual(
            (d["type"], d["expression"], d["path"]), ("SCRIPTED", "1 + factor", "scale")
        )
        self.assertTrue(d["muted"])
        t = d["variables"][0]["targets"][0]
        self.assertEqual((t["source"]["id"], t["path"]), (self.ids["人体"], '["开关"]'))
        self.assertEqual(d["verification"], "unverified")

    def test_d11(self):
        users = self.r["weightedMeshes"]
        skirt = self.ids["裙装"]
        self.assertEqual(
            set(users[self.ids["人体"] + "/髋"]), {self.ids["身体"], skirt}
        )
        self.assertEqual(users[self.ids["裙骨"] + "/末端"], [skirt])
        self.assertEqual(len(users), 2)
        self.assertEqual(
            self.r["groups"][skirt]["weights"]["髋"], [[0, 0.75], [1, 0.75]]
        )

    def test_d13(self):
        owners = {self.ids[n] for n in ("裙骨", "附加甲", "附加乙")}
        self.assertEqual(
            {
                a["child"]
                for a in self.r["attachments"]
                if a["parent"]["bone"] == self.ids["人体"] + "/髋"
            },
            owners,
        )
        self.assertEqual(len(owners), 3)
        for owner in owners:
            self.assertEqual(self.r["bones"][owner + "/末端"]["parent"], owner + "/根")

    def test_active(self):
        args = [str(HERE / "structure_upstream.py"), BIN, WORKER]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            live = asyncio.run(bridge.scene("绑定", level="rig"))
        self.assertEqual(live["rig"]["weightedMeshes"], self.r["weightedMeshes"])
        self.assertEqual(live["rig"]["constraints"], self.r["constraints"])

    def test_reject(self):
        for mutate in (
            lambda r: r["attachments"].pop(),
            lambda r: r["bones"][self.ids["裙骨"] + "/末端"].update(
                parent=self.ids["附加甲"] + "/根"
            ),
            lambda r: r["constraints"][0].update(index=3),
            lambda r: r["groups"][self.ids["身体"]]["weights"]["髋"].append([3, 0.7]),
            lambda r: r["drivers"][0].update(verification="verified"),
            lambda r: r["skins"][0].update(mapping={"髋": "wrong"}),
        ):
            damaged = copy.deepcopy(self.data)
            mutate(damaged["rig"])
            with self.assertRaises(ValueError):
                rig_capture.validate(damaged)
