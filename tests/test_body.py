from concurrent.futures import ThreadPoolExecutor
import hashlib
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from blender_mcp_studio import body, body_cli

BIN = os.getenv("STUDIO_TEST_BLENDER")
HERE = Path(__file__).resolve().parent
TOPOLOGY = "96a87e2eff7302e6c7c61b868e3671291acbcebedd5b378aaae35ccd5a8af044"


class Generated(unittest.TestCase):
    """The generator alone, without Blender."""

    @classmethod
    def setUpClass(cls):
        cls.base = body.build()

    def test_topology_weights_and_uv_never_change(self):
        # A new digest breaks every stored character: bump the standard version with it.
        self.assertEqual(self.base["topology"], TOPOLOGY)
        for key, spec in body.STANDARD["parameters"].items():
            for value in (spec["min"], spec["max"]):
                with self.subTest(key=key, value=value):
                    other = body.build({key: value})
                    for same in ("faces", "uv", "material"):
                        self.assertEqual(other[same], self.base[same])
                    if key != "height":
                        self.assertNotEqual(other["points"], self.base["points"])
                    for a, b in zip(other["weights"], self.base["weights"]):
                        self.assertEqual(a.keys() - b.keys(), set())

    def test_closed_symmetric_quads(self):
        points, directed = self.base["points"], set()
        for face in self.base["faces"]:
            self.assertEqual(len(set(face)), 4)
            for edge in zip(face, face[1:] + face[:1]):
                self.assertNotIn(edge, directed)
                directed.add(edge)
        self.assertTrue(all((b, a) in directed for a, b in directed))
        key = lambda x, y, z: (round(x, 6) + 0.0, round(y, 6) + 0.0, round(z, 6) + 0.0)  # noqa: E731
        spots = {key(*p) for p in points}
        self.assertTrue(all(key(-x, y, z) in spots for x, y, z in points))

    def test_parameters_reach_the_requested_shape(self):
        for ratio in (2.0, 3.0):
            made = body.build({"headRatio": ratio, "height": 1.6})
            z = [p[2] for p in made["points"]]
            self.assertAlmostEqual(min(z), 0)
            self.assertAlmostEqual(max(z), 1.6)
            # The head surface is the part fully weighted to the head bone.
            chin = min(
                p[2]
                for p, w in zip(made["points"], made["weights"])
                if w.get("head", 0) > 0.99
            )
            self.assertAlmostEqual(1.6 / (1.6 - chin), ratio, delta=0.08)

    def test_weights_and_uv(self):
        for row in self.base["weights"]:
            self.assertTrue(0 < len(row) <= 4)
            self.assertAlmostEqual(sum(row.values()), 1)
        flat = [x for loop in self.base["uv"] for uv in loop for x in uv]
        self.assertTrue(0 <= min(flat) and max(flat) <= 1)

    def test_uv_faces_do_not_overlap(self):
        # Charts are grids of convex cells: sample every cell center for a second owner.
        cells = {}
        for index, loop in enumerate(self.base["uv"]):
            xs, ys = zip(*loop)
            box = (min(xs), min(ys), max(xs), max(ys))
            for i in range(int(box[0] * 64), int(box[2] * 64) + 1):
                for j in range(int(box[1] * 64), int(box[3] * 64) + 1):
                    cells.setdefault((i, j), []).append((index, box))
        for index, loop in enumerate(self.base["uv"]):
            x, y = (sum(v) / 4 for v in zip(*loop))
            hits = [
                other
                for other, b in cells[int(x * 64), int(y * 64)]
                if b[0] < x < b[2] and b[1] < y < b[3]
            ]
            self.assertEqual(hits, [index])

    def test_vrm_required_bones_and_parents(self):
        rows = {b["name"]: b for b in self.base["bones"]}
        need = "hips spine head".split() + [
            side + part
            for side in ("left", "right")
            for part in "UpperLeg LowerLeg Foot UpperArm LowerArm Hand".split()
        ]
        self.assertLessEqual(set(need), rows.keys())
        for name, bone in rows.items():
            self.assertGreater(math.dist(bone["head"], bone["tail"]), 0, name)
            self.assertTrue(bone["parent"] is None or bone["parent"] in rows)

    def test_rejects_bad_parameters(self):
        for bad in ({"headRatio": 9}, {"tail": 1}, {"girth": True}, {"girth": math.nan}):
            with self.subTest(bad), self.assertRaises(ValueError):
                body.build(bad)


@unittest.skipUnless(BIN, "requires Blender")
class Checked(unittest.TestCase):
    """Real Blender files. Every check must catch the damage made for it."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = Path(cls.folder.name).resolve()
        cls.file = cls.root / "body.blend"
        cls.made = body_cli.build(cls.file, binary=BIN)

    def check(self, path, **options):
        return body_cli.check(path, trusted=True, binary=BIN, **options)

    def test_base_passes_and_source_is_untouched(self):
        before = hashlib.sha256(self.file.read_bytes()).hexdigest()
        result = self.check(self.file)
        self.assertTrue(result["passed"], result["checks"])
        self.assertEqual([r["check"] for r in result["checks"]], list(body_cli.body_check.CHECKS))
        self.assertEqual(result["sha256"], before)
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), before)

    def test_parameter_extremes_pass(self):
        cases = [
            dict(headRatio=2.0, girth=1.25, legLength=0.38, hipWidth=0.85),
            dict(headRatio=3.5, girth=0.85, legLength=0.5, armLength=1.2, height=1.6),
        ]

        def run(item):
            path = self.root / f"extreme{item[0]}.blend"
            body_cli.build(path, item[1], binary=BIN)
            return self.check(path)

        with ThreadPoolExecutor(2) as pool:
            for result in pool.map(run, enumerate(cases)):
                self.assertTrue(result["passed"], result["checks"])

    def test_each_damage_is_caught(self):
        kinds = "bones hierarchy restPose symmetry weights wrongSide deformation mounts mesh uv topology proportions".split()

        def run(kind):
            path = self.root / f"bad-{kind}.blend"
            args = [BIN, "-b", "--factory-startup", "--offline-mode", str(self.file)]
            args += ["--python-exit-code", "7", "-P", str(HERE / "body_fixture.py")]
            subprocess.run([*args, "--", kind, str(path)], check=True, capture_output=True, timeout=60)
            return kind, self.check(path)

        with ThreadPoolExecutor(4) as pool:
            for kind, result in pool.map(run, kinds):
                with self.subTest(kind):
                    failed = {r["check"] for r in result["checks"] if not r["passed"]}
                    self.assertIn({"wrongSide": "weights"}.get(kind, kind), failed)
                    self.assertFalse(result["passed"])

    def test_refuses_overwrite_and_untrusted(self):
        with self.assertRaises(FileExistsError):
            body_cli.build(self.file, binary=BIN)
        with self.assertRaises(PermissionError):
            body_cli.check(self.file, binary=BIN)

    def test_missing_body_is_a_failure(self):
        result = self.check(self.file, name="Nobody")
        self.assertFalse(result["passed"])
        self.assertFalse(any(r["passed"] for r in result["checks"]))


if __name__ == "__main__":
    unittest.main()
