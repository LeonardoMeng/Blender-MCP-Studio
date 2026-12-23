import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import face, outer, plugins, starter

BIN = os.getenv("STUDIO_TEST_BLENDER")
PACKS = os.getenv("STUDIO_TEST_PACKS")
HERE = Path(__file__).resolve().parent


class Manifest(unittest.TestCase):
    def test_every_entry_is_complete_and_backed_by_code(self):
        data = plugins.DATA
        for uid, row in data["plugins"].items():
            with self.subTest(uid):
                self.assertLessEqual(set(row["provides"]), set(data["capabilities"]))
                self.assertLessEqual(set(row["bodies"]), set(data["bodies"]))
                self.assertTrue(row["useWhen"])
                self.assertTrue(all(r["supported"] or r["reason"] for r in row["bodies"].values()))
                plugins.order(uid)
                if plugins.ready(uid):
                    self.assertTrue(row["checks"] and row["version"])
                    for table in (plugins.BUILD, plugins.NAMES, plugins.JUDGES):
                        self.assertIn(uid, table)
        self.assertEqual(set(data["bodies"]), set(starter.DATA["bodies"]))
        motions = {*starter.DATA["motions"], *starter.DATA["faceMotions"]}
        self.assertEqual(set(starter.DATA["needs"]), motions)
        for needs in starter.DATA["needs"].values():
            self.assertLessEqual(set(needs), set(data["capabilities"]))

    def test_dependencies_come_first_and_circles_are_refused(self):
        self.assertEqual(plugins.order("lipSync"), ["expression", "lipSync"])
        rows = {n: dict(requires=r) for n, r in dict(a=["b", "c"], b=["d"], c=["d"], d=[]).items()}
        with patch.dict(plugins.DATA, plugins=rows):
            self.assertEqual(plugins.order("a"), ["d", "b", "c", "a"])
        for bad in (dict(a=["b"], b=["a"]), dict(a=["x"])):
            with patch.dict(plugins.DATA, plugins={n: dict(requires=r) for n, r in bad.items()}):
                with self.subTest(bad), self.assertRaises(RuntimeError):
                    plugins.order("a")

    def test_advice_names_the_plugin_or_says_there_is_none(self):
        advice = lambda cap, body: plugins.advise("a", {"smile": [cap]}, body)  # noqa: E731
        self.assertIn("plugin='expression'", advice("expression", "chibi"))
        self.assertIn("does not support the male", advice("expression", "male"))
        self.assertIn("not available yet", advice("lipSync", "chibi"))
        self.assertIn("No plugin", advice("bodyMotion", "chibi"))

    def test_bad_requests_stop_before_blender(self):
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for args in (("wings",), ("lipSync",), ("expression", {"hair": "#ffffff"}), ("expression", {"eyeColor": "blue"})):
                with self.subTest(args), self.assertRaises(ValueError):
                    starter.install_plugin("a", args[0], "b", *args[1:])


class Drawn(unittest.TestCase):
    def test_all_expressions_share_vertices_and_faces_look_forward(self):
        data = face.build()
        self.assertTrue(all(len(p) == len(data["points"]) for p in data["keys"].values()))
        for name, points in {"neutral": data["points"], **data["keys"]}.items():
            for a, b, c, d in data["faces"]:
                # Seen from the front, X runs to the viewer's right, so this winding faces them.
                (ax, az), (bx, bz), (cx, cz) = (points[i] for i in (a, b, c))
                self.assertGreater((bx - ax) * (cz - az) - (bz - az) * (cx - ax), 0, name)

    def test_held_expression_and_blink_add_up_to_closed(self):
        data = face.build()
        start, end = data["eyes"]["left"]
        opening = lambda p: max(z for _, z in p) - min(z for _, z in p)  # noqa: E731
        for name in ("happy", "angry", "sad"):
            share = 1 - data["close"][name]
            rows = zip(data["points"], data["keys"][name], data["keys"]["blink"])
            mixed = [(b[0], h[1] + share * (k[1] - b[1])) for b, h, k in rows][start:end]
            self.assertLess(opening(mixed), 0.2 * opening(data["points"][start:end]))


class Judged(unittest.TestCase):
    def facts(self, **changes):
        eyes = {"blink": (0.1, 0.1), "blinkLeft": (0.1, 1), "blinkRight": (1, 0.1)}
        keys = {
            n: dict(moved=0.1, gap=[0.005, 0.02], eyes=dict(zip(("left", "right"), eyes.get(n, (0.8, 0.8)))))
            for n in plugins.NAMES["expression"]
        }
        for name, change in changes.pop("keys", {}).items():
            keys[name] |= change
        return {"expression": dict(face=True, missing=[], gap=[0.005, 0.02], drift=0, keys=keys) | changes}

    def test_each_fault_is_found_by_its_check(self):
        self.assertEqual(plugins.judge(self.facts()), [])
        cases = [
            ("installed", dict(face=False)),
            ("installed", dict(missing=["blink"])),
            ("surface", dict(gap=[-0.01, 0.02])),
            ("surface", dict(keys=dict(happy=dict(gap=[0.005, 0.3])))),
            ("effect", dict(keys=dict(sad=dict(moved=0)))),
            ("effect", dict(keys=dict(blink=dict(eyes=dict(left=0.6, right=0.1))))),
            ("sides", dict(keys=dict(blinkLeft=dict(eyes=dict(left=0.1, right=0.5))))),
            ("follow", dict(drift=0.1)),
        ]
        for check, change in cases:
            with self.subTest(change):
                self.assertEqual([r["check"] for r in plugins.judge(self.facts(**change))], [check])
        self.assertEqual(len(plugins.judge({"unknown": None})), 1)


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = dict(STUDIO_PACKS=PACKS or str(self.root / "packs"), STUDIO_CHARACTERS=str(self.root / "characters"))
        change = patch.dict(os.environ, env)
        change.start()
        self.addCleanup(change.stop)

    def fixture(self, mode, name, save_as=None):
        target = starter._character(save_as, new=True) if save_as else self.root / f"{name}.json"
        args = [BIN, "-b", str(starter._character(name, new=False)), "--factory-startup", "--offline-mode"]
        args += ["--python-exit-code", "7", "-P", str(HERE / "plugin_fixture.py"), "--", mode, str(target)]
        subprocess.run(args, check=True, capture_output=True, timeout=120)
        return None if save_as else json.loads(target.read_text())


@unittest.skipUnless(BIN, "requires Blender")
class Installed(Folder):
    def test_missing_capability_is_named_and_nothing_is_written(self):
        starter.choose_body("chibi", "a", binary=BIN)
        with self.assertRaisesRegex(ValueError, "install_character_plugin.*expression"):
            starter.apply_motion("a", ["smile"], "b", binary=BIN)
        self.assertEqual([p.name for p in starter.characters_root().iterdir()], ["a.blend"])
        self.assertEqual(starter.list_plugins("a", binary=BIN)["character"]["canInstall"], ["expression", "outfit", "sway"])

    def test_install_animate_and_replace(self):
        made = starter.choose_body("chibi", "a", binary=BIN)
        before = Path(made["file"]).read_bytes()
        starter.install_plugin("a", "expression", "b", binary=BIN)
        self.assertEqual(Path(made["file"]).read_bytes(), before)
        starter.apply_motion("b", ["smile", "blink"], "c", binary=BIN)
        glasses = dict(name="glasses", mount="face", shapes=[dict(type="ball", radii=[0.1, 0.1, 0.1])])
        outer.attach_parts("c", [glasses], "d", binary=BIN)
        again = starter.install_plugin("d", "expression", "e", {"eyeColor": "#00ff00"}, binary=BIN)
        self.assertEqual(again["replaced"], ["expression"])
        self.assertIn("glasses", again["warnings"][0])
        seen = self.fixture("read", "e")
        self.assertEqual((seen["faces"], seen["face"], seen["body"]), (1, "smile", None))
        self.assertEqual(seen["colors"]["Face_eyeColor"], [0, 1, 0, 1])
        self.assertEqual(seen["actions"], ["blink", "smile"])
        self.assertTrue(all(f["values"]["happy"] == 1 for f in seen["frames"]))
        shut = 1 - face.build()["close"]["happy"]
        self.assertAlmostEqual(max(f["values"]["blink"] for f in seen["frames"]), shut, places=3)
        self.assertEqual(seen["frames"][0]["values"]["blink"], 0)

    def test_damage_is_found_and_repaired(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "expression", "b", binary=BIN)
        for mode, check in (("break", "installed"), ("remove", "installed"), ("sink", "surface")):
            with self.subTest(mode):
                self.fixture(mode, "b", mode)
                result = outer.check_character(mode, binary=BIN)
                self.assertEqual({p["check"] for p in result["problems"]}, {check})
        self.assertEqual(starter.list_plugins("break", binary=BIN)["character"]["broken"], ["expression"])
        with self.assertRaisesRegex(ValueError, "install_character_plugin"):
            starter.apply_motion("remove", ["blink"], "x", binary=BIN)
        starter.install_plugin("break", "expression", "fixed", binary=BIN)
        self.assertTrue(outer.check_character("fixed", binary=BIN)["passed"])

    def test_failed_checks_leave_no_file(self):
        starter.choose_body("chibi", "a", binary=BIN)
        with patch.dict(plugins.LIMITS, high=0.001), self.assertRaisesRegex(ValueError, "checks"):
            starter.install_plugin("a", "expression", "b", binary=BIN)
        self.assertFalse((starter.characters_root() / "b.blend").exists())

    def test_other_body_shapes(self):
        shapes = [
            dict(headRatio=2.0, girth=1.25, height=0.3, legLength=0.38),
            dict(headRatio=3.5, girth=0.85, height=2.0, legLength=0.5),
        ]
        for index, shape in enumerate(shapes):
            with self.subTest(shape):
                starter.choose_body("chibi", f"a{index}", shape, binary=BIN)
                starter.install_plugin(f"a{index}", "expression", f"b{index}", binary=BIN)


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class WithPacks(Folder):
    def test_face_plays_with_the_body(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.apply_motion("a", ["idle"], "b", binary=BIN)
        # Installed while a body motion is active.
        starter.install_plugin("b", "expression", "c", binary=BIN)
        made = starter.apply_motion("c", ["wave", "smile"], "d", binary=BIN)
        self.assertEqual(made["active"], dict(body="wave", face="smile"))
        # A later body motion keeps the face motion and fits its length.
        starter.apply_motion("d", ["walk"], "e", binary=BIN)
        for name, motion in (("d", "wave"), ("e", "walk")):
            with self.subTest(name):
                seen = self.fixture("read", name)
                self.assertEqual((seen["body"], seen["face"]), (motion, "smile"))
                frames = seen["frames"]
                self.assertGreater(max(math.dist(f["hand"], frames[0]["hand"]) for f in frames), 0.05)
                self.assertGreater(max(f["values"]["blink"] for f in frames), 0.7)
                self.assertTrue(all(f["values"]["happy"] == 1 for f in frames))
                # The frame after the end is the first one again, for body and face.
                self.assertLess(math.dist(frames[-1]["hand"], frames[0]["hand"]), 0.01)
                self.assertEqual(frames[-1]["values"], frames[0]["values"])
                still = [f["slide"] for f in frames if not f["values"]["blink"]]
                self.assertLess(max(still), 1e-4)
                self.assertTrue(outer.check_character(name, binary=BIN)["passed"])

    def test_realistic_bodies_say_that_expressions_are_unsupported(self):
        for kind in ("male", "female"):
            with self.subTest(kind):
                made = starter.choose_body(kind, kind, binary=BIN)
                self.assertNotIn("expression", made["plugins"])
                self.assertIn("fingers", made["capabilities"])
                for work in (
                    lambda: starter.apply_motion(kind, ["wave", "smile"], "x", binary=BIN),  # noqa: B023
                    lambda: starter.install_plugin(kind, "expression", "x", binary=BIN),  # noqa: B023
                ):
                    with self.assertRaisesRegex(ValueError, f"does not support the {kind}"):
                        work()
        self.assertFalse((starter.characters_root() / "x.blend").exists())


if __name__ == "__main__":
    unittest.main()
