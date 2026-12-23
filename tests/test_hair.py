import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from test_outer import BIN, PACKS, Folder

from blender_mcp_studio import face, hair, outer, plugins, starter, strands

ZONES = dict(cap={}, bangs={}, left={}, back={})
FULL = hair.defaults()


def field():
    """A round head on a narrow neck, with arms stretched out like in the rest pose."""
    skull = [[0.5] * 37 for _ in range(72)]
    girth = [[max(0.12, math.sqrt(max(0, 0.25 - (k / 40 - 0.5) ** 2))) for k in range(41)] for _ in range(72)]
    xs, zs = [round(-2 + 0.05 * m, 2) for m in range(81)], [round(0.05 - 0.05 * k, 2) for k in range(30)]
    arm = lambda x, z: abs(x) < 1 and -0.25 <= z <= -0.1  # noqa: E731
    rows = lambda y: [[y if arm(x, z) else None for z in zs] for x in xs]  # noqa: E731
    marks = dict(zip(strands.LENGTHS, (0.55, 0.36, 0.25, 0.13, 0, -0.08, -0.15, -0.4, -0.6, -0.8, -1.1)))
    return strands.Field(0, skull, girth, xs, zs, rows(-0.1), rows(0.1), marks)


def built(**zones):
    return strands.build(field(), strands.full(strands.merge(None, zones), FULL))


def points(made):
    return [p for piece in made["pieces"] for p in piece[0]]


class Strands(unittest.TestCase):
    def closed(self, piece):
        edges = [e for f in piece[1] for e in zip(f, f[1:] + f[:1])]
        known = set(edges)
        self.assertEqual(len(known), len(edges))
        self.assertTrue(all((b, a) in known for a, b in edges))

    def test_every_piece_is_closed_and_faces_outwards(self):
        styles = [
            ZONES | dict(tails=dict(count=2)),
            dict(cap=dict(spikes=1), bangs=dict(sharp=1, part=0.3, sweep=1), left=dict(sharp=1, curl=1), back=dict(layers=3, flip=1)),
            dict(cap=dict(part=0), back=dict(sharp=0, flip=-1, length="hips"), tails=dict(sharp=0, height=0.2)),
        ]
        for style in styles:
            for name, made in built(**style).items():
                with self.subTest(name):
                    for piece in [*made["pieces"], *made["ties"]]:
                        self.closed(piece)
                        self.assertTrue(all(math.isfinite(v) for p in piece[0] for v in p))
                        volume = sum(
                            sum(a * b for a, b in zip(piece[0][f[0]], outer._cross(piece[0][b], piece[0][c])))
                            for f in piece[1] for b, c in zip(f[1:], f[2:])
                        )  # fmt: skip
                        self.assertGreater(volume, 0)

    def test_locks_end_where_they_were_asked_to(self):
        for length in ("brow", "chin", "waist", 1.3):
            want = field().height(length)
            low = min(p[2] for p in points(built(cap={}, back=dict(length=length, flip=0))["back"]))
            self.assertAlmostEqual(low, want, delta=0.06, msg=str(length))

    def test_opening_and_volume_set_the_outline(self):
        for opening in (0.3, 0.42):
            made = built(cap=dict(opening=opening), left=dict(sharp=0, messy=0))
            near = [p[0] for p in points(made["left"]) if abs(p[2] - 0.36) < 0.05 and p[1] < 0]
            self.assertAlmostEqual(min(near), opening, delta=0.05)
        wide = [max(p[0] for p in points(built(cap={}, back=dict(volume=v))["back"])) for v in (0.05, 0.3)]
        self.assertAlmostEqual(wide[1] - wide[0], 0.25, delta=0.05)

    def test_long_hair_passes_the_shoulders(self):
        made = built(cap={}, left=dict(length="chest"), back=dict(length="waist"), tails=dict(count=2, length="waist"))
        for name, side in (("left", -1), ("right", -1), ("back", 1), ("tails", 1)):
            with self.subTest(name):
                hit = [p for p in points(made[name]) if abs(p[0]) < 1 and -0.25 <= p[2] <= -0.1]
                self.assertTrue(hit)
                self.assertTrue(all(p[1] * side >= 0.1 for p in hit))

    def test_a_tail_can_go_without_a_band(self):
        self.assertEqual(len(built(cap={}, tails=dict(count=2))["tails"]["ties"]), 2)
        self.assertEqual(built(cap={}, tails=dict(tie=None))["tails"]["ties"], [])

    def test_right_side_mirrors_the_left_one_until_it_differs(self):
        made = built(cap={}, left=dict(length="chin"))
        for a, b in zip(points(made["left"]), points(made["right"])):
            self.assertEqual(a, [-b[0], *b[1:]])
        spec = strands.merge(dict(cap={}, left=dict(length="chin", locks=3)), dict(right=dict(length="waist")))
        full = strands.full(spec, FULL)
        self.assertEqual((full["right"]["length"], full["right"]["locks"], full["left"]["length"]), ("waist", 3, "chin"))
        self.assertIsNone(strands.full(spec | dict(right=None), FULL)["right"])

    def test_every_lock_has_a_middle_line_for_later_bones(self):
        for piece in built(**ZONES)["back"]["pieces"]:
            heights = [p[2] for p in piece[2] if p[2] < 0.9]
            self.assertGreater(len(heights), 8)
            self.assertEqual(heights, sorted(heights, reverse=True))


class Requests(unittest.TestCase):
    view = dict(view="front", file="/x.png", box=[0, 0, 200, 200], top=10, chin=110, hair=["#aa5533"], other=["#ffeedd"])

    def test_bad_requests_stop_before_blender(self):
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for bad in (
                dict(back=dict(length="moon")), dict(back=dict(locks=0)), dict(crown={}), dict(cap=None),
                dict(cap=dict(volume=9)), dict(color="red"),
            ):  # fmt: skip
                with self.subTest(bad), self.assertRaises(ValueError):
                    hair.make_hair("a", bad, "b")
            with patch.object(hair, "picture", side_effect=Path):
                for change in (dict(chin=20), dict(box=[200, 0, 10, 200]), dict(other=["#AA5533"]), dict(top=300)):
                    with self.subTest(change), self.assertRaises(ValueError):
                        hair.compare_hair("a", [self.view | change])
                with self.assertRaisesRegex(ValueError, "Two references"):
                    hair.compare_hair("a", [self.view, self.view])
            for file in ("/etc/passwd", "../x.png", "/none.png"):
                with self.subTest(file), self.assertRaises(ValueError):
                    hair.compare_hair("a", [self.view | dict(file=file)])

    def test_a_wide_opened_arm_is_mentioned(self):
        row = dict(travel=1, lowest=0, loopGap=0, crossingFaces=0)
        self.assertEqual(starter.judge(row | dict(opened=dict(rightArm=32, legs=60))), [])
        self.assertIn("gesture", starter.judge(row | dict(opened=dict(rightArm=56)))[0])

    def test_only_hairstyles_can_show_scalp(self):
        spots = [dict(share=0.05, at=[0, 0, 1])]
        self.assertEqual(outer.bald(None), [])
        self.assertEqual(outer.bald(dict(covered=0.3, bare=0.7, spots=spots)), [])
        self.assertEqual(outer.bald(dict(covered=1, bare=0, spots=[])), [])
        self.assertEqual(outer.bald(dict(covered=0.95, bare=0.05, spots=spots))[0]["check"], "scalp")

    def test_blush_is_optional(self):
        self.assertEqual(plugins.options("expression")["blushColor"], "none")
        for bad in (dict(eyeColor="none"), dict(blushColor="pink")):
            with self.assertRaises(ValueError):
                plugins.options("expression", bad)
        plain, rosy = face.build(), face.build(True)
        self.assertNotIn("blushColor", plain["materials"])
        self.assertEqual(rosy["points"][: len(plain["points"])], plain["points"])
        self.assertEqual({len(k) for k in rosy["keys"].values()}, {len(rosy["points"])})


@unittest.skipUnless(BIN, "requires Blender")
class Worn(Folder):
    def test_zones_change_alone_and_motions_stay(self):
        starter.choose_body("chibi", "a", binary=BIN)
        first = hair.make_hair("a", ZONES | dict(color="#aa5533"), "b", binary=BIN)
        self.assertLess(first["scalp"]["bare"], 0.005)
        self.assertTrue(Path(first["preview"]).read_bytes().startswith(b"\x89PNG"))
        ear = dict(name="ear", mount="leftTopEar", mirror=True, shapes=[dict(type="ball", radii=[0.1] * 3)])
        outer.attach_parts("b", [ear], "c", binary=BIN)
        second = hair.make_hair("c", dict(bangs=dict(length="eyes"), back=None, guessed=["left"]), "d", binary=BIN)
        self.assertEqual((second["hair"]["bangs"]["length"], second["hair"]["back"]), ("eyes", None))
        self.assertEqual(second["hair"]["color"], "#aa5533")
        self.assertTrue(any("left" in n for n in second["notes"]))
        result = outer.check_character("d", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])
        names = {p["name"] for p in result["parts"]}
        self.assertEqual(names, {"ear", "hair cap", "hair bangs", "hair left", "hair right"})

    def test_a_picture_of_the_same_hair_matches_and_a_changed_zone_is_named(self):
        starter.choose_body("chibi", "a", binary=BIN)
        spec = ZONES | dict(color="#aa5533")
        hair.make_hair("a", spec, "b", binary=BIN)
        self.look("photo", self.root / "photo.png", starter._character("b", new=False))
        size = json.loads((self.root / "photo.png.json").read_text())
        view = dict(
            view="front", file=str(self.root / "photo.png"), box=[0, 0, 600, 600], top=size["top"], chin=size["chin"],
            hair=["#aa5533"], other=["#ffeedd"], background="#ffffff",
        )  # fmt: skip
        same = hair.compare_hair("b", [view], binary=BIN)
        self.assertGreater(same["views"][0]["match"], 0.93)
        self.assertEqual(same["views"][0]["redo"], [])
        self.assertEqual(len(same["notes"]), 2)
        for change, zone in ((dict(bangs=dict(length="mouth")), "bangs"), (dict(tails=dict(count=2)), "tails")):
            with self.subTest(zone):
                off = hair.make_hair("b", change, f"c {zone}", [view], binary=BIN)["views"][0]
                self.assertEqual(off["redo"][0]["zone"], zone)
                self.assertGreater(off["redo"][0]["extra"], off["redo"][0]["missing"])
        with self.assertRaisesRegex(ValueError, "outside the picture"):
            hair.compare_hair("b", [view | dict(box=[0, 0, 900, 600])], binary=BIN)

    def test_scalp_between_free_locks_is_found_and_a_cap_hides_it(self):
        starter.choose_body("chibi", "a", binary=BIN)
        # A shell with an open strip over the crown
        shell = [dict(type="ball", center=[x, 0.0, -0.42], radii=[0.4, 0.62, 0.6]) for x in (-0.44, 0.44)]
        outer.attach_parts("a", [dict(name="hair shell", mount="hair", shapes=shell)], "b", binary=BIN)
        found = [w for w in outer.check_character("b", binary=BIN)["warnings"] if w["check"] == "scalp"]
        self.assertEqual(len(found), 1)
        made = hair.make_hair("b", dict(cap={}), "c", binary=BIN)
        self.assertEqual(made["otherHair"], ["hair shell"])
        checks = [w["check"] for w in outer.check_character("c", binary=BIN)["warnings"]]
        self.assertNotIn("scalp", checks)

    def test_blush_passes_the_face_checks(self):
        starter.choose_body("chibi", "a", binary=BIN)
        made = starter.install_plugin("a", "expression", "b", dict(blushColor="#f4a9a8"), binary=BIN)
        self.assertIn("expression", made["installed"])


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class OnEveryBody(Folder):
    def run_body(self, kind):
        starter.choose_body(kind, "a", binary=BIN)
        # Rigid hair below the chin meets the broad shoulders of the male body in a wave.
        length = "chin" if kind == "male" else "neck"
        made = hair.make_hair("a", ZONES | dict(back=dict(length=length)), "b", binary=BIN)
        self.assertLess(made["scalp"]["bare"], 0.005)
        starter.apply_motion("b", ["idle", "wave"], "c", binary=BIN)
        result = outer.check_character("c", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])

    def test_male(self):
        self.run_body("male")

    def test_female(self):
        self.run_body("female")

    def test_chibi(self):
        self.run_body("chibi")


if __name__ == "__main__":
    unittest.main()
