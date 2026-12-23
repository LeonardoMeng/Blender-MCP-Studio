from io import BytesIO
import struct
import unittest

from blender_mcp_studio.analysis import analyze, Limits
from test_preflight import glb


class Fixture:
    def __init__(self):
        self.data = bytearray()
        self.views = []
        self.accessors = []

    def add(self, rows, shape="VEC3", component=5126, normalized=False):
        self.data.extend(bytes(-len(self.data) % 4))
        start = len(self.data)
        fmt = {5121: "B", 5123: "H", 5126: "f"}[component]
        for row in rows:
            self.data.extend(struct.pack("<" + fmt * len(row), *row))
        self.accessors.append(
            dict(
                bufferView=len(self.views),
                type=shape,
                componentType=component,
                normalized=normalized,
                count=len(rows),
            )
        )
        self.views.append(
            dict(buffer=0, byteOffset=start, byteLength=len(self.data) - start)
        )
        return len(self.views) - 1

    def make(self, **fields):
        return glb(
            bytes(self.data), accessors=self.accessors, bufferViews=self.views, **fields
        )


def report(data, **limits):
    return analyze("rig.glb", BytesIO(data), rig=True, limits=Limits(**limits))


def weighted(weights, joints=None, component=5126, extra=False):
    f = Fixture()
    attrs = dict(
        POSITION=f.add([(0, 0, 0)] * len(weights)),
        JOINTS_0=f.add(joints or [(0, 1, 0, 0)] * len(weights), "VEC4", 5121),
        WEIGHTS_0=f.add(weights, "VEC4", component, component != 5126),
    )
    if extra:
        attrs.update(
            JOINTS_1=f.add([(1, 0, 0, 0)] * len(weights), "VEC4", 5123),
            WEIGHTS_1=f.add([(0.25, 0, 0, 0)] * len(weights), "VEC4"),
        )
    return f.make(
        nodes=[dict(mesh=0, skin=0), dict(children=[2]), {}],
        skins=[dict(joints=[1, 2])],
        meshes=[dict(primitives=[dict(mode=0, attributes=attrs)])],
    )


class RigTests(unittest.TestCase):
    def rig(self, data):
        r = report(data)
        self.assertEqual(r["status"], "valid", r["diagnostics"])
        return r["facts"]["rig"]

    def test_c05_intermediate_node(self):
        f = Fixture()
        matrices = f.add(
            [(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, -y, 0, 1) for y in (6, 0, 3)],
            "MAT4",
        )
        data = f.make(
            nodes=[
                dict(children=[1]),
                dict(translation=[0, 1, 0], children=[2]),
                dict(translation=[0, 2, 0], children=[3]),
                dict(translation=[0, 3, 0]),
            ],
            skins=[dict(skeleton=0, joints=[3, 0, 2], inverseBindMatrices=matrices)],
        )
        skin = self.rig(data)["skins"][0]
        self.assertEqual(skin["roots"], [0])
        self.assertEqual(skin["tips"], [3])
        self.assertEqual([j["node"] for j in skin["joints"]], [3, 0, 2])
        self.assertEqual([j["depth"] for j in skin["joints"]], [2, 0, 1])
        self.assertEqual(skin["joints"][2]["parent_joint"], 0)
        self.assertEqual(skin["joints"][2]["local_matrix"][13], 2)
        self.assertEqual(skin["joints"][2]["world_matrix"][13], 3)
        self.assertEqual(skin["joints"][0]["chain_length_m"], 6)
        self.assertEqual([m[13] for m in skin["inverse_bind"]["values"]], [-6, 0, -3])

    def test_c06_anomalies(self):
        r = report(weighted([(0.25, 0.75, 0, 0), (0, 0, 0, 0), (0.5, 0, 0, 0)]))
        self.assertEqual(r["status"], "invalid")
        p = r["facts"]["rig"]["bindings"][0]["parts"][0]
        self.assertEqual(p["vertex_influences"], [2, 0, 1])
        self.assertEqual(p["joint_coverage"], [2, 1])
        self.assertEqual(p["zero_vertices"], [1])
        self.assertEqual(
            p["non_unit"], [dict(vertex=1, sum=0), dict(vertex=2, sum=0.5)]
        )
        self.assertEqual(
            p["positive_weights"], dict(min=0.25, max=0.75, mean=0.5, count=3)
        )

    def test_c07_shared_hip(self):
        f = Fixture()
        pos = f.add([(0, 0, 0)])
        joint = f.add([(1, 0, 0, 0)], "VEC4", 5121)
        w = f.add([(1, 0, 0, 0)], "VEC4")
        data = f.make(
            nodes=[
                dict(name="hip", children=[1, 2]),
                dict(name="body"),
                dict(name="skirt"),
                dict(mesh=0, skin=0),
                dict(mesh=0, skin=1),
            ],
            skins=[dict(joints=[0, 1]), dict(joints=[2, 0])],
            meshes=[
                dict(
                    primitives=[
                        dict(
                            mode=0,
                            attributes=dict(POSITION=pos, JOINTS_0=joint, WEIGHTS_0=w),
                        )
                    ]
                )
            ],
        )
        rig = self.rig(data)
        self.assertEqual([j["node"] for j in rig["shared_joints"]], [0])
        self.assertEqual(
            rig["shared_joints"][0]["skins"], [s["id"] for s in rig["skins"]]
        )
        self.assertEqual([s["tips"] for s in rig["skins"]], [[1], [2]])
        self.assertEqual([s["joints"][1]["node"] for s in rig["skins"]], [1, 0])
        self.assertEqual(len(rig["bindings"]), 2)
        self.assertNotEqual(rig["bindings"][0]["skin"], rig["bindings"][1]["skin"])

    def test_c08_same_names(self):
        data = glb(
            nodes=[
                dict(children=[1, 3]),
                dict(name="chain", children=[2], translation=[1, 0, 0]),
                dict(name="tip", translation=[0, 1, 0]),
                dict(name="chain", children=[4], translation=[0, 3, 0]),
                dict(name="tip", translation=[-1, 0, 0]),
            ],
            skins=[dict(joints=list(range(5)))],
        )
        skin = self.rig(data)["skins"][0]
        self.assertEqual(skin["branches"], [0])
        self.assertEqual(skin["tips"], [2, 4])
        self.assertEqual(
            [skin["joints"][i]["chain_length_m"] for i in skin["tips"]], [2, 4]
        )
        self.assertNotEqual(skin["joints"][2]["id"], skin["joints"][4]["id"])

    def test_c09_morphs(self):
        f = Fixture()
        pos = f.add([(1, 0, 0), (2, 1, 0), (3, 0, 0)])
        a = f.add([(3, 4, 0), (0, 1e-7, 0), (0, 0, -2)])
        b = f.add([(0, 0, 0)] * 3)
        inp = f.add([(0,), (1,)], "SCALAR")
        out = f.add([(0,), (0,), (1,), (0,)], "SCALAR")
        data = f.make(
            nodes=[dict(mesh=0), dict(mesh=0, weights=[0.75, 0])],
            meshes=[
                dict(
                    weights=[0.25, 0.5],
                    extras={"targetNames": ["Smile", "Smile"]},
                    primitives=[
                        dict(
                            attributes={"POSITION": pos},
                            targets=[{"POSITION": a}, {"POSITION": b}],
                        )
                    ],
                )
            ],
            animations=[
                dict(
                    samplers=[dict(input=inp, output=out)],
                    channels=[dict(sampler=0, target=dict(node=1, path="weights"))],
                )
            ],
        )
        mesh = self.rig(data)["morphs"][0]
        self.assertEqual(
            [i["effective"] for i in mesh["instances"]], [[0.25, 0.5], [0.75, 0]]
        )
        self.assertEqual([len(i["channels"]) for i in mesh["instances"]], [0, 1])
        first, second = mesh["targets"]
        self.assertEqual(first["name"], second["name"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["affected"], 2)
        self.assertEqual(second["affected"], 0)
        self.assertEqual(first["max_displacement_m"], 5)
        self.assertEqual(first["parts"][0]["affected_bounds"]["size"], [2, 0, 0])

    def test_packed_and_multiple_sets(self):
        for typ, den in [(5121, 255), (5123, 65535)]:
            rig = self.rig(weighted([(1, den - 1, 0, 0)], component=typ))
            self.assertAlmostEqual(
                rig["bindings"][0]["parts"][0]["positive_weights"]["min"], 1 / den
            )
        p = self.rig(weighted([(0.5, 0.25, 0, 0)], extra=True))["bindings"][0]["parts"][
            0
        ]
        self.assertEqual(p["sets"], 2)
        self.assertEqual(p["vertex_influences"], [2])
        self.assertEqual(p["joint_coverage"], [1, 1])

    def test_invalid_weights(self):
        for data in (
            weighted([(1, 0, 0, 0)], [(4, 0, 0, 0)]),
            weighted([(float("nan"), 0, 0, 0)]),
            glb(nodes=[{}], skins=[dict(joints=[0, 0])]),
        ):
            result = report(data)
            self.assertEqual(result["status"], "invalid")
            self.assertIn("graph", result["facts"])
            self.assertTrue(result["diagnostics"])

    def test_budget_and_isolation(self):
        data = weighted([(1, 0, 0, 0)] * 3)
        for limits in (dict(rig_items=1), dict(rig_work=1)):
            r = report(data, **limits)
            self.assertEqual(r["status"], "skipped")
            self.assertNotIn("rig", r["facts"])
        r = analyze("a.glb", BytesIO(data), geometry=True)
        self.assertNotIn("rig", r["facts"])
        r = analyze("a.glb", BytesIO(data), geometry=True, rig=True)
        self.assertIn("rig", r["facts"])
        self.assertIn("geometry", r["facts"])

    def test_distinct_skirt_and_body(self):
        f = Fixture()

        def mesh(name, slot):
            attrs = dict(
                POSITION=f.add([(0, 0, 0), (0, 1, 0), (1, 0, 0)]),
                JOINTS_0=f.add([(0, slot, 0, 0)] * 3, "VEC4", 5121),
                WEIGHTS_0=f.add([(0.25, 0.75, 0, 0)] * 3, "VEC4"),
            )
            return dict(name=name, primitives=[dict(attributes=attrs)])

        data = f.make(
            nodes=[
                dict(children=[1, 2]),
                {},
                dict(children=[3]),
                {},
                dict(mesh=0, skin=0),
                dict(mesh=1, skin=1),
            ],
            skins=[dict(joints=[0, 1]), dict(joints=[0, 2, 3])],
            meshes=[mesh("body", 1), mesh("skirt", 2)],
        )
        rig = self.rig(data)
        body, skirt = rig["bindings"]
        self.assertNotEqual(body["mesh"], skirt["mesh"])
        self.assertEqual(body["parts"][0]["joint_coverage"], [3, 3])
        self.assertEqual(skirt["parts"][0]["joint_coverage"], [3, 0, 3])
        self.assertEqual([s["node"] for s in rig["shared_joints"]], [0])

    def test_unavailable_matrix_and_unpaired_weights(self):
        data = glb(
            nodes=[{}, dict(mesh=0, skin=0)],
            skins=[dict(joints=[0], inverseBindMatrices=0)],
            buffers=[dict(uri="missing.bin", byteLength=64)],
            bufferViews=[dict(buffer=0, byteLength=64)],
            accessors=[
                dict(type="MAT4", count=1, componentType=5126, bufferView=0),
                dict(type="VEC4", count=1, componentType=5121),
            ],
            meshes=[dict(primitives=[dict(attributes=dict(JOINTS_0=1), mode=0)])],
        )
        r = report(data)
        rig = r["facts"]["rig"]
        self.assertEqual(rig["skins"][0]["inverse_bind"]["status"], "unknown")
        self.assertEqual(rig["skins"][0]["roots"], [0])
        self.assertEqual(rig["bindings"][0]["parts"][0]["status"], "invalid")

    def test_sparse_morph_and_no_name(self):
        data = glb(
            bytes([1, 0, 0, 0]) + struct.pack("<3f", 0, 0, 2),
            bufferViews=[
                dict(buffer=0, byteLength=1),
                dict(buffer=0, byteOffset=4, byteLength=12),
            ],
            accessors=[
                dict(type="VEC3", count=3, componentType=5126),
                dict(
                    type="VEC3",
                    count=3,
                    componentType=5126,
                    sparse=dict(
                        count=1,
                        indices=dict(bufferView=0, componentType=5121),
                        values=dict(bufferView=1),
                    ),
                ),
            ],
            meshes=[
                dict(
                    primitives=[
                        dict(attributes=dict(POSITION=0), targets=[dict(POSITION=1)])
                    ]
                )
            ],
        )
        mesh = self.rig(data)["morphs"][0]
        self.assertEqual(mesh["defaults"], [0.0])
        target = mesh["targets"][0]
        self.assertIsNone(target["name"])
        self.assertEqual(target["affected"], 1)
        self.assertEqual(target["max_displacement_m"], 2)
        self.assertEqual(target["affected_bounds"]["center"], [0, 0, 0])
