import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import typing
import unittest
from unittest.mock import patch
import zipfile

from blender_mcp_studio import adjust, body, preview, server, starter

BIN = os.getenv("STUDIO_TEST_BLENDER")
# Folder with the four installed packs. They are CC0 but not part of this repository.
PACKS = os.getenv("STUDIO_TEST_PACKS")
HERE = Path(__file__).resolve().parent
ONLY_TALL = ["clap", "salute", "confused", "reject"]


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = dict(
            STUDIO_PACKS=str(self.root / "packs"), STUDIO_CHARACTERS=str(self.root / "characters")
        )
        change = patch.dict(os.environ, env)
        change.start()
        self.addCleanup(change.stop)


class Packs(Folder):
    def archive(self, **changes):
        pack = dict(
            title="Test", url="https://example.com", folder="A[1]/", notice="A[1]/License.txt",
            files=["body.gltf", "T_Eye.png"],
        )  # fmt: skip
        path = self.root / "pack.zip"
        with zipfile.ZipFile(path, "w") as out:
            out.writestr("A[1]/body.gltf", json.dumps({"images": [{"uri": "T_Eye_png.png"}]}))
            out.writestr("A[1]/T_Eye.png", b"x")
            out.writestr("A[1]/License.txt", "CC0")
            out.writestr("../escape.txt", "never unpacked")
        pack["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        change = patch.dict(starter.DATA, packs={"test": pack | changes})
        change.start()
        self.addCleanup(change.stop)
        return path

    def test_install_takes_only_listed_files_and_repairs_texture_names(self):
        path = self.archive()
        self.assertTrue(starter.install(path)["installed"])
        folder = self.root / "packs/test"
        self.assertEqual({p.name for p in folder.iterdir()}, {"body.gltf", "T_Eye.png", "LICENSE.txt"})
        self.assertEqual(json.loads((folder / "body.gltf").read_text())["images"][0]["uri"], "T_Eye.png")
        self.assertFalse(any(self.root.rglob("escape.txt")))
        self.assertEqual(starter.installed(), {"test": True})
        self.assertFalse(starter.install(path)["installed"])

    def test_changed_archive_is_refused(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            starter.install(self.archive(sha256="0" * 64))
        self.assertFalse((self.root / "packs").exists())


class Requests(Folder):
    def test_catalog_is_consistent(self):
        names = {b["name"] for b in body.bones()}
        self.assertLessEqual(set(starter.bones("kaykit").values()), names)
        for rig in starter.DATA["rigs"]:
            rows = starter.bones(rig)
            self.assertEqual(len(set(rows.values())), len(rows))
            self.assertLessEqual({"hips", "head", "rightHand", "leftFoot"}, set(rows.values()))
        self.assertLessEqual(set(starter.DATA["packs"]), set(starter.DATA["sources"]))
        for motion in starter.DATA["motions"].values():
            for pack, file, _ in motion.values():
                self.assertIn(file, starter.DATA["packs"][pack]["files"])
        self.assertTrue(all(p["license"] == "CC0-1.0" for p in starter.DATA["packs"].values()))

    def test_every_motion_is_described_and_offered(self):
        info = starter.DATA["motionInfo"]
        self.assertEqual(set(info), set(starter.DATA["motions"]))
        known = [*info, *starter.DATA["faceMotions"]]
        self.assertEqual(set(starter.DATA["needs"]), set(known))
        rows = [r for r in starter.list_motions()["motions"] if "male" in r["bodies"]]
        self.assertEqual([r["motion"] for r in rows], known)
        self.assertEqual([r["motion"] for r in rows if not r["loop"]], ["jump", "punch", "slash", "hit", "roll", "death", "pickup", "opendoor", "salute", "confused", "reject"])
        # The short arms of the chibi body do not reach far enough for these.
        self.assertEqual([r["motion"] for r in rows if "chibi" not in r["bodies"]], ONLY_TALL)
        self.assertEqual(set(known) - set(starter.able("chibi")), set(ONLY_TALL))
        self.assertEqual(starter.able("female"), known)
        # Nothing is installed in the test folder, so the pages to get the packs are named.
        self.assertTrue(all("itch.io" in u or "3DAssets" in u for r in rows if r["plays"] == "body" for u in r["missingPacks"]))
        self.assertLessEqual(set(known), set(typing.get_args(server.Motion)))

    def test_bad_requests_stop_before_blender(self):
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for args in (
                ("robot", "a"), ("male", "../a"), ("male", "a/b"), ("male", ""), ("male", "a.blend"),
                ("male", "a", {"height": 1}), ("chibi", "a", {"headRatio": 9}),
            ):  # fmt: skip
                with self.subTest(args), self.assertRaises(ValueError):
                    starter.choose_body(*args)
            with self.assertRaisesRegex(ValueError, "itch.io"):
                starter.choose_body("male", "a")
            for motions in ([], ["fly"], ["idle", "idle"]):
                with self.subTest(motions), self.assertRaises(ValueError):
                    starter.apply_motion("a", motions, "b")
            with self.assertRaisesRegex(ValueError, "No character"):
                starter.apply_motion("a", ["idle"], "b")

    def test_adjustments_are_checked_and_filled(self):
        self.assertIsNone(adjust.filled({}))
        self.assertIsNone(adjust.filled(dict(lean=0, left={})))
        wish = adjust.filled(dict(armsOut=5, kneeBend=90, right=dict(armsOut=-3)))
        self.assertEqual((wish["armsOut"], wish["left"], wish["right"]), (5, {}, dict(armsOut=-3)))
        self.assertEqual((wish["kneeBend"], wish["wristTwist"], wish["stride"]), (90, None, 1))
        self.assertEqual(adjust.filled(adjust.Adjust(wristTwist=0))["wristTwist"], 0)
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for wish in ({"walk": dict(speed=0)}, {"walk": dict(arms=3)}, {"run": dict(lean=5)}, {"blink": dict(lean=5)}):
                with self.subTest(wish), self.assertRaises(ValueError):
                    starter.apply_motion("a", ["walk", "blink"], "b", wish)

    def test_warnings_name_the_fault(self):
        good = dict(travel=0.1, lowest=0, loopGap=0, crossingFaces=0, crossingFrame=0, crossingBones=[])
        self.assertEqual(starter.judge(good), [])
        for bad in (dict(travel=0), dict(lowest=-0.1), dict(loopGap=0.1), dict(crossingFaces=0.1)):
            self.assertEqual(len(starter.judge(good | bad)), 1)

    def test_warnings_follow_what_a_motion_is_meant_to_do(self):
        row = dict(travel=0.1, lowest=0, loopGap=0.5, crossingFaces=0.02, crossingFrame=0, crossingBones=[], loop=False)
        self.assertEqual(starter.judge(row | dict(airborne=[[3, 9]]), dict(air=True, crossing=0.05)), [])
        self.assertEqual(starter.judge(row | dict(airborne=[]), dict(air=None, crossing=0.05)), [])
        self.assertIn("never leaves", starter.judge(row | dict(airborne=[]), dict(air=True, crossing=0.05))[0])
        self.assertIn("leaves the floor", starter.judge(row | dict(airborne=[[3, 9]]), dict(crossing=0.05))[0])
        self.assertIn("pass through", starter.judge(row | dict(airborne=[]), dict(loop=False))[0])


@unittest.skipUnless(BIN, "requires Blender")
class WithoutPacks(Folder):
    def test_chibi_needs_no_pack_but_motion_does(self):
        made = starter.choose_body("chibi", "小猫", {"headRatio": 2.0}, binary=BIN)
        self.assertEqual(made["parameters"]["headRatio"], 2.0)
        before = Path(made["file"]).read_bytes()
        with self.assertRaisesRegex(ValueError, "already exists"):
            starter.choose_body("chibi", "小猫", binary=BIN)
        with self.assertRaisesRegex(ValueError, "Mesh2Motion"):
            starter.apply_motion("小猫", ["idle"], "小猫 2", binary=BIN)
        with self.assertRaisesRegex(ValueError, "chibi body cannot play clap, salute.*pickup"):
            starter.apply_motion("小猫", ["idle", "clap", "salute"], "小猫 2", binary=BIN)
        self.assertEqual(Path(made["file"]).read_bytes(), before)
        self.assertEqual(len(list(starter.characters_root().iterdir())), 1)


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class WithPacks(Folder):
    """Real packs. One test per body, so they can run side by side."""

    def run_body(self, kind, parameters=None):
        with patch.dict(os.environ, STUDIO_PACKS=PACKS):
            made = starter.choose_body(kind, kind, parameters, binary=BIN)
            before = Path(made["file"]).read_bytes()
            result = starter.apply_motion(kind, ["idle", "walk", "wave"], "moving", binary=BIN)
            self.assertEqual(Path(made["file"]).read_bytes(), before)
            rig = "studio" if kind == "chibi" else "quaternius"
            clips = {
                m: dict(
                    file=str(Path(PACKS) / v[rig][0] / v[rig][1]),
                    clip=v[rig][2],
                    bones=starter.bones(starter.DATA["sources"][v[rig][0]]),
                )
                for m, v in starter.DATA["motions"].items() if m in ("idle", "walk", "wave")
            }
        for row in result["motions"]:
            with self.subTest(row["motion"]):
                self.assertEqual(row["warnings"], [])
                # Feet reach the floor without lifting the whole clip.
                self.assertLess(abs(row["groundOffset"]), 1e-3)
                self.assertLess(row["legsBent"], 35)
                seen = preview.preview_motion("moving", row["motion"], binary=BIN)
                self.assertEqual(seen["findings"], [])
                self.assertEqual(seen["walking"], row["motion"] == "walk")
                self.assertLess(seen["slide"], 0.005)
        report, request = self.root / "seen.json", self.root / "clips.json"
        request.write_text(json.dumps(clips))
        args = [BIN, "-b", result["file"], "--factory-startup", "--offline-mode"]
        args += ["--python-exit-code", "7", "-P", str(HERE / "starter_fixture.py")]
        subprocess.run([*args, "--", str(request), str(report)], check=True, capture_output=True, timeout=120)
        seen = json.loads(report.read_text())
        self.assertEqual(seen["fps"], 30)
        self.assertEqual(set(seen["actions"]), {"idle", "walk", "wave"})
        self.assertEqual(seen["armatures"], 1)
        self.assertEqual(seen["unpacked"], [])
        if kind != "chibi":
            # The pack keeps the dark color of the eyebrows where other programs do not look.
            self.assertLess(seen["brows"], 0.1)
        opened = {r["motion"]: r["opened"] for r in result["motions"]}
        bent = {r["motion"]: r["legsBent"] for r in result["motions"]}
        lowered = {r["motion"]: r["lowered"] for r in result["motions"]}
        straight = {r["motion"]: r["elbowsStraightened"] for r in result["motions"]}
        if kind == "chibi":
            self.assertLess(max(seen["wrists"].values()), 11)
            self.assertTrue(46 < seen["hang"]["walk"] < 80, seen["hang"])
        else:
            self.assertFalse(any(lowered.values()) or any(straight.values()))
        for motion, limbs in seen["angles"].items():
            for bone, degrees in limbs.items():
                side = "leftArm" if bone.startswith("left") else "rightArm"
                extra = opened[motion].get("legs" if "Leg" in bone else side, 0)
                # Legs leave the source on purpose, but by no more than what is reported.
                extra += bent[motion] if "Leg" in bone else 0
                # So do the relaxed arms of a chibi.
                extra += lowered[motion].get(side, 0) if "Arm" in bone else 0
                extra += straight[motion] if "LowerArm" in bone else 0
                with self.subTest(motion=motion, bone=bone):
                    self.assertLess(degrees, extra + 1)
        # Relaxed hands, not the fists of a fighting stance.
        self.assertTrue(5 < seen["fingers"]["idle"] < 60, seen["fingers"])
        if kind == "chibi":  # The source of this wave has no fingers
            self.assertLess(seen["fingers"]["wave"], 1)
        return result

    def run_game(self, kind, motions):
        """Motions that jump, fall or play once."""
        info = starter.DATA["motionInfo"]
        with patch.dict(os.environ, STUDIO_PACKS=PACKS):
            starter.choose_body(kind, kind, binary=BIN)
            result = starter.apply_motion(kind, motions, "moving", binary=BIN)
        for row in result["motions"]:
            name = row["motion"]
            with self.subTest(name):
                self.assertEqual(row["warnings"], [])
                self.assertEqual(row["loop"], info[name]["loop"])
                self.assertGreater(row["lowest"], -1e-3)
                self.assertLess(abs(row["groundOffset"]), 5e-3)
                seen = preview.preview_motion("moving", name, binary=BIN)
                self.assertEqual(seen["findings"], [])
                self.assertEqual((seen["walking"], seen["loop"]), (name == "run", info[name]["loop"]))
                self.assertLess(seen["slide"], 0.03)
                if not info[name]["loop"]:  # The last pose is shown, because it is not the first one again
                    self.assertEqual(seen["columns"][-1], row["frames"])
        rows = {r["motion"]: r for r in result["motions"]}
        for name in rows.keys() & {"jump"}:
            self.assertEqual(len(rows[name]["airborne"]), 1)
            first, last = rows[name]["airborne"][0]
            self.assertTrue(0 < first < last < rows[name]["frames"])

    def test_male_moves(self):
        self.run_game("male", ["run", "jump", "punch", "slash"])

    def test_male_falls(self):
        self.run_game("male", ["hit", "roll", "death"])

    def test_female_moves(self):
        self.run_game("female", ["run", "jump", "punch", "slash"])

    def test_female_falls(self):
        self.run_game("female", ["hit", "roll", "death"])

    def test_chibi_game(self):
        self.run_game("chibi", ["run", "jump", "punch", "slash", "hit", "roll", "death"])

    def test_male_acts(self):
        self.run_game("male", ["talk", "pickup", "opendoor", *ONLY_TALL])

    def test_female_acts(self):
        self.run_game("female", ["talk", "pickup", "opendoor", *ONLY_TALL])

    def test_chibi_acts(self):
        self.run_game("chibi", ["talk", "pickup", "opendoor"])

    def test_male(self):
        self.run_body("male")

    def test_female(self):
        self.run_body("female")

    def test_chibi(self):
        result = self.run_body("chibi")
        # The large head is in the way of the original wave.
        self.assertGreater(result["motions"][2]["opened"]["rightArm"], 0)

    def measured(self, name, *motions):
        report = self.root / f"{name}.json"
        file = self.root / "characters" / f"{name}.blend"
        args = [BIN, "-b", str(file), "--factory-startup", "--python-exit-code", "7", "-P", str(HERE / "adjust_fixture.py")]
        subprocess.run([*args, "--", str(report), *motions], check=True, capture_output=True, timeout=120)
        return json.loads(report.read_text())

    def test_motions_can_be_adjusted(self):
        with patch.dict(os.environ, STUDIO_PACKS=PACKS):
            starter.choose_body("male", "a", binary=BIN)
            starter.apply_motion("a", ["walk", "run"], "plain", binary=BIN)
            wishes = dict(
                walk=dict(armsOut=15, armsForward=20, armSwing=0.3, fingerBend=0, stride=0.7, speed=0.5, shoulderFollow=1),
                run=dict(lean=-12, elbowBend=0.5, kneeBend=80, bounce=0.3, chestTwist=20),
            )
            rows = starter.apply_motion("a", ["walk", "run"], "b", wishes, binary=BIN)["motions"]
            seen = preview.preview_motion("b", "walk", binary=BIN)
        self.assertEqual([r["warnings"] for r in rows], [[], []])
        self.assertEqual(seen["findings"], [])
        self.assertLess(seen["slide"], 0.005)
        (old, new) = (self.measured(n, "walk", "run") for n in ("plain", "b"))
        change = lambda motion, key, kind: new[motion][key][kind] - old[motion][key][kind]  # noqa: E731
        share = lambda motion, key, kind: new[motion][key][kind] / old[motion][key][kind]  # noqa: E731
        self.assertAlmostEqual(change("walk", "out", "mean"), 15, delta=6)
        self.assertAlmostEqual(change("walk", "ahead", "mean"), 20, delta=6)
        self.assertLess(share("walk", "ahead", "range"), 0.75)
        self.assertLess(new["walk"]["finger"]["high"], 3)
        self.assertAlmostEqual(share("walk", "step", "range"), 0.7, delta=0.08)
        self.assertAlmostEqual(new["walk"]["frames"] / old["walk"]["frames"], 2, delta=0.05)
        self.assertAlmostEqual(change("run", "lean", "mean"), -9, delta=4)
        self.assertAlmostEqual(share("run", "elbow", "mean"), 0.5, delta=0.1)
        self.assertLess(change("run", "knee", "high"), -10)
        self.assertLess(share("run", "hips", "range"), 0.7)
        self.assertAlmostEqual(new["run"]["together"] - old["run"]["together"], 40, delta=12)
        self.assertAlmostEqual(share("run", "swing", "range"), 1, delta=0.15)
        # The shoulder rolls forward with the arm.
        self.assertGreater(new["walk"]["pitch"]["mean"], 5)
        self.assertAlmostEqual(new["walk"]["roll"]["mean"], -new["walk"]["pitch"]["mean"], delta=2)
        # The result tells the same as the bones.
        self.assertAlmostEqual(rows[1]["pose"]["left"]["kneeBend"][1], new["run"]["knee"]["high"], delta=2)

    def test_each_arm_can_have_its_own_values(self):
        with patch.dict(os.environ, STUDIO_PACKS=PACKS):
            starter.choose_body("chibi", "a", binary=BIN)
            old = starter.apply_motion("a", ["idle"], "plain", binary=BIN)["motions"][0]
            row = starter.apply_motion("a", ["idle"], "b", {"idle": dict(wristBend=0, wristTwist=0, left=dict(armsOut=10))}, binary=BIN)["motions"][0]
        self.assertEqual(row["warnings"], [])
        # What was opened to keep clear of the body comes on top, and is needed less afterwards.
        moved = {s: row["pose"][s]["armsOut"][1] - row["opened"].get(s + "Arm", 0) for s in ("left", "right")}
        was = {s: old["pose"][s]["armsOut"][1] - old["opened"].get(s + "Arm", 0) for s in ("left", "right")}
        self.assertAlmostEqual(moved["left"] - was["left"], 10, delta=2)
        self.assertAlmostEqual(moved["right"], was["right"], delta=1)
        for side in ("left", "right"):
            self.assertEqual((row["pose"][side]["wristBend"][1], row["pose"][side]["wristTwist"][1]), (0, 0))

    def test_arms_hang_as_in_the_picture(self):
        """Also when the source lets them hang lower."""
        with patch.dict(os.environ, STUDIO_PACKS=PACKS):
            made = starter.choose_body("chibi", "a", binary=BIN)
            mark = "import bpy; next(o for o in bpy.data.objects if 'studio_standard' in o)['studio_arms'] = 40; bpy.ops.wm.save_mainfile()"
            args = [BIN, "-b", made["file"], "--factory-startup", "--python-exit-code", "7", "--python-expr", mark]
            subprocess.run(args, check=True, capture_output=True, timeout=60)
            row = starter.apply_motion("a", ["walk"], "b", binary=BIN)["motions"][0]
        self.assertEqual(row["warnings"], [])
        self.assertTrue(all(-45 < v < -20 for v in row["lowered"].values()) and len(row["lowered"]) == 2, row["lowered"])

    def test_chibi_other_shape(self):
        self.run_body("chibi", dict(headRatio=3.0, height=1.4, armLength=1.1))


if __name__ == "__main__":
    unittest.main()
