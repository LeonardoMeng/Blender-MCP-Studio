import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import background, bridge, material_capture as mc

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
WORKER = str(background.WORKER.with_name("_blender_materials.py"))


class Contract(unittest.TestCase):
    def test_revoke_and_link(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            file = base / "a.png"
            file.write_bytes(b"texture")
            link = base / "link.png"
            link.symlink_to(file)
            a = dict(
                kind="image",
                id="a",
                library=None,
                raw="//a.png",
                pathType="relative",
                pattern=False,
                packed=False,
            )
            b = dict(a, id="b", raw="//link.png")

            def permit(path):
                return path == link or "status" not in b

            mc.inspect_files(
                dict(resources=[a, b]), base / "scene.blend", permit, lambda: None
            )
            self.assertEqual(a["status"], "unauthorized")
            self.assertIsNone(a["sha256"])
            self.assertEqual(b["status"], "read_error")
            self.assertIsNone(b["sha256"])

    def test_no_grant(self):
        resource = dict(
            raw="//../private.png",
            id="1",
            kind="image",
            pathType="relative",
            pattern=False,
            packed=False,
            library=None,
            status="unchecked",
        )
        report = dict(resources=[resource])
        with patch.object(
            mc, "directory", side_effect=AssertionError("No filesystem access")
        ):
            mc.inspect_files(report, Path("/models/A.blend"), None, lambda: None)
            self.assertEqual(resource["status"], "unchecked")
            mc.inspect_files(
                report, Path("/models/A.blend"), lambda p: False, lambda: None
            )
            self.assertEqual(resource["status"], "unauthorized")

    def test_linked_basis(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder).resolve()
            path = base / "map.png"
            path.write_bytes(b"texture")
            lib = dict(
                kind="library",
                id="l",
                library=None,
                raw=str(base / "x.blend"),
                pathType="absolute",
                pattern=False,
                packed=False,
            )
            tex = dict(
                lib,
                kind="image",
                id="t",
                library="l",
                raw="//map.png",
                pathType="relative",
            )
            mc.inspect_files(
                dict(resources=[lib, tex]),
                base / "other" / "project.blend",
                lambda p: p == path,
                lambda: None,
            )
            self.assertEqual(tex["status"], "available")
            self.assertEqual(lib["status"], "unauthorized")


@unittest.skipUnless(BIN, "opt-in real Blender")
class Materials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        path = base / "工程.blend"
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
                str(HERE / "material_fixture.py"),
                "--",
                WORKER,
                str(path),
            ],
            check=True,
            timeout=25,
            env={**os.environ, "HOME": str(base)},
        )
        original = path.read_bytes()
        for name in ("删除.png", "链接.blend", "错误.png"):
            (base / name).unlink()
        (base / "错误.png").mkdir()
        cls.base = base
        permitted = {
            base / x for x in ("删除.png", "链接.blend", "错误.png", "保留.png")
        }
        cls.data = background.offline(
            path,
            "材质",
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="materials",
            dependency_allowed=permitted.__contains__,
        )
        if original != path.read_bytes():
            raise AssertionError("Source changed")
        cls.r = cls.data["materials"]

    def check_shader(self, r):
        cube = next(o for o in r["objects"].values() if len(o["slots"]) == 2)
        self.assertIn("布纹", [u["name"] for u in cube["uvLayers"]])
        groups = []
        for slot, expected in zip(cube["slots"], (0.25, 0.75), strict=True):
            m = r["materials"][slot["material"]]
            t = r["trees"][m["tree"]]
            self.assertTrue(t["nodes"][m["outputs"][0]]["is_active_output"])
            self.assertTrue(t["driverHints"][0]["muted"])
            inst = next(n for n in t["nodes"].values() if "group" in n)
            groups.append(inst["group"])
            self.assertEqual(inst["inputs"][0]["default_value"], expected)
        self.assertEqual(groups[0], groups[1])
        tree = r["trees"][groups[0]]
        self.assertEqual(len(tree["links"]), 4)
        self.assertIn("布纹", [n.get("uv_map") for n in tree["nodes"].values()])
        embedded = next(x for x in r["resources"] if x["name"] == "内嵌")
        self.assertEqual(embedded["status"], "packed")
        self.assertEqual(len(embedded["sha256"]), 64)
        self.assertTrue(
            any(
                n.get("image") and n["image"]["id"] == embedded["id"]
                for n in tree["nodes"].values()
            )
        )

    def test_d15(self):
        self.check_shader(self.r)

    def test_d16(self):
        files = {x["raw"]: x for x in self.r["resources"]}
        self.assertEqual(files["//删除.png"]["status"], "missing")
        self.assertEqual(files[str(self.base / "链接.blend")]["status"], "missing")
        self.assertEqual(files["//拒绝.png"]["status"], "unauthorized")
        self.assertEqual(files["//错误.png"]["status"], "read_error")
        self.assertEqual(
            files["//保留.png"]["sha256"],
            hashlib.sha256((self.base / "保留.png").read_bytes()).hexdigest(),
        )

    def test_active(self):
        args = [str(HERE / "structure_upstream.py"), BIN, WORKER]
        with patch.dict(
            os.environ,
            STUDIO_UPSTREAM=sys.executable,
            STUDIO_UPSTREAM_ARGS=json.dumps(args),
        ):
            live = asyncio.run(bridge.scene("材质", level="materials"))
        self.check_shader(live["materials"])

    def test_reject(self):
        for field in ("materials", "trees", "objects", "resources"):
            data = copy.deepcopy(self.data)
            data["materials"][field].clear()
            with self.assertRaises(ValueError):
                mc.validate(data)
