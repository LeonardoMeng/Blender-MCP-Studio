import asyncio
from pathlib import Path
import unittest
from unittest.mock import patch

from blender_mcp_studio import body, outer, outfit, plugins, server, starter
from test_plugins import BIN, PACKS, Folder


def chosen(**values):
    return plugins.options("outfit", values)


class Cut(unittest.TestCase):
    def test_manifest_and_patterns_offer_the_same_choices(self):
        rows = plugins.DATA["plugins"]["outfit"]["options"]
        self.assertEqual({n: set(c) for n, c in outfit.OPTIONS.items()}, {n: set(rows[n]["choices"]) for n in outfit.OPTIONS})

    def test_every_garment_is_symmetric_and_in_one_piece(self):
        points = body.build()["points"]
        near = {(round(x, 4), round(y, 4), round(z, 4)) for x, y, z in points}
        for name, kinds in outfit.OPTIONS.items():
            for kind in set(kinds) - {"none", "skirt"}:
                with self.subTest(name=name, kind=kind):
                    piece = outfit.build(chosen(**{n: "none" for n in outfit.OPTIONS} | {name: kind}))[name]
                    used = {v for f in piece["faces"] for v in f}
                    self.assertEqual(used, {int(v) for v in piece["away"]})
                    self.assertTrue(all(0.01 < gap < 0.08 for gap in piece["away"].values()))
                    spots = {tuple(round(c, 4) for c in points[v]) for v in used}
                    self.assertTrue(all((round(-x, 4) + 0.0, y, z) in near for x, y, z in spots))
                    self.assertEqual(sum(x > 1e-3 for x, _, _ in spots), sum(x < -1e-3 for x, _, _ in spots))

    def test_longer_choices_cover_more(self):
        size = lambda name, kind: len(outfit.build(chosen(**{name: kind}))[name]["faces"])  # noqa: E731
        for name, kinds in dict(top=("sleeveless", "short", "long"), bottom=("shorts", "pants"), socks=("ankle", "knee")).items():
            sizes = [size(name, k) for k in kinds]
            self.assertEqual(sizes, sorted(set(sizes)))

    def test_bad_choices_stop_before_blender(self):
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for bad in ({"top": "cape"}, {"topColor": "red"}, {"hat": "none"}, {n: "none" for n in outfit.OPTIONS}):
                with self.subTest(bad), self.assertRaises(ValueError):
                    starter.install_plugin("a", "outfit", "b", bad)
            for bad in ({"skin": "pink"}, {"hair": "#ffffff"}):
                with self.subTest(bad), self.assertRaises(ValueError):
                    body.build(None, bad)

    def test_faults_are_named(self):
        good = dict(lowest=0, through=0, far=0.05)
        facts = lambda **c: {"outfit": dict(missing=[], loose=[], pieces=dict(top=dict(rest=good, bow=good | c)))}  # noqa: E731
        self.assertEqual(plugins.judge(facts()), [])
        for check, change in (("cover", dict(through=0.5)), ("follow", dict(far=1))):
            self.assertEqual([r["check"] for r in plugins.judge(facts(**change))], [check])

    def test_search_without_a_library_lets_the_client_carry_on(self):
        with patch.object(server.core, "library_path", return_value=Path("/nonexistent/studio.db")):
            found = asyncio.run(server.search_assets("猫耳"))
        self.assertEqual(found["items"], [])
        self.assertIn("choose_body", found["note"])

    def test_tool_text_names_the_real_parameter_ranges(self):
        text = server.choose_body.__doc__
        for name, row in body.STANDARD["parameters"].items():
            with self.subTest(name):
                self.assertRegex(text, rf"{name}\s+{row['min']:g}\s+to\s+{row['max']:g}")


@unittest.skipUnless(BIN, "requires Blender")
class Worn(Folder):
    def test_colors_layout_and_binding(self):
        made = starter.choose_body("chibi", "a", {"height": 1.3}, {"skin": "#ff0000"}, binary=BIN)
        starter.install_plugin("a", "outfit", "b", {"bottom": "skirt", "topColor": "#00ff00"}, binary=BIN)
        again = starter.install_plugin("b", "outfit", "c", {"top": "none", "bottomColor": "#0000ff"}, binary=BIN)
        self.assertEqual(again["replaced"], ["outfit"])
        first, second = self.fixture("clothes", "b"), self.fixture("clothes", "c")
        self.assertEqual(first["skin"]["Body_Skin"], [1, 0, 0, 1])
        self.assertEqual(first["garments"]["top"]["color"], [0, 1, 0, 1])
        self.assertIn("leftLowerArm", first["garments"]["top"]["bones"])
        self.assertIn("leftUpperLeg", first["garments"]["bottom"]["bones"])
        self.assertEqual(set(second["garments"]), {"bottom", "socks", "shoes"})
        for row in first["garments"].values():
            self.assertAlmostEqual(row["weights"][0], 1, places=3)
            self.assertAlmostEqual(row["weights"][1], 1, places=3)
        unit = 1.3 / made["parameters"]["headRatio"]
        checked = outer.check_character("b", binary=BIN)
        for name, spot in first["mounts"].items():
            for layout in (made["layout"], checked["layout"]):
                for a, b in zip(spot, layout["mounts"][name]):
                    self.assertAlmostEqual(a / unit, b, delta=0.01)
        self.assertAlmostEqual(made["layout"]["body"]["head"]["high"][2], 2.5, delta=0.01)

    def test_damage_is_found(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "outfit", "b", binary=BIN)
        for mode, check in (("strip", "installed"), ("unbind", "installed"), ("shrink", "cover")):
            with self.subTest(mode):
                self.fixture(mode, "b", mode)
                found = outer.check_character(mode, binary=BIN)["problems"]
                self.assertEqual({p["check"] for p in found}, {check})

    def test_every_choice_fits_extreme_bodies(self):
        shapes = [
            dict(headRatio=2.0, girth=1.25, hipWidth=1.2, height=0.3, legLength=0.38),
            dict(headRatio=3.5, girth=0.85, height=2.0, legLength=0.5, armLength=1.2),
        ]
        looks = [
            dict(top="long", bottom="pants", socks="knee", shoes="shoes"),
            dict(top="short", bottom="shorts", socks="ankle", shoes="none"),
            dict(top="sleeveless", bottom="skirt", socks="none", shoes="shoes"),
        ]
        for index, shape in enumerate(shapes):
            starter.choose_body("chibi", f"a{index}", shape, binary=BIN)
            for number, look in enumerate(looks):
                with self.subTest(shape=shape, look=look):
                    starter.install_plugin(f"a{index}", "outfit", f"b{index}{number}", look, binary=BIN)


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class Realistic(Folder):
    def test_layout_is_given_and_outfit_is_refused(self):
        made = starter.choose_body("female", "a", binary=BIN)
        self.assertGreater(made["layout"]["mounts"]["hair"][2], 6)
        self.assertLess(made["layout"]["mounts"]["tail"][2], 5)
        with self.assertRaisesRegex(ValueError, "does not support the female"):
            starter.install_plugin("a", "outfit", "b", binary=BIN)
        self.assertFalse(Path(starter.characters_root() / "b.blend").exists())


if __name__ == "__main__":
    unittest.main()
