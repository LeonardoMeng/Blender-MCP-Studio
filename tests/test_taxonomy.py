import json
from pathlib import Path
import tempfile
import unittest

from blender_mcp_studio import archive
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.library import library
from blender_mcp_studio.scanner import add
from blender_mcp_studio.taxonomy import Taxonomy, VersionLabels
from test_scene_graph import shoes

VEHICLES = (Path(__file__).parent / "fixtures" / "vehicles.json").read_text(
    encoding="utf-8"
)


class Vocabulary(unittest.TestCase):
    def setUp(self):
        self.base = Taxonomy()
        self.labels = VersionLabels(self.base)

    def test_e01_knight(self):
        ids = [
            "studio:humanoid",
            "studio:knight",
            "studio:cartoon",
            "studio:low-poly",
            "studio:equipped",
        ]
        row = self.labels.register("v1", ids + ids)
        self.assertFalse(row.category_unknown)
        self.assertEqual(len(row.terms), len(ids))
        for term in ids + ["studio:organism"]:
            self.assertEqual(self.labels.versions_for(term), ("v1",))
        self.assertEqual(
            self.labels.versions_for("studio:organism", descendants=False), ()
        )
        self.labels.register("v2", ["studio:animal"])
        self.assertEqual(self.labels.versions_for("studio:organism"), ("v1", "v2"))
        self.assertEqual(self.labels.versions_for("studio:knight"), ("v1",))
        with self.assertRaisesRegex(ValueError, "Unknown term"):
            self.labels.register("v1", ["studio:knigth"])
        self.assertEqual(row, self.labels.get("v1"))

    def test_e02_aliases(self):
        terms = self.base.extend(VEHICLES)
        for name in ["骑士", "骑士角色", "ＫＮＩＧＨＴ", "  Armored   Knight  "]:
            self.assertEqual(terms.lookup(name), (terms.terms["studio:knight"],))
        matches = terms.lookup("mount")
        self.assertEqual(
            [(t.id, t.version, t.zh) for t in matches],
            [
                ("example.vehicles:mount", "1.0.0", "坐骑"),
                ("studio:mount", "1.1.0", "挂点"),
            ],
        )
        self.assertEqual(terms.lookup("Mount", dimension="role"), matches[1:])
        self.assertEqual(len(self.base.lookup("Mount")), 1)

    def test_e03_unknown_keeps_bound_structure(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve()
            assets = path / "assets"
            assets.mkdir()
            (assets / "unknown.glb").write_bytes(shoes())
            with library(path / "test.db") as db:
                ledger = Ledger(db)
                root = add(ledger, assets, "tester")
                run = archive.analyze_file(ledger, root, "unknown.glb")["id"]
                archive.bind(
                    db, run, "sample", "v3", "tester", "fixture", name="sample"
                )
                report = archive.report(db, run)
                version = report["bindings"][0]["version_id"]
                self.assertEqual(self.base.lookup("未命名甲"), ())
                item = self.labels.register(version, unresolved=["未命名甲"])
                self.assertTrue(item.category_unknown)
                self.assertEqual(item.unresolved, ("未命名甲",))
                self.assertFalse(item.terms)
                graph = report["report"]["facts"]["graph"]
                self.assertTrue(graph)
                self.assertEqual(
                    archive.report(db, run)["report"]["facts"]["graph"], graph
                )
                self.assertEqual(
                    db.execute("select count(*) from annotations").fetchone()[0], 0
                )
        self.assertTrue(self.labels.register("v4", ["studio:cartoon"]).category_unknown)

    def test_e04_extension(self):
        extended = self.base.extend(VEHICLES)
        self.assertEqual(
            extended.lineage("example.vehicles:car"),
            ("studio:artifact", "example.vehicles:vehicle", "example.vehicles:car"),
        )
        self.assertEqual(extended.lookup("轿车"), extended.lookup("automobile"))
        self.assertFalse(self.base.lookup("汽车"))
        with self.assertRaisesRegex(ValueError, "Namespace conflict"):
            extended.extend(VEHICLES.replace("1.0.0", "2.0.0"))
        for change, reason in [
            ({"id": "car"}, "Duplicate term"),
            ({"parent": "example.vehicles:car"}, "Parent cycle"),
            ({"parent": "other:missing"}, "other:missing"),
            ({"parent": "studio:cartoon"}, "cross-dimension"),
            ({"command": "do not run"}, "Invalid fields"),
            ({"aliases": "wrong"}, "Invalid aliases"),
        ]:
            pack = json.loads(VEHICLES)
            pack["terms"][1].update(change)
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, reason),
            ):
                self.base.extend(json.dumps(pack))
            self.assertFalse(self.base.lookup("汽车"))
            self.assertEqual(self.base.lookup("骑士")[0].id, "studio:knight")
        self.assertTrue(extended.lookup("汽车"))

    def test_invalid_packs(self):
        for raw in [
            '{"terms":[],"terms":[]}',
            "null",
            VEHICLES.replace("1.0.0", "x"),
            VEHICLES.replace("汽车", " "),
            VEHICLES.replace("example.vehicles", "studio"),
            VEHICLES.replace("载具", "\\u0000"),
            "[" * 3000,
            " " * 1000001,
        ]:
            with self.assertRaises(ValueError):
                self.base.extend(raw)
