import hashlib
from io import BytesIO
import math
from pathlib import Path
import tempfile
import unittest

from blender_mcp_studio.analysis import Limits, analyze
from blender_mcp_studio.ledger import Ledger
from blender_mcp_studio.library import (
    library,
    transaction,
    register_component,
    trace_component,
)
from blender_mcp_studio.scanner import add, validate
from test_preflight import glb


def report(data, **limits):
    return analyze("model.glb", BytesIO(data), structure=True, limits=Limits(**limits))


def shoes(reverse=False):
    nodes = [dict(name="鞋", mesh=0, translation=[x, 0, 0]) for x in (-1, 1)]
    return glb(
        scene=0,
        scenes=[dict(nodes=[0, 1])],
        nodes=nodes[::-1] if reverse else nodes,
        accessors=[dict(componentType=5126, type="VEC3", count=3)],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0), material=0)])],
        materials=[dict(name="皮革")],
    )


class Structure(unittest.TestCase):
    def graph(self, data):
        result = report(data)
        self.assertEqual(result["status"], "valid", result)
        graph = result["facts"]["graph"]
        self.assertEqual(graph["sha256"], hashlib.sha256(data).hexdigest())
        self.objects = {o["locator"]: o for o in graph["components"]}
        self.by_id = {o["id"]: o for o in graph["components"]}
        self.assertEqual(len(self.objects), len(graph["components"]))
        self.assertEqual(len(self.by_id), len(self.objects))
        self.edges = graph["links"]
        for edge in self.edges:
            for end in ("source", "target"):
                self.assertEqual(self.by_id[edge[end]]["kind"], edge[end + "_kind"])
        return graph

    def targets(self, locator, relation):
        return [
            self.by_id[e["target"]]["locator"]
            for e in self.edges
            if e["source"] == self.objects[locator]["id"] and e["relation"] == relation
        ]

    def test_c03_shared_shoes(self):
        graph = self.graph(shoes())
        self.assertEqual(graph["default_scene"], self.objects["/scenes/0"]["id"])
        self.assertEqual(len(self.objects), 6)
        for i, x in enumerate((-1, 1)):
            path = f"/nodes/{i}"
            self.assertEqual(self.objects[path]["world_matrix"][12], x)
            self.assertEqual(self.targets(path, "uses_mesh"), ["/meshes/0"])
        self.assertEqual(
            self.targets("/meshes/0", "has_primitive"), ["/meshes/0/primitives/0"]
        )
        self.assertEqual(
            self.targets("/meshes/0/primitives/0", "uses_material"), ["/materials/0"]
        )

    def test_c04_composition(self):
        q = math.sqrt(0.5)
        data = glb(
            scenes=[dict(nodes=[2]), dict(nodes=[2])],
            nodes=[
                dict(matrix=[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 3, 0, 1]),
                dict(translation=[2, 0, 0], children=[0]),
                dict(
                    rotation=[0, 0, q, q],
                    translation=[10, 0, 0],
                    scale=[2, 1, 1],
                    children=[1],
                ),
            ],
        )
        graph = self.graph(data)
        self.assertIsNone(graph["default_scene"])
        self.assertEqual(self.targets("/nodes/2", "parent_of"), ["/nodes/1"])
        self.assertEqual(self.targets("/nodes/1", "parent_of"), ["/nodes/0"])
        for scene in (0, 1):
            self.assertEqual(
                self.targets(f"/scenes/{scene}", "root_node"), ["/nodes/2"]
            )
        leaf = self.objects["/nodes/0"]
        self.assertEqual(leaf["local_matrix"][12:15], [0, 3, 0])
        for got, want in zip(
            leaf["world_matrix"],
            [0, 2, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 7, 4, 0, 1],
            strict=True,
        ):
            self.assertAlmostEqual(got, want)

    def test_c13_identity(self):
        first = self.graph(shoes())
        ids = set(self.by_id)
        self.assertEqual(first, self.graph(shoes()))
        self.graph(shoes(reverse=True))
        self.assertFalse(ids.intersection(self.by_id))
        self.assertEqual(self.objects["/nodes/0"]["local_matrix"][12], 1)
        self.assertEqual(first, self.graph(shoes()))

    def test_c13_confirmed_versions(self):
        # Exercise the existing identity boundary without auto-importing a graph.
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = base / "versions.db"
        with library(path) as db, transaction(db):
            db.execute("INSERT INTO assets VALUES('a','Shoes')")
            for version, data in (("v1", shoes()), ("v2", shoes(True))):
                graph = self.graph(data)
                digest = graph["sha256"]
                db.execute("INSERT INTO blobs VALUES(?,?)", (digest, len(data)))
                db.execute(
                    "INSERT INTO asset_versions VALUES(?,'a',?,'fixture',NULL)",
                    (version, digest),
                )

            def register(version, component, **kwargs):
                return register_component(
                    db,
                    version,
                    "node",
                    component["locator"],
                    component,
                    "glb-structure-1",
                    "test review",
                    **kwargs,
                )

            self.graph(shoes())
            old = register("v1", self.objects["/nodes/0"])
            logical = trace_component(db, old)["component_id"]
            self.graph(shoes(True))
            other = register("v2", self.objects["/nodes/0"])
            self.assertNotEqual(trace_component(db, other)["component_id"], logical)
            with self.assertRaises(ValueError):
                register("v2", self.objects["/nodes/1"], component_id=logical)
            confirmed = register(
                "v2", self.objects["/nodes/1"], component_id=logical, basis="human"
            )
        with library(path) as db:
            self.assertEqual(
                trace_component(db, old)["component_id"],
                trace_component(db, confirmed)["component_id"],
            )
            self.assertNotEqual(old, confirmed)

    def test_relations(self):
        primitive = dict(
            attributes={"POSITION": 0}, material=0, targets=[{"POSITION": 0}]
        )
        data = glb(
            nodes=[dict(mesh=0, skin=0), {}],
            skins=[dict(joints=[1], skeleton=1)],
            accessors=[
                dict(componentType=5126, type="VEC3", count=3),
                dict(componentType=5126, type="SCALAR", count=1),
            ],
            meshes=[dict(primitives=[primitive, primitive])],
            materials=[
                dict(
                    normalTexture=dict(index=0),
                    pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)),
                )
            ],
            textures=[dict(source=0, sampler=0)],
            samplers=[{}],
            images=[dict(uri="data:image/png;base64,AA==")],
            animations=[
                dict(
                    samplers=[dict(input=1, output=1)],
                    channels=[dict(sampler=0, target=dict(node=0, path="weights"))],
                )
            ],
        )
        result = report(data)
        self.assertEqual(result["status"], "unknown")
        graph = result["facts"]["graph"]
        self.objects = {o["locator"]: o for o in graph["components"]}
        self.by_id = {o["id"]: o for o in graph["components"]}
        self.edges = graph["links"]
        self.assertEqual(self.targets("/nodes/0", "bound_to"), ["/skins/0"])
        self.assertEqual(self.targets("/skins/0", "has_joint"), ["/nodes/1"])
        self.assertEqual(self.targets("/textures/0", "uses_image"), ["/images/0"])
        self.assertEqual(
            self.targets("/materials/0", "uses_texture"), ["/textures/0"] * 2
        )
        self.assertEqual(
            self.targets("/animations/0/channels/0", "animates"), ["/nodes/0"]
        )
        self.assertEqual(
            self.targets("/meshes/0", "has_morph_target"),
            self.targets("/meshes/0/primitives/1", "contributes_to"),
        )
        self.assertEqual(len(self.targets("/meshes/0", "has_morph_target")), 1)

    def test_invalid(self):
        for nodes in (
            [dict(children=[1]), dict(children=[0])],
            [dict(mesh=8)],
            [dict(translation=[1, 2])],
            [dict(rotation=[0, 0, 0, 0])],
            [dict(scale=[True, 1, 1])],
            [dict(matrix=[0] * 16, translation=[0, 0, 0])],
            [dict(scale=[1e300] * 3, children=[1]), dict(scale=[1e300] * 3)],
        ):
            result = report(glb(nodes=nodes))
            self.assertEqual(result["status"], "invalid")
            self.assertNotIn("graph", result["facts"])
            self.assertTrue(result["diagnostics"][0]["location"])
        self.assertEqual(
            report(glb(nodes=[dict(mesh=2)]))["diagnostics"][0]["location"],
            "nodes/0/mesh",
        )

    def test_limits_and_opt_in(self):
        result = report(shoes(), graph_items=6)
        self.assertEqual(result["status"], "skipped")
        self.assertNotIn("graph", result["facts"])
        self.assertNotIn("graph", analyze("a.glb", BytesIO(shoes()))["facts"])

    def test_authorized(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        db = self.enterContext(library(base / "db"))
        ledger = Ledger(db)
        root = base / "root"
        root.mkdir()
        path = root / "鞋.glb"
        path.write_bytes(shoes())
        key = add(ledger, root, "test")
        result = validate(ledger, key, path.name, structure=True)
        self.assertEqual(result["facts"]["graph"], self.graph(shoes()))
        self.assertEqual(path.read_bytes(), shoes())
        for table in ("components", "locations", "assets", "component_links"):
            self.assertFalse(db.execute("SELECT * FROM " + table).fetchall())
        ledger.revoke(key, "end")
        with self.assertRaises(PermissionError):
            validate(ledger, key, path.name, structure=True)
