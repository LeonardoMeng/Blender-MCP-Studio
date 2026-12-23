import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch
import zlib

from test_outer import BIN, PACKS, Folder

from blender_mcp_studio import export, outer, preview, shaping, starter

LOCKED = sys.platform == "darwin" and shaping.LOCK.is_file()
VIEW = dict(view="front", box=(0, 0, 200, 300), middle=100)
HAND = "'leftHand', 'leftThumbMetacarpal', 'leftThumbProximal', 'leftMiddleProximal', 'leftMiddleIntermediate'"
# A plain figure that uses every way to follow the body.
FIGURE = f"""
h = studio.head
z = studio.height - h / 2
face = studio.canvas((50, 40, 150, 160), 'front', 256, '#ffe0d0')
face.oval(80, 100, 10, 14, [(86, '#203080'), (114, '#80b0ff')])
studio.part('Head', studio.ball((0, 0, z), h / 2, square=2.4), face, on='hair', outline=.004)
hand = studio.skin({HAND})
studio.part('Hands', hand + hand.mirror(), '#ffe0d0', wear='body')
a, b = studio.bone('leftUpperArm')
c, d = studio.bone('leftLowerArm')
arm = studio.tube([a, c, d], [.08, .09, .11])
studio.part('Sleeve L', arm, '#303060', wear=['leftUpperArm', 'leftLowerArm'], outline=.003)
studio.part('Sleeve R', arm.mirror(), '#303060', wear=['rightUpperArm', 'rightLowerArm'], outline=.003)
studio.part('Skirt', studio.lathe([(.4, .1, .09), (.25, .2, .18), (.12, .25, .23)]), [(0, '#303060'), (1, '#ffffff')],
            wear='body', hang=True, outline=.003)
lock = studio.tube([(h * .55, 0, z), (h * .62, 0, z - h * .5), (h * .6, 0, z - h)], [.05, .1, 0], .05)
studio.part('Hair L', lock, '#4c599e', hair='left')
print('hello')
"""


def png(path, wide=200, tall=300):
    """White with a red box from 50 to 149 and 40 to 279."""
    rows = b"".join(
        b"\0" + b"".join(b"\xc8\x1e\x1e" if 50 <= x < 150 and 40 <= y < 280 else b"\xff\xff\xff" for x in range(wide))
        for y in range(tall)
    )
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    head = struct.pack(">IIBBBBB", wide, tall, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return str(path)


class Requests(Folder):
    def sheet(self, **changes):
        return dict(file=png(self.root / "a.png"), crown=40, chin=136, floor=280, views=[VIEW]) | changes

    def test_views_know_their_axis_and_direction(self):
        views = [VIEW, VIEW | dict(view="side", facing="right"), VIEW | dict(view="back", floor=270)]
        rows = {r["view"]: r for r in shaping.sheet(self.sheet(views=views))}
        self.assertEqual([(r["axis"], r["sign"]) for r in rows.values()], [(0, 1), (1, -1), (0, -1)])
        self.assertEqual(rows["back"]["floor"], 270)

    def test_wrong_sheets_are_refused(self):
        for change in (
            dict(views=[VIEW, VIEW]), dict(chin=20), dict(floor=60, chin=50), dict(file="/nowhere.png"),
            dict(views=[VIEW | dict(box=(10, 10, 5, 50))]), dict(views=[]),
        ):  # fmt: skip
            with self.subTest(change), self.assertRaises(ValueError):
                shaping.sheet(self.sheet(**change))
        with self.assertRaises(ValueError):
            shaping._focus(dict(view="back", box=(0, 0, 50, 50)), shaping.sheet(self.sheet()))

    def test_scripts_come_as_text_or_as_files(self):
        file = self.root / "head.py"
        file.write_text("x = 1", encoding="utf-8")
        self.assertEqual([n for n, _ in shaping.scripts("y = 2", [str(file)])], ["head.py", "script"])
        for text, files in ((None, None), (" ", []), (None, ["head.py"]), (None, [str(self.root / "no.py")]), ("#" * (shaping.MAX_SCRIPT + 1), None)):
            with self.subTest(files), self.assertRaises(ValueError):
                shaping.scripts(text, files)

    def test_nothing_runs_where_scripts_cannot_be_locked_in(self):
        with patch.object(sys, "platform", "linux"):
            with self.assertRaisesRegex(ValueError, "Nothing was run"):
                shaping._locked(Path("/blender"), [], self.root)
            with patch.dict("os.environ", STUDIO_UNLOCKED_SCRIPTS="1"):
                self.assertEqual(shaping._locked(Path("/blender"), ["-b"], self.root), (Path("/blender"), ["-b"]))

    def test_paths_cannot_change_the_rules(self):
        rules = shaping.profile(Path('/a") (allow network*) ("'), Path("/App.app/Contents/MacOS/Blender"))
        self.assertIn('(subpath "/a\\") (allow network*) (\\"")', rules)
        self.assertIn('(subpath "/App.app")', rules)

    def test_the_guide_names_what_exists(self):
        guide = shaping.shaping_guide()
        for word in ("studio.part", "headRatio", "legLength", "hang=True"):
            self.assertIn(word, guide)


@unittest.skipUnless(BIN and LOCKED, "requires Blender and a way to lock scripts in")
class Shaped(Folder):
    def setUp(self):
        super().setUp()
        starter.choose_body("chibi", "a", visible=False, binary=BIN)
        self.sheet = dict(file=png(self.root / "a.png"), crown=40, chin=136, floor=280, views=[VIEW])

    def shape(self, script, save_as=None, name="a", **more):
        return shaping.shape_character(name, save_as, script, reference=self.sheet, arms=50, binary=BIN, **more)

    def test_a_script_makes_a_figure_that_moves_and_exports(self):
        made = self.shape(FIGURE, "b")
        self.assertEqual(made["said"], "hello\n")
        self.assertEqual({p["name"]: p["follows"] for p in made["parts"]}["Hair L"], "hair left")
        self.assertFalse(any(p["unweighted"] for p in made["parts"]))
        self.assertTrue(Path(made["preview"]).is_file())
        self.assertGreater(made["views"][0]["match"], 0.4)
        # Made with hanging arms, stored in the T pose of the skeleton.
        wide = {p["name"]: p["high"][0] for p in made["parts"]}
        tall = {p["name"]: p["low"][2] for p in made["parts"]}
        self.assertGreater(tall["Sleeve L"], tall["Skirt"])
        self.assertGreater(wide["Hands"], wide["Sleeve L"])
        again = self.shape("studio.part('Skirt', studio.lathe([(.4, .1, .09), (.2, .2, .18)]), '#ff0000', wear='body', hang=True)", "c", "b")
        self.assertEqual([p["name"] for p in again["parts"]], ["Skirt"])
        self.assertEqual(len(again["otherParts"]), len(made["parts"]) - 1)

        starter.install_plugin("c", "sway", "d", binary=BIN)
        swings = {r["part"]: r["chains"] for r in starter.install_plugin("d", "sway", "e", binary=BIN)["sway"]["swings"]}
        self.assertEqual(swings, {"hair left": 1, "skirt": 16})
        last = "e"
        if PACKS:
            starter.apply_motion("e", ["walk"], "f", binary=BIN)
            last = "f"
            self.assertEqual(preview.preview_motion("f", "walk", binary=BIN)["findings"], [])
        checked = outer.check_character(last, binary=BIN)
        self.assertEqual(checked["problems"], [])
        self.assertEqual({r["name"] for r in checked["shaped"]}, {"Hands", "Sleeve L", "Sleeve R", "Skirt"})
        file = Path(export.export_character(last, binary=BIN)["file"]).read_bytes()
        size = struct.unpack("<I", file[12:16])[0]
        names = {n.get("name") for n in json.loads(file[20 : 20 + size])["nodes"] if "mesh" in n}
        self.assertEqual(names, {"Head", "Hands", "Sleeve L", "Sleeve R", "Skirt", "Hair L"})

    def test_locks_that_start_low_swing_together(self):
        """Such locks once stopped the sway plugin, and an apron over a skirt took too many bones to export."""
        script = """
h, z = studio.head, studio.height - studio.head
studio.part('Head', studio.ball((0, 0, z + h / 2), h / 2), '#ffe0d0', on='hair')
for k in range(4):
    x = (k - 1.5) * .1
    studio.part(f'Lock {k}', studio.tube([(x, .25, z), (x, .3, z - .15), (x, .28, z - .3)], [.05, .06, 0], .03, facing=(0, 1, 0)), '#4c599e', hair='back')
studio.part('Skirt', studio.lathe([(.4, .1, .09), (.25, .2, .18), (.12, .25, .23)]), '#303060', wear='body', hang=True)
apron = studio.cushion([(-.08, .42), (.08, .42), (.1, .2), (-.1, .2)], .01, origin=(0, -.24, 0))
studio.part('Apron', apron, '#ffffff', wear='body', hang=True)
"""
        self.shape(script, "b")
        swings = {r["part"]: r["chains"] for r in starter.install_plugin("b", "sway", "c", binary=BIN)["sway"]["swings"]}
        self.assertEqual(swings, {"hair back": 3, "skirt": 16})
        if PACKS:
            starter.apply_motion("c", ["walk"], "d", binary=BIN)
            self.assertEqual(export.export_character("d", binary=BIN)["motions"][0]["name"], "walk")

    @unittest.skipUnless(PACKS, "needs STUDIO_TEST_PACKS")
    def test_large_shoes_stay_on_the_floor(self):
        """The feet of the hidden body are smaller, and shoes once sank into the floor with every step."""
        script = """
for side, x in (('left', 1), ('right', -1)):
    foot = studio.bone(side + 'Foot')[0]
    shoe = studio.ball((foot[0], foot[1] - .05, .05), (.07, .16, .05))
    studio.part('Shoe ' + side, shoe, '#303030', wear=[side + 'Foot'])
"""
        self.shape(script, "b")
        starter.apply_motion("b", ["walk"], "c", binary=BIN)
        code = """
import bpy
low = []
for frame in range(33):
    bpy.context.scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    for obj in [o for o in bpy.data.objects if o.name.startswith('Shoe')]:
        shoe = obj.evaluated_get(graph)
        low.append(min((shoe.matrix_world @ v.co).z for v in shoe.to_mesh().vertices))
print('LOWEST', min(low))
"""
        file = starter.characters_root() / "c.blend"
        said = subprocess.run([BIN, "-b", str(file), "--python-expr", code], capture_output=True, text=True, timeout=120).stdout
        lowest = float(next(r for r in said.splitlines() if r.startswith("LOWEST")).split()[1])
        self.assertAlmostEqual(lowest, 0, delta=0.002)

    @unittest.skipUnless(PACKS, "needs STUDIO_TEST_PACKS")
    def test_a_cuff_that_covers_the_hand_is_found(self):
        """Hands once left the sleeve through its side, and no check noticed."""
        script = f"""
hand = studio.skin({HAND})
studio.part('Hands', hand + hand.mirror(), '#ffe0d0', wear='body')
(a, b), (c, d) = studio.bone('leftLowerArm'), studio.bone('leftHand')
for name, end, width in (('Good', b, .1), ('Bad', d, .05)):
    if name == WANTED:
        cuff = studio.tube([a, b, end + (end - a) * .01], width)
        studio.part('Cuff L', cuff, '#303060', wear=['leftLowerArm'])
"""
        found = {}
        for name in ("Good", "Bad"):
            self.shape(f"WANTED = {name!r}\n" + script, name)
            row = starter.apply_motion(name, ["slash"], name + "-moves", binary=BIN)["motions"][0]
            found[name] = [h["part"] for h in row["hands"]]
            checks = [w["check"] for w in outer.check_character(name + "-moves", binary=BIN)["warnings"]]
            self.assertEqual("hand" in checks, bool(found[name]))
        self.assertEqual(found, dict(Good=[], Bad=["Cuff L"]))

    def test_differences_name_the_place_and_the_part(self):
        script = """
low, high = studio.at('front', 50, 278), studio.at('front', 149, 41)
side = [(low[0], -.1), (high[0], -.1), (high[0], .1), (low[0], .1)]
studio.part('Red', studio.grid([[(x, y, z) for x, y in side] for z in (low[1], high[1])], wrap=True, caps=True), '#c81e1e', on='hair')
x, z = studio.at('front', 100, 90)
"""
        self.assertEqual(self.shape(script)["differences"], [])
        seen = self.shape(script + "studio.part('Blue', studio.ball((x, -.2, z), .06), '#2030c0', on='hair')")
        self.assertEqual([(d["part"], d["kind"], d["number"]) for d in seen["differences"]], [("Blue", "color", 1)])
        left, top, right, bottom = seen["differences"][0]["box"]
        self.assertTrue(left < 100 < right and top < 90 < bottom)
        self.assertTrue(Path(seen["closeups"]).is_file())
        beside = self.shape(script + "x = studio.at('front', 20, 0)[0]\nstudio.part('Blue', studio.ball((x, 0, z), .06), '#2030c0', on='hair')")
        self.assertEqual([(d["part"], d["kind"]) for d in beside["differences"]], [("Blue", "extra")])

    def test_undersides_are_not_darkened(self):
        script = """
for shaded in (False, True):
    made = studio.part('Ball', studio.ball((0, 0, .8), .2), '#ffe0d0', on='hair', shaded=shaded)
    print(round(min(n.vector.z for n in made.data.corner_normals), 1))
"""
        self.assertEqual([abs(float(v)) for v in self.shape(script)["said"].split()], [0, 1])

    def test_a_frill_has_folds_and_can_be_closed(self):
        script = """
ring = [(math.sin(a) * .2, -math.cos(a) * .2, .5) for a in np.arange(12) / 12 * 2 * np.pi]
hem = studio.frill(ring, .1, (0, 0, -1), waves=12, thick=.01, closed=True)
edges = {e for f in hem.faces for e in zip(f, f[1:] + f[:1])}
print(all((b, a) in edges for a, b in edges), round(float(hem.points[:, 2].min()), 2))
studio.part('Hem', hem, studio.folds(12, '#ffffff', '#a0a0b0'), wear='body')
"""
        self.assertEqual(self.shape(script)["said"].split(), ["True", "0.4"])

    def test_a_place_of_the_picture_can_be_enlarged(self):
        made = self.shape("print(1)", focus=dict(view="front", box=(40, 30, 90, 80)))
        self.assertTrue(Path(made["preview"]).is_file())
        self.assertEqual(made["views"], [])

    def test_a_script_can_measure_the_picture_and_keep_nothing(self):
        made = self.shape("print(studio.runs('front', 100), studio.color('front', 100, 100), studio.at('front', 100, 280))")
        self.assertIn("[(50, 149)] #c81e1e", made["said"])
        self.assertFalse(made["saved"])
        self.assertEqual([p.name for p in starter.characters_root().glob("*.blend")], ["a.blend"])

    def test_paint_of_the_front_does_not_go_through(self):
        script = """
box = studio.grid([[(x, y, z) for x, y in ((-.1, -.1), (.1, -.1), (.1, .1), (-.1, .1))] for z in (0, .2)], wrap=True, caps=True)
paint = studio.canvas((50, 40, 150, 280), 'front', 64, '#00ff00').area([(50, 40), (150, 40), (150, 280), (50, 280)], '#ff0000')
made = studio.part('Box', box, paint, on='hair')
for face in made.data.polygons:
    print(round(face.normal.y), round(float(paint.pixels[..., 0].mean() if face.material_index == 0 else paint.other().pixels[..., 0].mean())))
"""
        rows = dict(line.split() for line in self.shape(script, "p")["said"].splitlines() if not line.startswith("0"))
        self.assertEqual(rows, {"-1": "1", "1": "0"})

    def test_faults_name_the_line_and_leave_nothing(self):
        for script, words in (
            ("x = 1\nstudio.part('A', studio.ball((0, 0, 1), 1), '#12', on='hair')", "script, line 2.*Write colors"),
            ("x = (", "script, line 1"),
            ("bpy.ops.mesh.primitive_cube_add()", "do not belong"),
            ("studio.guide.data.vertices[0].co.x += 1\n" + FIGURE, "have to stay"),
            ("pass", "made no part"),
            ("studio.part('A', studio.ball((-.3, 0, .8), .1), '#121212', hair='left')", "own left"),
            ("studio.part('A', studio.ball((0, 0, 1), 1), '#121212', wear='tail')", "No bone tail"),
        ):
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                self.shape(script, "x")
        self.assertEqual([p.name for p in starter.characters_root().glob("*.blend")], ["a.blend"])

    def test_scripts_are_locked_in(self):
        secret = self.root / "secret.txt"
        secret.write_text("x")
        script = f"""
import os, socket, subprocess
def attempt(name, work):
    try:
        work()
        print(name, 'worked')
    except OSError:
        print(name, 'blocked')
attempt('read', lambda: open({str(secret)!r}).read())
attempt('list', lambda: os.listdir({str(Path.home())!r}))
attempt('write', lambda: open({str(self.root / "new.txt")!r}, 'w'))
attempt('network', lambda: socket.create_connection(('127.0.0.1', 9), 1))
attempt('program', lambda: subprocess.run(['/bin/ls']))
"""
        self.assertEqual(self.shape(script)["said"].split()[1::2], ["blocked"] * 5)


if __name__ == "__main__":
    unittest.main()
