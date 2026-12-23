import hashlib
from io import BytesIO
import math
import subprocess
import unittest

from test_outer import BIN, HERE, PACKS, TAIL, Folder

from blender_mcp_studio import export, hair, outer, starter, vrm
from blender_mcp_studio.analysis import analyze

FACES = ["blink", "blinkLeft", "blinkRight", "happy", "angry", "sad", "surprised"]


def tree():
    names = [*vrm.NEEDED, "sway_a_1", "sway_a_2", "Face"]
    nodes = [dict(name=n) for n in names]
    nodes[names.index("sway_a_1")]["children"] = [names.index("sway_a_2")]
    nodes[-1]["mesh"] = 0
    return dict(asset=dict(version="2.0"), nodes=nodes, meshes=[dict(primitives=[], extras=dict(targetNames=["wink", "happy"]))])


def made(**more):
    return dict(lost=[], worst=dict(rest=dict(size=0, object="Body")), materials=[], leftOut=[], otherActions=[], stays=[]) | more


class Format(unittest.TestCase):
    def test_a_file_survives_packing(self):
        data = vrm.pack(dict(asset=dict(version="2.0", 名="猫")), b"rest")
        self.assertEqual(int.from_bytes(data[8:12], "little"), len(data))
        self.assertEqual(vrm.unpack(data), (dict(asset=dict(version="2.0", 名="猫")), b"rest"))
        with self.assertRaises(ValueError):
            vrm.unpack(b"\0" * 40)

    def test_avatar(self):
        spring = dict(
            part="hair", bones=["sway_a_1", "sway_a_2"], lengths=[0.1, 0.2], stiff=(2, 1), drag=0.5, hit=0.01,
            colliders=[{"bone": "head", "from": [0, 0, 0], "radius": 0.1}, {"bone": "hips", "from": [0, 0, 0], "to": [0, 1, 0], "radius": 0.1}],
        )  # fmt: skip
        data = tree()
        count = len(data["nodes"])
        result = vrm.convert(data, "cat", "Someone", [dict(title="Pack", author="A", license="CC0")], [spring])
        self.assertEqual(result, dict(bones=len(vrm.NEEDED), expressions=["happy"], springs=1))
        main, swing = data["extensions"]["VRMC_vrm"], data["extensions"]["VRMC_springBone"]
        self.assertEqual(main["expressions"]["preset"]["happy"]["morphTargetBinds"], [dict(node=count - 1, index=1, weight=1.0)])
        self.assertEqual((main["meta"]["authors"], main["meta"]["avatarPermission"]), (["Someone"], "onlyAuthor"))
        self.assertIn("Pack by A, CC0", main["meta"]["thirdPartyLicenses"])
        # The chain ends in a new empty node at the tip of the last bone.
        joints = [j["node"] for j in swing["springs"][0]["joints"]]
        self.assertEqual(joints[-1], count)
        self.assertEqual(data["nodes"][count]["translation"], [0, 0.2, 0])
        self.assertIn(count, data["nodes"][joints[-2]]["children"])
        self.assertEqual([list(c["shape"]) for c in swing["colliders"]], [["sphere"], ["capsule"]])

    def test_an_avatar_needs_the_human_bones(self):
        data = tree()
        data["nodes"][0]["name"] = "pelvis"
        with self.assertRaisesRegex(ValueError, "hips"):
            vrm.convert(data, "cat", "Someone", [], [])

    def test_losses_stop_the_export_and_changes_are_told(self):
        self.assertEqual(export.judge(made()), [])
        self.assertEqual(len(export.judge(made(lost=["motion sad"], worst=dict(rest=dict(size=0.1, object="Body"))))), 2)
        look = {"Base Color": [1, 0, 0], "Roughness": 0.5}
        rows = [
            dict(name="same", before=look, after=look), dict(name="glass", before=None, after=None),
            dict(name="noise", before=look | {"Base Color": "nodes"}, after=look),
            dict(name="pale", before=look, after=look | {"Base Color": [1, 1, 0]}),
        ]  # fmt: skip
        found = export.warn(made(materials=rows, leftOut=["cube"], stays=["walk"]))
        self.assertEqual(len(found), 5)
        self.assertFalse([f for f in found if "same" in f])


class Refused(Folder):
    def test_requests(self):
        for args, reason in (
            (("x", "fbx"), "format"),
            (("x", "vrm"), "author"),
            (("x", "vrm", None, "  "), "author"),
            (("x",), "No character"),
        ):
            with self.subTest(args), self.assertRaisesRegex(ValueError, reason):
                export.export_character(*args)


@unittest.skipUnless(BIN and PACKS, "Set STUDIO_TEST_BLENDER and STUDIO_TEST_PACKS")
class Exported(Folder):
    def test_chibi(self):
        starter.choose_body("chibi", "a", binary=BIN)
        starter.install_plugin("a", "expression", "b", binary=BIN)
        starter.install_plugin("b", "outfit", "c", dict(bottom="skirt"), binary=BIN)
        hair.make_hair("c", dict(cap={}, tails=dict(count=2, length="chest")), "d", binary=BIN)
        outer.attach_parts("d", [TAIL], "e", binary=BIN)
        starter.install_plugin("e", "sway", "f", binary=BIN)
        motions = ["walk", "wave", "smile", "sad", "blink"]
        starter.apply_motion("f", motions, "g", binary=BIN)
        path = starter._character("g", new=False)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()

        result = export.export_character("g", binary=BIN)
        self.assertEqual(result["warnings"], [])
        # Blender alone writes only the face motion that is active.
        self.assertEqual({m["name"] for m in result["motions"]}, set(motions))
        self.assertTrue(all(m["loop"] for m in result["motions"]))
        self.assertEqual(result["expressions"], FACES)
        self.assertEqual(result["compared"]["looks"], 1 + len(FACES) + len(motions))
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
        data = (self.root / "exports/g.glb").read_bytes()
        report = analyze("g.glb", BytesIO(data), structure=True, geometry=True, rig=True, materials=True, animations=True)
        self.assertEqual(report["status"], "valid", report["diagnostics"][:3])
        file, _ = vrm.unpack(data)
        self.assertEqual({a["name"] for a in file["animations"]}, set(motions))
        self.assertIn("Kay Lousberg", file["asset"]["copyright"])
        moved = {file["nodes"][c["target"]["node"]]["name"] for a in file["animations"] for c in a["channels"]}
        self.assertTrue({"Face", "leftHand", "sway_hair_tail_L_1"} <= moved)
        with self.assertRaisesRegex(ValueError, "already exists"):
            export.export_character("g", binary=BIN)

        result = export.export_character("g", "vrm", author="Someone", binary=BIN)
        self.assertEqual(result["avatar"]["expressions"], sorted(FACES))
        self.assertIn("walk", result["warnings"][0])
        file, _ = vrm.unpack((self.root / "exports/g.vrm").read_bytes())
        self.assertNotIn("animations", file)
        human = file["extensions"]["VRMC_vrm"]["humanoid"]["humanBones"]
        self.assertTrue(set(vrm.NEEDED) <= set(human))
        self.assertEqual(len({b["node"] for b in human.values()}), len(human))
        swing = file["extensions"]["VRMC_springBone"]
        self.assertEqual(len(swing["springs"]), 16 + 2 + 1)
        parent = {c: i for i, n in enumerate(file["nodes"]) for c in n.get("children", [])}
        for spring in swing["springs"]:
            nodes = [j["node"] for j in spring["joints"]]
            self.assertEqual([parent[n] for n in nodes[1:]], nodes[:-1])
        for collider in swing["colliders"]:
            (shape,) = collider["shape"].values()
            self.assertTrue(math.isfinite(shape["radius"]) and shape["radius"] > 0)

        args = [BIN, "-b", str(path), "--factory-startup", "--python-exit-code", "7", "-P", str(HERE / "export_fixture.py")]
        target = starter._character("h", new=True)
        subprocess.run([*args, "--", "change", str(target)], check=True, capture_output=True, timeout=60)
        found = " ".join(export.export_character("h", binary=BIN)["warnings"])
        self.assertIn("Outfit_top: Base Color is made by nodes", found)
        self.assertIn("Loose cube", found)

    def test_realistic_body(self):
        starter.choose_body("female", "a", binary=BIN)
        starter.apply_motion("a", ["idle"], "b", binary=BIN)
        result = export.export_character("b", save_as="out", binary=BIN)
        self.assertGreater(result["images"], 3)
        self.assertEqual((result["warnings"], [m["name"] for m in result["motions"]]), ([], ["idle"]))
        self.assertEqual(result["sources"][0]["used"], "body")
        result = export.export_character("b", "vrm", author="Someone", binary=BIN)
        self.assertGreaterEqual(result["avatar"]["bones"], 50)
        self.assertEqual((result["expressions"], result["avatar"]["springs"]), ([], 0))


if __name__ == "__main__":
    unittest.main()
