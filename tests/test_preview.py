import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import footing, outer, preview, starter

BIN = os.getenv("STUDIO_TEST_BLENDER")
PACKS = os.getenv("STUDIO_TEST_PACKS")
HERE = Path(__file__).resolve().parent


class Footing(unittest.TestCase):
    def test_even_walk_does_not_slide(self):
        steps = [dict(left=(0, 0.02), right=None)] * 10 + [dict(left=None, right=(0, 0.02))] * 10
        speed = footing.ground(steps)
        self.assertEqual(speed, (0, 0.02))
        rows = footing.contacts(steps, speed)
        self.assertEqual([(r["side"], r["start"], r["end"], r["slide"]) for r in rows], [("left", 0, 10, 0), ("right", 10, 20, 0)])

    def test_slide_counts_the_farthest_distance_and_short_touches_do_not(self):
        steps = [dict(left=(0, 0), right=None)] * 9
        steps[3] = dict(left=(0.1, 0), right=(1, 1))
        steps[4] = dict(left=(-0.1, 0), right=None)
        rows = footing.contacts(steps, footing.ground(steps))
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["slide"], 0.1)

    def test_no_touch_at_all(self):
        self.assertEqual(footing.ground([dict(left=None, right=None)]), (0, 0))
        self.assertEqual(footing.contacts([], (0, 0)), [])


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        change = patch.dict(
            os.environ, STUDIO_CHARACTERS=str(self.root), STUDIO_PACKS=PACKS or str(self.root / "packs")
        )
        change.start()
        self.addCleanup(change.stop)

    def see(self, name, *args, **options):
        path = starter._character(name, new=False)
        before = hashlib.sha256(path.read_bytes()).digest()
        result = preview.preview_motion(name, *args, **options, binary=BIN)
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), before)
        data = Path(result["preview"]).read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG"))
        self.assertEqual(struct.unpack(">I", data[16:20])[0], 196 * len(result["columns"]))
        return result, [f["check"] for f in result["findings"]]


class Requests(Folder):
    def test_bad_requests_stop_before_blender(self):
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for args in (("../a",), ("absent",), ("absent", None, None, None, "tail")):
                with self.subTest(args), self.assertRaises(ValueError):
                    preview.preview_motion(*args)


@unittest.skipUnless(BIN, "requires Blender")
class Faults(Folder):
    def setUp(self):
        super().setUp()
        made = starter.choose_body("chibi", "a", binary=BIN)
        args = [BIN, "-b", "--factory-startup", "--offline-mode", "--python-exit-code", "7"]
        args += ["-P", str(HERE / "preview_fixture.py"), "--", made["file"], str(self.root / "b.blend")]
        subprocess.run(args, check=True, capture_output=True, timeout=60)

    def test_known_faults_are_found_and_clean_motions_are_not_blamed(self):
        self.assertEqual(self.see("b")[0]["motion"], "still")
        for motion, want in dict(still=[], glide=[], slip=["sliding"] * 2, float=["hover"] * 2, clip=["crossing"]).items():
            with self.subTest(motion):
                result, checks = self.see("b", motion)
                self.assertEqual(checks, want)
                self.assertEqual(result["walking"], motion == "glide")
                if motion == "clip":
                    look = result["findings"][0]["look"]
                    self.assertGreater(look["start"], 0)
                    self.assertLess(look["end"], 24)
                    close, again = self.see("b", motion, **look)
                    self.assertEqual(again, ["crossing"])
                    self.assertTrue(all(look["start"] <= f <= look["end"] for f in close["columns"]))
                if motion == "slip":
                    look = result["findings"][0]["look"]
                    self.assertEqual(look["focus"], "feet")
                    self.assertLessEqual(look["start"], 10)
                    self.assertTrue(15 <= look["end"] <= 17)

    def test_refusals_name_the_choices(self):
        with self.assertRaisesRegex(ValueError, "no motion yet"):
            self.see("a")
        with self.assertRaisesRegex(ValueError, "still"):
            self.see("b", "dance")
        for start, end in ((5, 5), (9, 3), (-1, 5), (0, 99)):
            with self.subTest(start), self.assertRaisesRegex(ValueError, "0 to 24"):
                self.see("b", "still", start, end)


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class RealMotions(Folder):
    def test_chibi_with_face_and_parts(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "expression", "b", binary=BIN)
        # A wide bar through the chest, below the arms at rest and in their way in a walk.
        bar = dict(name="bar", mount="back", shapes=[dict(type="ball", radii=[0.5, 0.15, 0.08], center=[0, -0.1, -0.25])])
        outer.attach_parts("b", [bar], "c", binary=BIN)
        starter.apply_motion("c", ["walk", "blink"], "d", binary=BIN)
        result, _ = self.see("d", "blink")
        self.assertEqual((result["plays"], result["focus"]), ("face", "head"))
        # The walk goes on below the face, so only the bar in its way is reported.
        self.assertEqual({f["part"] for f in result["findings"]}, {"bar"})
        # The eyes are shut for a few frames only, in the middle of the motion.
        middle = result["range"][1] // 2
        self.assertTrue(any(abs(f - middle) <= 1 for f in result["columns"]))
        result, checks = self.see("d", "walk")
        self.assertTrue(result["walking"])
        self.assertNotIn("sliding", checks)
        self.assertIn(("crossing", "bar"), [(f["check"], f["part"]) for f in result["findings"]])
        for focus in preview.FOCUS[1:]:
            with self.subTest(focus):
                self.assertEqual(len(self.see("d", "walk", 4, 8, focus)[0]["columns"]), 5)

    def test_realistic_walk_is_clean(self):
        starter.choose_body("female", "a", binary=BIN)
        starter.apply_motion("a", ["walk"], "b", binary=BIN)
        self.assertEqual(self.see("b")[1], [])


if __name__ == "__main__":
    unittest.main()
