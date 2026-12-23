from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import body, catalog, outer, save, starter

BIN = os.getenv("STUDIO_TEST_BLENDER")
PACKS = os.getenv("STUDIO_TEST_PACKS")
HERE = Path(__file__).resolve().parent

EAR = dict(
    name="cat ear", mount="leftTopEar", mirror=True,
    shapes=[dict(type="tube", points=[[0, 0, -0.08], [0.04, 0, 0.12], [0.07, 0, 0.32]],
                 radii=[[0.17, 0.05], [0.12, 0.04], 0], color="#4a3728")],
)  # fmt: skip
TAIL = dict(
    name="cat tail", mount="tail",
    shapes=[dict(type="tube", points=[[0, -0.05, 0], [0, 0.2, -0.05], [0, 0.45, 0.4]], radii=[0.05, 0.06, 0.02])],
)  # fmt: skip


def dot(name, mount, center, size=0.1, **more):
    return dict(name=name, mount=mount, shapes=[dict(type="ball", center=center, radii=[size] * 3)], **more)


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = {f"STUDIO_{k.upper()}": str(self.root / k) for k in ("characters", "requests", "assets", "exports")}
        env["STUDIO_PACKS"] = PACKS or str(self.root / "packs")
        change = patch.dict(os.environ, env)
        change.start()
        self.addCleanup(change.stop)

    def look(self, mode, target, file=None):
        args = [BIN, "-b", "--factory-startup", "--offline-mode", *([str(file)] if file else [])]
        args += ["--python-exit-code", "7", "-P", str(HERE / "outer_fixture.py"), "--", mode, str(target)]
        subprocess.run(args, check=True, capture_output=True, timeout=60)


class Shapes(unittest.TestCase):
    def closed(self, points, faces):
        edges = [e for f in faces for e in zip(f, f[1:] + f[:1])]
        self.assertEqual(len(set(edges)), len(edges))
        self.assertTrue(all((b, a) in set(edges) for a, b in edges))
        volume = 0
        for f in faces:
            for b, c in zip(f[1:], f[2:]):
                p, q, r = points[f[0]], points[b], points[c]
                volume += sum(x * y for x, y in zip(p, outer._cross(q, r)))
        self.assertGreater(volume, 0)

    def test_tubes_and_balls_are_closed_and_face_outwards(self):
        for extra in ({}, dict(smooth=False), dict(radii=[0, 0.1, 0]), dict(radii=[0.1, 0.1, 0.1])):
            with self.subTest(extra):
                self.closed(*outer.tube(outer.Tube(**EAR["shapes"][0] | extra)))
        self.closed(*outer.ball(outer.Ball(type="ball", radii=[1, 2, 3])))

    def test_flat_side_follows_the_request(self):
        points, _ = outer.tube(outer.Tube(type="tube", points=[[0, 0, 0], [0, 0, 1]], radii=[[0.4, 0.1]] * 2))
        self.assertAlmostEqual(max(p[0] for p in points), 0.4)
        self.assertAlmostEqual(max(p[1] for p in points), 0.1)

    def test_bad_requests_stop_before_blender(self):
        tube = EAR["shapes"][0]
        bad = [
            [], [EAR, EAR], [EAR | dict(name="Body")], [EAR | dict(name="../x")], [EAR | dict(mount="nose")],
            [TAIL | dict(mirror=True)], [EAR | dict(shapes=[])],
            *([EAR | dict(shapes=[tube | c])] for c in (
                dict(radii=[1]), dict(radii=[1, 0, 1]), dict(side=[0, 0, 1], points=[[0, 0, 0], [0, 0, 1], [0, 0, 2]]),
                dict(points=[[0, 0, math.nan]] * 3), dict(color="red"), dict(extra=1),
            )),
            [EAR | dict(shapes=[dict(type="mesh", vertices=[[0, 0, 0]] * 3, faces=[[0, 1, 5]])])],
            [EAR | dict(shapes=[dict(type="model", file="../x.glb", size=1)])],
            [EAR | dict(shapes=[dict(type="model", file="absent.glb", size=1)])],
        ]  # fmt: skip
        with patch.object(starter.background, "_run", side_effect=AssertionError):
            for parts in bad:
                with self.subTest(parts), self.assertRaises(ValueError):
                    outer.attach_parts("a", parts, "b")


class Judged(unittest.TestCase):
    def row(self, *moments, **changes):
        rest = dict(kind="rest", name="rest", frame=None, crossing=0, at=None, bones=[], lowest=1)
        moments = [rest, *(rest | m for m in moments)]
        return dict(name="x", mount="hair", bone="head", expectedBone="head", floating=[], buried=0, moments=moments) | changes

    def test_motions_that_fall_or_leave_the_weapon_away_only_warn(self):
        lies = dict(kind="motion", name="death", lowest=-1)
        self.assertEqual([len(x) for x in outer.judge([self.row(lies)])], [0, 1])
        self.assertEqual([len(x) for x in outer.judge([self.row(lies, lies | dict(name="run"))])], [1, 0])
        run, slash = (dict(kind="motion", name=n, crossing=0.5) for n in ("run", "slash"))
        for moments, want in (([run], [0, 1]), ([slash], [1, 0]), ([run, slash], [1, 0])):
            found = outer.judge([self.row(*moments, mount="rightGrip")])
            self.assertEqual([len(x) for x in found], want)
        self.assertEqual(found[0][0]["where"], ["slash"])

    def test_only_test_poses_are_warnings(self):
        hit = dict(crossing=0.2, bones=["leftHand"], at=[0, 0, 0])
        pose, motion = hit | dict(kind="pose", name="bow"), hit | dict(kind="motion", name="wave", frame=4)
        self.assertEqual(outer.judge([self.row()]), ([], []))
        problems, warnings = outer.judge([self.row(pose)])
        self.assertEqual((len(problems), warnings[0]["where"]), (0, ["bow"]))
        problems, warnings = outer.judge([self.row(pose, motion)])
        self.assertEqual((problems[0]["where"], warnings), (["wave"], []))

    def test_other_faults_and_pairs(self):
        self.assertEqual(outer.judge([self.row(bone=None)])[0][0]["check"], "attachment")
        self.assertEqual(outer.judge([self.row(buried=1)])[0][0]["check"], "buried")
        self.assertEqual(outer.judge([self.row(dict(kind="motion", lowest=-1))])[0][0]["check"], "floor")
        loose = self.row(floating=[dict(gap=1, center=[0, 0, 0], move=[0, 1, 0])])
        self.assertEqual(len(outer.judge([loose, loose])[0]), 1)


@unittest.skipUnless(BIN, "requires Blender")
class Attached(Folder):
    def test_parts_follow_bones_and_are_replaced_by_name(self):
        starter.choose_body("chibi", "a", binary=BIN)
        first = outer.attach_parts("a", [EAR, TAIL], "b", binary=BIN)
        before = Path(first["file"]).read_bytes()
        short = dot("Cat Tail", "tail", [0, 0, 0])
        second = outer.attach_parts("b", [short], "c", binary=BIN)
        self.assertEqual(second["replaced"], ["Cat Tail"])
        self.assertEqual(len(second["parts"]), 3)
        self.assertEqual(Path(first["file"]).read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "already exists"):
            outer.attach_parts("a", [TAIL], "c", binary=BIN)
        self.look("read", self.root / "seen.json", first["file"])
        seen = json.loads((self.root / "seen.json").read_text())
        left, right = seen["rest"]["cat ear_L"], seen["rest"]["cat ear_R"]
        for a, b in zip(left, (-right[0], *right[1:])):
            self.assertAlmostEqual(a, b, places=4)
        mount = seen["mounts"]["leftTopEar"][1:]
        self.assertGreater(left[2], mount[2])
        for name, (moved, drift) in seen["followed"].items():
            with self.subTest(name):
                self.assertGreater(moved, 0.01)
                self.assertLess(drift, 1e-5)
                self.assertGreater(seen["outward"][name], 0)

    def test_faults_are_found_and_the_suggested_move_works(self):
        starter.choose_body("chibi", "a", binary=BIN)
        bad = [
            dot("loose", "face", [0, -0.5, 0]),
            dot("pair", "rightTopEar", [-0.3, 0, 0.4], mirror=True),
            dot("deep", "hair", [0, 0, -0.4]),
            dict(TAIL, name="long", shapes=[dict(TAIL["shapes"][0], points=[[0, 0, 0], [0, 0.2, -0.6], [0, 0.2, -1.6]])]),
            dict(TAIL, name="spike", mount="leftEar",
                 shapes=[dict(TAIL["shapes"][0], points=[[0, 0, 0], [0.2, 0, -0.3], [0.4, 0, -1]])]),
        ]  # fmt: skip
        outer.attach_parts("a", bad, "bad", binary=BIN)
        result = outer.check_character("bad", binary=BIN)
        found = {(p["part"], p["check"]) for p in result["problems"]}
        want = {("loose", "floating"), ("pair", "floating"), ("deep", "buried"), ("long", "floor"), ("spike", "crossing")}
        self.assertEqual(found, want)
        self.assertFalse(result["passed"])
        moves = {p["part"]: p["move"] for p in result["problems"] if "move" in p}
        good = []
        for part in bad[:2]:
            center = [a + b for a, b in zip(part["shapes"][0]["center"], moves[part["name"]])]
            good.append(part | dict(shapes=[part["shapes"][0] | dict(center=center)]))
        outer.attach_parts("bad", good, "better", binary=BIN)
        left = {p["part"] for p in outer.check_character("better", binary=BIN)["problems"]}
        self.assertEqual(left, {"deep", "long", "spike"})

    def test_model_from_the_asset_root(self):
        starter.choose_body("chibi", "a", binary=BIN)
        (self.root / "assets").mkdir()
        self.look("glb", self.root / "assets/horn.glb")
        horn = dict(name="horn", mount="hair", shapes=[dict(type="model", file="horn.glb", size=0.5)])
        outer.attach_parts("a", [horn], "b", binary=BIN)
        result = outer.check_character("b", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])
        self.assertAlmostEqual(result["parts"][0]["size"][2], 0.5, places=2)

    def test_only_a_confirmed_request_reaches_the_library(self):
        starter.choose_body("chibi", "小猫", binary=BIN)
        outer.attach_parts("小猫", [EAR], "小猫 2", binary=BIN)
        db = self.root / "test.db"
        asked = save.request("小猫 2", "note", binary=BIN)
        self.assertFalse(asked["inLibrary"])
        self.assertTrue(Path(asked["preview"]).read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(save.request("小猫 2", binary=BIN)["id"], asked["id"])
        with self.assertRaises(PermissionError):
            save.confirm(asked["id"], lambda item: "yes", db=db, binary=BIN)
        with patch("sys.stdin") as stdin, self.assertRaisesRegex(PermissionError, "terminal"):
            stdin.isatty.return_value = False
            save.confirm(asked["id"], save._ask, db=db, binary=BIN)
        self.assertFalse(db.exists())
        done = save.confirm(asked["id"], lambda item: item["character"], db=db, binary=BIN)
        self.assertEqual((done["status"], save.waiting()), ("saved", []))
        with catalog.reading(db) as store:
            asset = catalog.search(store, "猫耳")["items"][0]
            ears = [h for h in asset["hits"] if h["name"].startswith("cat ear")]
            self.assertIsNotNone(catalog.component(store, asset["id"], ears[0]["id"])["geometry"])
        with self.assertRaisesRegex(ValueError, "already"):
            save.confirm(asked["id"], lambda item: item["character"], db=db, binary=BIN)

    def test_changed_or_declined_requests_stay_out(self):
        made = starter.choose_body("chibi", "a", binary=BIN)
        asked, db = save.request("a", binary=BIN), self.root / "test.db"
        with open(made["file"], "ab") as stream:
            stream.write(b"x")
        with self.assertRaisesRegex(ValueError, "changed"):
            save.confirm(asked["id"], lambda item: "a", db=db, binary=BIN)
        self.assertEqual(save.decline(asked["id"], "no")["status"], "declined")
        with self.assertRaisesRegex(ValueError, "already"):
            save.confirm(asked["id"], lambda item: "a", db=db, binary=BIN)
        self.assertFalse(db.exists())


@unittest.skipUnless(BIN and PACKS, "requires Blender and the installed packs")
class OnEveryBody(Folder):
    def run_body(self, kind):
        starter.choose_body(kind, "a", binary=BIN)
        digest = hashlib.sha256(starter._character("a", new=False).read_bytes()).hexdigest()
        outer.attach_parts("a", [EAR, TAIL], "b", binary=BIN)
        starter.apply_motion("b", ["idle", "walk", "wave"], "c", binary=BIN)
        # Attaching while a motion is active must not depend on the current pose.
        outer.attach_parts("c", [EAR, dot("hat", "hair", [0, 0, 0])], "d", binary=BIN)
        self.assertEqual(hashlib.sha256(starter._character("a", new=False).read_bytes()).hexdigest(), digest)

        def read(name):
            self.look("read", self.root / f"{name}.json", starter._character(name, new=False))
            return json.loads((self.root / f"{name}.json").read_text())

        with ThreadPoolExecutor(2) as pool:
            before, after = pool.map(read, "bd")
        self.assertEqual(set(after["actions"]), {"idle", "walk", "wave"})
        self.assertEqual({n: m[0] for n, m in after["mounts"].items()}, {m["name"]: m["bone"] for m in body.mounts()})
        for name, spot in before["rest"].items():
            self.assertLess(math.dist(spot, after["rest"][name]), 1e-4)
        result = outer.check_character("d", binary=BIN)
        self.assertTrue(result["passed"], result["problems"])
        self.assertEqual(set(result["motions"]), {"idle", "walk", "wave"})

    def test_male(self):
        self.run_body("male")

    def test_female(self):
        self.run_body("female")

    def test_chibi(self):
        self.run_body("chibi")


if __name__ == "__main__":
    unittest.main()
