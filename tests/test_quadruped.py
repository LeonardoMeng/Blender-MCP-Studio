import json
import math
from pathlib import Path
import struct
import typing
import unittest

from test_outer import BIN, Folder
from test_shaping import LOCKED, png

from blender_mcp_studio import body_check, export, hair, outer, plan, preview, quadruped, server, shaping, starter

# A plain animal in one skin, thicker than the guide body, with a head, ears and a collar.
ANIMAL = """
b, H = studio.bone, studio.height
pieces = [studio.tube([b('chest')[1], b('spine')[0], b('hips')[0]], .36 * H, sides=40)]
pieces += [studio.ball(b(n)[k], .17 * H) for n, k in (('chest', 1), ('hips', 0))]
pieces += [studio.tube([b('neck')[0], b('neck')[1]], .24 * H), studio.tube([b(f'tail{i}')[0] for i in range(1, 8)], .08 * H)]
for s in ('left', 'right'):
    for names in (('UpperArm', 'LowerArm', 'Hand', 'Fingers'), ('UpperLeg', 'LowerLeg', 'Foot', 'Toes')):
        path = [b(s + n)[0] for n in names]
        path[-1][2] = .045 * H
        pieces += [studio.tube(path, [.14 * H, .12 * H, .1 * H, .06 * H]), studio.ball(path[-1], (.06 * H, .07 * H, .045 * H))]
coat = lambda p: studio.mix('#ffffff', '#d08040', p[:, 2] / H)
skin = studio.melt(pieces, H / 70)
studio.part('Coat', [studio.dye(skin, coat)], wear='body')
studio.part('Head', studio.ball((0, b('head')[1][1], H - studio.head / 2), studio.head / 2), '#d08040', on='hair')
for s in ('left', 'right'):
    studio.part(s + ' ear', studio.tube([b(s + 'Ear')[0], b(s + 'Ear')[1]], [.1 * H, 0]), '#d08040', on=s + 'TopEar')
print(len(skin.points))
"""
SIDE = dict(view="side", box=(0, 0, 200, 300), middle=100)


class Standard(unittest.TestCase):
    def test_every_animal_stands_on_a_whole_skeleton(self):
        for kind in quadruped.KINDS:
            with self.subTest(kind):
                data = quadruped.plan(kind)
                bones = {b["name"]: b for b in data["bones"]}
                self.assertEqual([b["name"] for b in data["bones"]], [n for n, _ in quadruped.bones()])
                for name, bone in bones.items():
                    self.assertGreater(math.dist(bone["head"], bone["tail"]), 1e-3)
                    if bone["parent"]:
                        self.assertIn(bone["parent"], bones)
                    if name.startswith("left"):
                        other = bones["right" + name[4:]]
                        self.assertEqual(bone["head"][0], -other["head"][0])
                # Knees point forward, hocks and elbows back
                y = {n: b["head"][1] for n, b in bones.items()}
                self.assertLess(y["leftLowerLeg"], y["leftUpperLeg"])
                self.assertGreater(y["leftFoot"], y["leftLowerLeg"])
                self.assertGreater(y["leftLowerArm"], y["leftUpperArm"])
                self.assertEqual(set(data["mounts"]), set(quadruped.MOUNTS))
                self.assertAlmostEqual(y["leftFingers"] + y["leftToes"], 0, delta=0.05)

    def test_wrong_values_are_refused(self):
        for values in (
            dict(height=9), dict(legs=1), dict(height=True), dict(headSize="big"), dict(backHeight=0.4, legLength=0.4),
            dict(bodyLength=0.5, stance=1.0), dict(tailLength=2.0, tailAngle=-90, tailCurl=0),
        ):  # fmt: skip
            with self.subTest(values), self.assertRaises(ValueError):
                quadruped.plan("cat", values)
        with self.assertRaisesRegex(ValueError, "skin"):
            quadruped.colors(dict(fur="#ffffff"))

    def test_animals_are_offered_with_their_own_motions(self):
        rows = {(r["motion"], r["bodies"][0]): r for r in starter.list_motions()["motions"]}
        for name in quadruped.MOTIONS:
            self.assertEqual(rows[name, "cat"]["bodies"], list(quadruped.KINDS))
            self.assertIn(name, typing.get_args(server.Motion))
        self.assertLessEqual(set(quadruped.MOUNTS), set(outer.MOUNTS))
        self.assertIsNone(plan._ears("none", "dog", True))
        self.assertIn("make them", plan._ears("shown", "dog", True))

    def test_checks_follow_the_standard_of_the_file(self):
        form = body_check._spec("studio-quadruped/cat@1.0.0")
        self.assertIn("tail7", {b["name"] for b in form["bones"]})
        self.assertEqual(form["poses"], quadruped.STANDARD["poses"])
        self.assertNotIn("tail7", {b["name"] for b in body_check._spec("studio-chibi@1.0.0")["bones"]})

    def test_advice_names_the_size_of_the_head(self):
        sheet = dict(file="/a.png", crown=0, chin=50, floor=100, views=[SIDE])
        note = shaping._proportions(sheet, dict(chin=0.7, animal=True))
        self.assertIn("headSize 0.50", note[0])
        self.assertIn("headRatio 2.00", shaping._proportions(sheet, dict(chin=0.7))[0])

    def test_paws_have_names_in_findings(self):
        steps = [dict(leftFront=[0.02, 0], rightFront=None, leftHind=None, rightHind=None)] * 5
        data = dict(range=[0, 5], hits=[], plays="body", hands=[], steps=steps, speed=(0, 0), lowest=dict.fromkeys(preview.PAWS, 0), animal=True)
        self.assertIn("The left front paw", preview.judge(data)[0]["detail"])
        self.assertEqual(preview.judge(data | dict(slides=True)), [])


@unittest.skipUnless(BIN and LOCKED, "requires Blender and a way to lock scripts in")
class Living(Folder):
    def make(self, kind, **values):
        starter.choose_body(kind, "a", values, visible=False, binary=BIN)
        return shaping.shape_character("a", "b", ANIMAL, binary=BIN)

    def lives(self, kind, **values):
        made = self.make(kind, **values)
        self.assertFalse(any(p["unweighted"] for p in made["parts"]))
        rows = starter.apply_motion("b", list(quadruped.MOTIONS), "c", binary=BIN)["motions"]
        for row in rows:
            with self.subTest(row["motion"]):
                self.assertEqual(row["warnings"], [])
                self.assertLess(row["unreached"], 0.01)
        for name in ("walk", "jump", "lieDown"):
            seen = preview.preview_motion("c", name, binary=BIN)
            self.assertEqual([f for f in seen["findings"] if f["check"] != "crossing"], [])
            self.assertEqual(seen["walking"], name == "walk")
        self.assertEqual(outer.check_character("c", binary=BIN)["problems"], [])

    def test_a_cat_lives(self):
        self.lives("cat")

    def test_a_dog_lives(self):
        self.lives("dog")

    def test_a_small_dog_with_a_long_body_lives(self):
        self.lives("dog", legLength=0.25, backHeight=0.62, bodyLength=1.6, stance=1.2, height=0.3)

    def test_what_is_made_for_people_is_refused(self):
        self.make("cat")
        for call, words in (
            (lambda: starter.apply_motion("b", ["wave"], "x", binary=BIN), "cannot play wave"),
            (lambda: starter.install_plugin("b", "expression", "x", binary=BIN), "cat"),
            (lambda: hair.make_hair("b", dict(color="#000000"), "x", binary=BIN), "made for people"),
            (lambda: export.export_character("b", "vrm", author="me", binary=BIN), "human body"),
            (lambda: outer.attach_parts("b", [dict(name="bag", mount="leftGrip", shapes=[dict(type="ball", radii=[1, 1, 1])])], "x", binary=BIN), "no mount leftGrip"),
            (lambda: shaping.shape_character("b", "x", "studio.part('S', studio.ball((0,0,.2), .1), wear='body', hang=True)", binary=BIN), "made for people"),
        ):  # fmt: skip
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                call()
        self.assertFalse((self.root / "characters" / "x.blend").exists())

    def test_the_unseen_body_is_laid_over_the_picture_and_the_file_keeps_its_motions(self):
        starter.choose_body("cat", "a", visible=False, binary=BIN)
        sheet = dict(file=png(self.root / "a.png"), crown=40, chin=136, floor=280, views=[SIDE])
        seen = shaping.compare_character("a", sheet, binary=BIN)
        self.assertGreater(seen["views"][0]["guide"], 0.05)
        self.assertTrue(Path(seen["preview"]).is_file())
        shaping.shape_character("a", "b", ANIMAL, binary=BIN)
        starter.apply_motion("b", ["walk", "sit"], "c", binary=BIN)
        file = Path(export.export_character("c", binary=BIN)["file"]).read_bytes()
        size = struct.unpack("<I", file[12:16])[0]
        tree = json.loads(file[20 : 20 + size])
        self.assertEqual({a["name"] for a in tree["animations"]}, {"walk", "sit"})
        self.assertLessEqual({"tail7", "leftEar", "leftFingers"}, {n.get("name") for n in tree["nodes"]})


if __name__ == "__main__":
    unittest.main()
