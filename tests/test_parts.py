import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import archive, catalog, library as store, parts, snapshots
from blender_mcp_studio.capture import summary
from blender_mcp_studio.ledger import Ledger, Scope
from blender_mcp_studio.naming import Names, words
from blender_mcp_studio.scanner import add
from blender_mcp_studio.taxonomy import Taxonomy
from test_semantics import model

BIN = os.getenv("STUDIO_TEST_BLENDER")


class Naming(unittest.TestCase):
    def setUp(self):
        self.names = Names(Taxonomy())

    def test_affixes(self):
        for name in [
            "1H_Sword",
            "Sword.001",
            "swords",
            "KnightSword_R",
            "长剑",
            "SWORD02",
        ]:
            with self.subTest(name=name):
                self.assertIn("studio:sword", self.names.terms(name))
        for name in ["Swordfish", "Password", "", "___", "123"]:
            with self.subTest(name=name):
                self.assertNotIn("studio:sword", self.names.terms(name))
        self.assertEqual(words("WhaleTail_L.003"), ["whale", "tail", "l", "003"])

    def test_query(self):
        for query in [
            "鲸鱼尾巴",
            "鲸鱼的尾巴",
            "whale tail",
            "WhaleTail",
            "the Whale's tails",
        ]:
            with self.subTest(query=query):
                ids = [i for _, i in self.names.concepts(query)]
                self.assertIn({"studio:whale"}, ids)
                self.assertIn({"studio:tail"}, ids)
        self.assertEqual(
            self.names.concepts("飞机耳"), [("飞机耳", {"studio:airplane-ear"})]
        )
        self.assertEqual(self.names.concepts("未知尾巴")[0], ("未知", set()))


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = self.base / "library.db"
        self.db = self.enterContext(store.library(self.path))

    def mark(self, subject, **kw):
        return parts.mark(self.db, subject, author="tester", reason="fixture", **kw)

    def only(self, query, **kw):
        (item,) = catalog.search(self.db, query, **kw)["items"]
        return item


class Glb(Base):
    def setUp(self):
        super().setUp()
        self.assets = self.base / "assets"
        self.assets.mkdir()
        self.ledger = Ledger(self.db)
        self.root = add(self.ledger, self.assets, "tester")

    def analyze(self, file="hero.glb", name="1H_Sword"):
        (self.assets / file).write_bytes(model(name=name))
        return archive.analyze_file(self.ledger, self.root, file)["id"]

    def test_search_and_view(self):
        run = self.analyze()
        for query in ["剑", "sword", "武器", "1h", "hero sword"]:
            with self.subTest(query=query):
                item = self.only(query)
                self.assertEqual(item["id"], "glb:" + run)
                self.assertEqual(item["hitCount"], 2)
        self.assertEqual(
            self.only("metal")["hits"][0]["matched"][0]["evidence"], "detail_name"
        )
        self.assertTrue(self.only("hero")["nameMatched"])
        self.assertFalse(catalog.search(self.db, "尾巴")["items"])
        self.assertFalse(catalog.search(self.db, "sword 尾巴")["items"])
        self.assertEqual(self.only("")["componentCount"], 3)
        with self.assertRaises(ValueError):
            catalog.search(self.db, "___")
        with self.assertRaises(ValueError):
            catalog.search(self.db, "", limit=51)
        page = catalog.search(self.db, "", asset="glb:" + run, limit=2)
        self.assertEqual((page["total"], page["nextOffset"]), (3, 2))
        uid = self.only("sword")["hits"][0]["id"]
        view = catalog.component(self.db, "glb:" + run, uid)
        self.assertEqual(view["component"]["parent"]["name"], "Root")
        self.assertEqual(view["geometry"]["triangles"], 2)
        self.assertEqual(view["component"]["materials"], ["Metal"])
        json.dumps(view, allow_nan=False)

    def test_primitive_mark(self):
        run = self.analyze(name="Body")
        view = self.only("body")["hits"][0]["id"]
        region = catalog.component(self.db, "glb:" + run, view)["geometry"]["regions"][
            0
        ]
        self.mark(region["primitive"], run=run, part="尾巴", origins=["鲸鱼"])
        hit = self.only("鲸鱼尾巴")["hits"][0]
        self.assertEqual({m["evidence"] for m in hit["matched"]}, {"human_mark"})
        # The owner's name does not describe a marked region.
        self.assertFalse(catalog.search(self.db, "body whale")["items"])
        measured = catalog.component(self.db, "glb:" + run, hit["id"])["marks"][0]
        self.assertFalse(measured["wholeComponent"])
        self.assertEqual(measured["measured"]["bounds"]["size"], [3, 1, 0])
        with self.assertRaisesRegex(ValueError, "primitive itself"):
            self.mark(hit["id"], run=run, part="尾巴", materials=["Metal"])
        # New content never inherits a mark, but the old one stays discoverable.
        self.analyze(name="Body2")
        self.assertFalse(catalog.search(self.db, "尾巴")["items"])
        self.assertEqual(self.only("")["outdatedMarks"], 1)

    def test_authorization(self):
        run = self.analyze()
        self.ledger.revoke(self.root, "tester")
        self.assertFalse(catalog.search(self.db, "sword")["items"])
        with self.assertRaisesRegex(ValueError, "unauthorized"):
            catalog.search(self.db, "", asset="glb:" + run)
        self.ledger.grant(self.root, "t", "exclude", Scope(exclude=("hero.glb",)))
        self.assertFalse(catalog.search(self.db)["items"])
        self.ledger.revoke(self.root, "tester")
        self.ledger.grant(self.root, "t", "again")
        self.assertTrue(catalog.search(self.db)["items"])


def scene(geometry=True):
    data = summary(
        "active", None, "Demo", sessionId="s", connectionId="c", saveState="unsaved"
    )
    data["graph"] = dict(
        nodes={
            "h": dict(kind="OBJECT", name="Head", objectType="MESH"),
            "t": dict(kind="OBJECT", name="Tail_A", objectType="MESH"),
            "m": dict(kind="MATERIAL", name="EarBlue"),
        },
        edges=[dict(source="h", relation="material", target="m")],
    )

    def box(low, high):
        return dict(min=low, max=high, size=[b - a for a, b in zip(low, high)])

    if geometry:
        data["level"] = "geometry"
        islands = [
            dict(faces=1, bounds=box([-3, 0, 0], [-2, 0, 2])),
            dict(faces=1, bounds=box([2, 0, 0], [3, 0, 2])),
        ]
        whole = box([-3, 0, 0], [3, 0, 2])
        data["geometry"] = dict(
            objectId="h",
            coordinates="XYZ",
            metersPerUnit=1.0,
            source=dict(
                vertices=12,
                faces=3,
                triangles=6,
                localBounds=whole,
                regions=[
                    dict(slot=0, material="Skin", faces=1, islandCount=0, islands=[]),
                    dict(
                        slot=1,
                        material="EarBlue",
                        faces=2,
                        islandCount=2,
                        islands=islands,
                    ),
                ],
            ),
            evaluated=dict(worldBounds=whole),
        )
    return data


class Scene(Base):
    def save(self, **kw):
        return snapshots.save_active(self.db, scene(**kw), allowed=lambda: True)[
            "snapshotId"
        ]

    def test_region(self):
        sid = self.save()
        self.assertFalse(catalog.search(self.db, "鲸鱼耳朵")["items"])
        self.assertEqual(
            self.only("耳朵")["hits"][0]["matched"][0]["evidence"], "detail_name"
        )
        mark = self.mark(
            "h",
            snapshot=sid,
            part="耳朵",
            origins=["whale"],
            forms=["飞机耳"],
            materials=["EarBlue"],
        )
        for query in ["鲸鱼耳朵", "飞机耳", "whale ears"]:
            hit = self.only(query)["hits"][0]
            self.assertEqual(hit["name"], "Head")
            self.assertEqual(hit["mark"]["regions"], ["EarBlue"])
        self.assertFalse(catalog.search(self.db, "精灵耳朵")["items"])
        self.assertFalse(catalog.search(self.db, "鲸鱼 头")["items"])
        measured = catalog.component(self.db, "scene:" + sid, "h")["marks"][0][
            "measured"
        ]
        self.assertEqual(measured["pieceCount"], 2)
        self.assertEqual(measured["pieces"][0]["sizeRatioToObject"], [0.1667, None, 1])
        self.assertEqual(self.only("尾巴")["hits"][0]["name"], "Tail_A")
        parts.revoke(self.db, mark["id"], "tester", "mistake")
        self.assertFalse(catalog.search(self.db, "飞机耳")["items"])
        self.assertEqual(parts.history(self.db)[0]["revoke_reason"], "mistake")
        with self.assertRaisesRegex(ValueError, "already revoked"):
            parts.revoke(self.db, mark["id"], "tester", "again")

    def test_reject(self):
        sid = self.save()
        for kw, reason in [
            (dict(part="鲸鱼"), "ambiguous part"),
            (dict(part="耳朵", origins=["外星"]), "ambiguous origin"),
            (dict(part="耳朵", materials=["Missing"]), "No faces"),
        ]:
            with self.subTest(kw=kw), self.assertRaisesRegex(ValueError, reason):
                self.mark("h", snapshot=sid, **kw)
        with self.assertRaisesRegex(ValueError, "geometry snapshot"):
            self.mark("t", snapshot=sid, part="尾巴", materials=["EarBlue"])
        with self.assertRaisesRegex(ValueError, "Unknown scene object"):
            self.mark("m", snapshot=sid, part="耳朵")
        self.assertFalse(parts.history(self.db))

    def test_append_only(self):
        self.mark("t", snapshot=self.save(), part="尾巴")
        for sql in ["DELETE FROM part_marks", "UPDATE part_marks SET reason='x'"]:
            with self.assertRaises(sqlite3.DatabaseError):
                self.db.execute(sql)


class Reading(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "a.db"

    def test_never_creates_or_migrates(self):
        with self.assertRaisesRegex(ValueError, "No local library"):
            with catalog.reading(self.path):
                pass
        self.assertFalse(self.path.exists())
        with patch.object(store, "MIGRATIONS", store.MIGRATIONS[:6]):
            with store.library(self.path):
                pass
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "upgrade"):
            with catalog.reading(self.path):
                pass
        self.assertEqual(self.path.read_bytes(), before)
        with store.library(self.path):
            pass
        self.assertEqual(len(list(self.path.parent.glob("*.v6-*.bak"))), 1)
        with catalog.reading(self.path) as db:
            self.assertEqual(catalog.search(db)["total"], 0)
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM assets")


@unittest.skipUnless(BIN, "opt-in real Blender")
class RealBlender(Base):
    def test_ears_on_head_mesh(self):
        file = self.base / "角色.blend"
        subprocess.run(
            [
                BIN,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "7",
                "--python",
                str(Path(__file__).with_name("part_fixture.py")),
                "--",
                str(file),
            ],
            check=True,
            timeout=25,
            stdout=subprocess.PIPE,
            env={**os.environ, "HOME": str(self.base)},
        )
        original = file.read_bytes()
        sid = snapshots.capture_file(
            self.db,
            file,
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="geometry",
            object_name="Head",
        )["snapshotId"]
        self.assertEqual(file.read_bytes(), original)
        uid = self.only("head")["hits"][0]["id"]
        self.mark(
            uid, snapshot=sid, part="耳朵", origins=["鲸鱼"], materials=["EarBlue"]
        )
        # A second capture of identical content sees the same mark.
        later = snapshots.capture_file(
            self.db,
            file,
            allowed=lambda: True,
            trusted=True,
            binary=BIN,
            level="structure",
        )["snapshotId"]
        self.assertEqual(self.only("鲸鱼耳朵")["id"], "scene:" + later)
        view = catalog.component(self.db, "scene:" + later, uid)
        self.assertEqual(
            [r["islandCount"] for r in view["geometry"]["regions"]], [1, 2]
        )
        measured = view["marks"][0]["measured"]
        self.assertEqual(
            [p["bounds"]["size"] for p in measured["pieces"]], [[1, 0, 2]] * 2
        )


if __name__ == "__main__":
    unittest.main()
