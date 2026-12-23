import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from blender_mcp_studio import archive, snapshots, semantics as sem
from blender_mcp_studio.library import library
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.scanner import add
from test_rig import Fixture
from test_animations import clip, curve

BIN = os.getenv("STUDIO_TEST_BLENDER")


def model(name="Sword", mounted=False, animated=False):
    f = Fixture()
    pos = f.add([(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0), (3, 0, 0), (2, 1, 0)])
    parent = dict(name="Mount" if mounted else "Root", children=[1])
    fields = {}
    if animated:
        fields["animations"] = [clip(curve(f, [0, 1], [(0, 0, 0), (1, 0, 0)], node=1))]
    return f.make(
        scene=0,
        scenes=[dict(nodes=[0])],
        nodes=[parent, dict(name=name, mesh=0), dict(name=name, mesh=0)],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=pos), material=0)])],
        materials=[dict(name="Metal")],
        **fields,
    )


class Semantics(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = self.enterContext(library(self.path / "library.db"))
        self.assets = self.path / "assets"
        self.assets.mkdir()
        self.ledger = Ledger(self.db)
        self.root = add(self.ledger, self.assets, "tester")

    def analyze(self, file="a.glb", **fields):
        (self.assets / file).write_bytes(model(**fields))
        run = archive.analyze_file(self.ledger, self.root, file)["id"]
        report = archive.report(self.db, run)
        nodes = {
            c["locator"]: c["id"]
            for c in report["report"]["facts"]["graph"]["components"]
        }
        return run, nodes["/nodes/1"], nodes["/nodes/2"]

    def trace(self, result):
        scope = result["scope"]
        read = archive.report if scope["kind"] == "glb" else snapshots.report
        item = read(self.db, scope["id"])
        for paths in result["evidence"].values():
            for path in paths:
                obj = item
                for key in path:
                    obj = obj[key]
        for c in result["candidates"]:
            for ref in c["support"] + c["counter"]:
                if ref.startswith("note:"):
                    self.assertEqual(
                        result["notes"][int(ref.split(":")[1])]["subject"],
                        scope["subject"],
                    )
                else:
                    self.assertTrue(result["evidence"][ref])
            self.assertEqual(c["verification"], "unknown")
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_e05_name_only(self):
        run, node, _ = self.analyze()
        result = sem.infer(self.db, node, run=run)
        self.trace(result)
        self.assertIsNone(result["scope"]["version"])
        (candidate,) = result["candidates"]
        self.assertEqual(candidate["value"], "studio:sword")
        self.assertEqual(candidate["support"], ["name"])
        self.assertEqual(candidate["confidence"], "low")
        self.assertIn("material", result["evidence"])
        self.assertNotIn("mount", result["evidence"])

    def test_e06_author_conflict(self):
        run, node, other = self.analyze(name="Merged")
        note = sem.Note(
            "glb", run, node, "detachable_part", "visor", "manifest#visor", "author-v1"
        )
        result = sem.infer(self.db, node, run=run, notes=[note])
        self.trace(result)
        (c,) = result["candidates"]
        self.assertTrue(c["conflict"])
        self.assertEqual(c["origin"], "declared")
        self.assertIn("primitive", c["counter"])
        self.assertIn("single_primitive_no_child", c["reasons"])
        self.assertEqual(result["notes"][0]["reference"], "manifest#visor")
        with self.assertRaises(ValueError):
            sem.infer(self.db, other, run=run, notes=[note])

    def test_e07_repeat_and_scope(self):
        run, node, other = self.analyze(mounted=True, animated=True)
        archive.bind(self.db, run, "asset", "v1", "tester", "fixture", name="A")
        before = self.db.total_changes
        result = sem.infer(self.db, node, run=run, version="v1")
        self.trace(result)
        (c,) = result["candidates"]
        self.assertTrue({"motion", "mount", "parent"} <= set(c["support"]))
        self.assertEqual(c["confidence"], "medium")
        self.assertEqual(c["origin"], "inferred")
        self.assertEqual(result, sem.infer(self.db, node, run=run, version="v1"))
        self.assertEqual(self.db.total_changes, before)
        sibling = sem.infer(self.db, other, run=run)
        self.assertEqual(sibling["candidates"][0]["support"], ["name"])
        later, later_node, _ = self.analyze("b.glb")
        for subject, version in [(node, None), (later_node, "v1")]:
            with self.assertRaises(ValueError):
                sem.infer(self.db, subject, run=later, version=version)

    def test_ambiguous_and_conflicting_notes(self):
        from blender_mcp_studio.taxonomy import Taxonomy

        run, node, _ = self.analyze(name="Mount")
        terms = Taxonomy().extend(
            (Path(__file__).parent / "fixtures" / "vehicles.json").read_text(
                encoding="utf-8"
            )
        )
        candidates = sem.infer(self.db, node, run=run, taxonomy=terms)["candidates"]
        self.assertEqual(
            {c["value"] for c in candidates}, {"studio:mount", "example.vehicles:mount"}
        )
        self.assertTrue(all("ambiguous_name" in c["reasons"] for c in candidates))
        run, node, _ = self.analyze("hand.glb", name="Hand")
        notes = [
            sem.Note("glb", run, node, "visible_fingers", n, f"photo-{n}", "visual-v1")
            for n in (5, 4)
        ]
        result = sem.infer(self.db, node, run=run, notes=notes)
        self.assertEqual(
            result, sem.infer(self.db, node, run=run, notes=reversed(notes))
        )
        self.trace(result)
        seen = [c for c in result["candidates"] if c["predicate"] == "visible_fingers"]
        self.assertTrue(all(c["conflict"] for c in seen))
        self.assertEqual(len(seen), 2)

    def test_reject_incomplete(self):
        run, node, _ = self.analyze()
        self.db.execute("update scan_runs set status='active' where id=?", (run,))
        with self.assertRaises(ValueError):
            sem.infer(self.db, node, run=run)
        with self.assertRaises(ValueError):
            sem.infer(self.db, node, run=run, snapshot="wrong")

    @unittest.skipUnless(BIN, "real Blender")
    def test_e08_hand(self):
        path = self.path / "hand.blend"
        subprocess.run(
            [
                BIN,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "--offline-mode",
                "--python-exit-code",
                "7",
                "-P",
                str(Path(__file__).with_name("semantic_fixture.py")),
                "--",
                str(path),
            ],
            env={**os.environ, "HOME": str(self.path)},
            timeout=45,
            check=True,
        )

        def capture(level):
            sid = snapshots.capture_file(
                self.db,
                path,
                binary=BIN,
                level=level,
                trusted=True,
                allowed=lambda: True,
            )["snapshotId"]
            report = snapshots.report(self.db, sid)["report"]
            ids = {
                v["name"]: k
                for k, v in report["graph"]["nodes"].items()
                if v["kind"] == "OBJECT"
            }
            return sid, report, ids

        sid, report, ids = capture("rig")
        hand = ids["Hand"]
        bones = [
            k
            for k, v in report["rig"]["bones"].items()
            if v["name"].startswith("digit/")
        ]
        note = sem.Note(
            "scene",
            sid,
            hand,
            "visible_fingers",
            5,
            "semantic_fixture.py#faces",
            "fixture-outline-v1",
        )
        result = sem.infer(
            self.db, hand, snapshot=sid, notes=[note], finger_bones=bones
        )
        self.trace(result)
        self.assertEqual(
            {c["predicate"]: c["value"] for c in result["candidates"]},
            {"term": "studio:hand", "visible_fingers": 5, "weighted_finger_bones": 3},
        )
        self.assertFalse(any(c["conflict"] for c in result["candidates"]))
        with self.assertRaises(ValueError):
            sem.infer(self.db, ids["Sword"], snapshot=sid, finger_bones=bones)
        self.assertIn(
            "mount", sem.infer(self.db, ids["Sword"], snapshot=sid)["evidence"]
        )
        animation, _, objects = capture("animation")
        motion = sem.infer(self.db, objects["Sword"], snapshot=animation)
        self.trace(motion)
        self.assertIn("motion", motion["evidence"])
        with self.assertRaises(ValueError):
            sem.infer(self.db, objects["Hand"], snapshot=animation, notes=[note])
