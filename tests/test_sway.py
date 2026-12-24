import json
import math
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from test_outer import BIN, HERE, PACKS, TAIL, Folder

from blender_mcp_studio import hair, outer, plugins, starter, swing

LONG = dict(cap={}, bangs={}, left=dict(length="chest"), back=dict(length="chest"), tails=dict(count=2, length="chest"))


def still(count=40, segments=3):
    return [((0.0, 0.0, 0.0), [(0.0, 0.0, -0.3)] * segments) for _ in range(count)]


def nodding(count=40):
    """The root goes from side to side once per loop."""
    return [((0.3 * math.sin(2 * math.pi * i / count), 0.0, 0.0), [(0.0, 0.0, -0.3)] * 3) for i in range(count)]


class Chains(unittest.TestCase):
    def test_nothing_moves_without_a_reason(self):
        rows = swing.simulate(still(), 30, "skirt")
        for row in rows:
            for i, p in enumerate(row):
                self.assertLess(math.dist(p, (0, 0, -0.3 * i)), 1e-6)

    def test_hair_moves_a_little_even_when_the_body_rests(self):
        tips = [r[-1][0] for r in swing.simulate(still(90), 30, "hair")]
        self.assertGreater(max(tips) - min(tips), 0.02)
        more = [r[-1][0] for r in swing.simulate(still(90), 30, "hair", amount="much")]
        self.assertGreater(max(more) - min(more), max(tips) - min(tips))

    def test_tips_arrive_later_and_segments_keep_their_length(self):
        frames = nodding()
        rows = swing.simulate(frames, 30, "tails")
        top = max(range(40), key=lambda i: rows[i][0][0])
        self.assertIn((max(range(40), key=lambda i: rows[i][-1][0]) - top) % 40, range(2, 20))
        for row in rows:
            for a, b in zip(row, row[1:]):
                self.assertAlmostEqual(math.dist(a, b), 0.3, places=5)

    def test_a_loop_meets_its_start_also_when_contact_never_settles(self):
        count = 0

        def restless(frame, index, point):
            nonlocal count
            count += 1
            return swing.add(point, (0.02 * math.sin(count), 0, 0))

        for push in (None, restless):
            rows = swing.simulate(nodding(), 30, "hair", push=push)
            steps = [math.dist(a[-1], b[-1]) for a, b in zip(rows, rows[1:])]
            self.assertLess(math.dist(rows[-1][-1], rows[0][-1]), 1.5 * max(steps) + 0.01)

    def test_chains_stay_out_of_the_body(self):
        wall = lambda frame, index, p: (max(p[0], -0.02), p[1], p[2])  # noqa: E731
        free = min(p[0] for r in swing.simulate(nodding(), 30, "part") for p in r[1:])
        held = swing.simulate([((abs(f[0][0]), 0.0, 0.0), f[1]) for f in nodding()], 30, "part", push=wall)
        self.assertLess(free, -0.2)
        self.assertGreater(min(p[0] for r in held for p in r), -0.08)

    def test_a_segment_never_leaves_its_cone(self):
        way = swing.bounded((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), 2.0, math.radians(30))
        self.assertAlmostEqual(math.sqrt(swing.dot(way, way)), 2.0)
        self.assertAlmostEqual(way[2], -2 * math.cos(math.radians(30)))


class Judged(unittest.TestCase):
    row = dict(swing=0.2, seam=0.0, jump=0.1, jumps="tail")
    facts = dict(stored=True, missing=[], loose=[], shift=0.0, motions=dict(walk=row))

    def test_each_fault_is_found_by_its_check(self):
        self.assertEqual(plugins.judge(dict(sway=self.facts)), [])
        cases = [
            ("installed", dict(stored=False)), ("installed", dict(missing=["x"])), ("installed", dict(loose=["hair"])),
            ("rest", dict(shift=0.1)), ("swing", dict(motions=dict(walk=self.row | dict(swing=0)))),
            ("swing", dict(motions=dict(walk=self.row | dict(seam=0.1)))),
            ("swing", dict(motions=dict(walk=self.row | dict(jump=0.9)))),
        ]  # fmt: skip
        for check, change in cases:
            with self.subTest(change):
                self.assertEqual([r["check"] for r in plugins.judge(dict(sway=self.facts | change))], [check])

    def test_options(self):
        self.assertEqual(plugins.options("sway", dict(extra="ribbon, 辫子"))["extra"], "ribbon, 辫子")
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for bad in (dict(extra=""), dict(extra="x" * 300), dict(amount="wild"), dict(tail="spin")):
                with self.subTest(bad), self.assertRaises(ValueError):
                    starter.install_plugin("a", "sway", "b", bad)


class Look(Folder):
    def sway(self, mode, name, target):
        args = [BIN, "-b", str(starter._character(name, new=False)), "--factory-startup", "--offline-mode"]
        args += ["--python-exit-code", "7", "-P", str(HERE / "sway_fixture.py"), "--", mode, str(target)]
        subprocess.run(args, check=True, capture_output=True, timeout=120)
        return json.loads(Path(target).read_text()) if mode == "read" else None


@unittest.skipUnless(BIN, "requires Blender")
class Installed(Look):
    def test_nothing_to_swing_and_unknown_names_are_refused(self):
        starter.choose_body("chibi", "a", binary=BIN)
        hair.make_hair("a", dict(cap={}, back=dict(length="chin")), "b", binary=BIN)
        with self.assertRaisesRegex(ValueError, "long enough"):
            starter.install_plugin("b", "sway", "c", binary=BIN)
        outer.attach_parts("b", [TAIL], "d", binary=BIN)
        with self.assertRaisesRegex(ValueError, "wing"):
            starter.install_plugin("d", "sway", "c", dict(extra="wing"), binary=BIN)
        made = starter.install_plugin("d", "sway", "e", binary=BIN)
        self.assertEqual([r["part"] for r in made["sway"]["swings"]], ["cat tail"])
        self.assertEqual([r["part"] for r in made["sway"]["rigid"]], ["hair back"])
        self.assertFalse((starter.characters_root() / "c.blend").exists())

    def test_bones_follow_later_changes(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "outfit", "b", dict(bottom="skirt"), binary=BIN)
        hair.make_hair("b", LONG, "c", binary=BIN)
        names = lambda made: {r["part"] for r in made["sway"]["swings"]}  # noqa: E731
        first = starter.install_plugin("c", "sway", "d", binary=BIN)
        self.assertEqual(names(first), {"hair left", "hair right", "hair back", "hair tails", "skirt"})
        second = hair.make_hair("d", dict(tails=None, left=dict(length="mouth")), "e", binary=BIN)
        self.assertEqual(names(second), {"hair back", "skirt"})
        third = outer.attach_parts("e", [TAIL], "f", binary=BIN)
        self.assertEqual(names(third), {"hair back", "skirt", "cat tail"})
        fourth = starter.install_plugin("f", "outfit", "g", dict(bottom="pants"), binary=BIN)
        self.assertEqual(names(fourth), {"hair back", "cat tail"})
        result = outer.check_character("g", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])
        self.assertEqual(set(result["plugins"]), {"outfit", "sway"})


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class Moving(Look):
    def test_everything_swings_in_every_motion(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "outfit", "b", dict(bottom="skirt"), binary=BIN)
        hair.make_hair("b", LONG, "c", binary=BIN)
        outer.attach_parts("c", [TAIL], "d", binary=BIN)
        starter.apply_motion("d", ["walk"], "e", binary=BIN)
        starter.install_plugin("e", "sway", "f", binary=BIN)
        # A motion that comes later swings too.
        starter.apply_motion("f", ["wave"], "g", binary=BIN)
        stiff, walk, wave = (self.sway("read", n, self.root / f"{n}.json") for n in "efg")
        self.assertEqual((walk["action"], wave["action"]), ("walk", "wave"))
        for name in ("hair back", "hair left", "hair tails", "cat tail"):
            with self.subTest(name):
                self.assertLess(stiff["moved"][name], 1e-4)
                self.assertGreater(walk["moved"][name], 0.005)  # A calm walk, hair at the sides moves least
                self.assertGreater(wave["moved"][name], 0.01)
        for name in ("hair cap", "hair bangs"):
            self.assertLess(walk["moved"][name], 1e-4)
        self.assertLess(max(walk["seam"], wave["seam"]), 0.005)
        self.assertEqual(wave["curves"], 2 * 4 * len(wave["bones"]))
        result = outer.check_character("g", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])

        self.sway("glb", "g", self.root / "g.glb")
        text = (self.root / "g.glb").read_bytes()
        size = int.from_bytes(text[12:16], "little")
        data = json.loads(text[20 : 20 + size])
        joints = {data["nodes"][j]["name"] for skin in data["skins"] for j in skin["joints"]}
        self.assertLessEqual(set(wave["bones"]), joints)
        moved = {data["nodes"][c["target"]["node"]]["name"] for a in data["animations"] for c in a["channels"]}
        self.assertLessEqual(set(wave["bones"]), moved)

        for mode, check in (("unbind", "installed"), ("freeze", "swing")):
            with self.subTest(mode):
                self.sway(mode, "g", starter._character(mode, new=True))
                found = {p["check"] for p in outer.check_character(mode, binary=BIN)["problems"]}
                self.assertIn(check, found)
                starter.install_plugin(mode, "sway", mode + " fixed", binary=BIN)
                self.assertTrue(outer.check_character(mode + " fixed", binary=BIN)["passed"])

    def test_realistic_bodies(self):
        for kind in ("male", "female"):
            with self.subTest(kind):
                starter.choose_body(kind, kind, binary=BIN)
                hair.make_hair(kind, dict(cap={}, tails=dict(count=1, length="shoulder")), kind + "2", binary=BIN)
                starter.apply_motion(kind + "2", ["idle", "wave"], kind + "3", binary=BIN)
                made = starter.install_plugin(kind + "3", "sway", kind + "4", binary=BIN)
                self.assertEqual(made["sway"]["swings"][0]["part"], "hair tails")
                result = outer.check_character(kind + "4", binary=BIN)
                self.assertTrue(result["passed"], result["problems"])


if __name__ == "__main__":
    unittest.main()
