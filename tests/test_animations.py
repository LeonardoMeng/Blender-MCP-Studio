from io import BytesIO
import unittest
from test_rig import Fixture
from test_preflight import glb
from blender_mcp_studio.analysis import Limits, analyze


def report(data, **limits):
    return analyze("角色.glb", BytesIO(data), animations=True, limits=Limits(**limits))


def curve(
    f,
    times,
    values,
    path="translation",
    node=0,
    interpolation="LINEAR",
    shape="VEC3",
    component=5126,
):
    sampler = dict(
        input=f.add([(t,) for t in times], "SCALAR"),
        output=f.add(values, shape, component, component != 5126),
        interpolation=interpolation,
    )
    return sampler, dict(node=node, path=path)


def clip(*curves, name="动作"):
    return dict(
        name=name,
        samplers=[s for s, _ in curves],
        channels=[dict(sampler=i, target=t) for i, (_, t) in enumerate(curves)],
    )


def multiple():
    f = Fixture()
    a = curve(f, [0.5, 0.75, 2], [(0, 0, 0), (1, 0, 0), (3, 0, 0)])
    b = curve(f, [0, 3], [(1, 1, 1), (2, 2, 2)], "scale", 1, "STEP")
    c = curve(f, [1, 1.5, 4.5], [(1, 0, 0), (2, 0, 0), (3, 0, 0)], node=1)
    return f.make(
        nodes=[dict(children=[1]), {}],
        skins=[dict(joints=[1])],
        animations=[clip(a, b), clip(c)],
    )


def mixed():
    f = Fixture()
    pos = f.add([(0, 0, 0)] * 3)
    rotation = curve(
        f, [0, 1], [(0, 0, 0, 1), (0, 0, 1, 0)], "rotation", 0, shape="VEC4"
    )
    weights = curve(
        f,
        [0, 1],
        [(x,) for x in (-1, -2, 0, 0.25, 3, 4, 5, 6, 1, 0.5, 7, 8)],
        "weights",
        1,
        "CUBICSPLINE",
        "SCALAR",
    )
    return f.make(
        nodes=[{}, dict(mesh=0)],
        skins=[dict(joints=[0])],
        meshes=[
            dict(
                primitives=[
                    dict(
                        attributes={"POSITION": pos},
                        targets=[{"POSITION": pos}, {"POSITION": pos}],
                    )
                ]
            )
        ],
        animations=[clip(rotation, weights)],
    )


class AnimationTests(unittest.TestCase):
    def test_c11(self):
        r = report(multiple())
        self.assertEqual(r["status"], "valid")
        a, b = r["facts"]["animations"]["clips"]
        self.assertEqual(a["name"], b["name"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(
            [c["locator"] for c in (a, b)], ["/animations/0", "/animations/1"]
        )
        self.assertEqual(
            (a["start"], a["end"], a["duration"], a["keyframes"]), (0, 3, 3, 5)
        )
        self.assertEqual((b["start"], b["end"], b["duration"]), (1, 4.5, 3.5))
        x, y = a["channels"]
        self.assertEqual(x["times"], [0.5, 0.75, 2])
        self.assertEqual(x["intervals"], [0.25, 1.25])
        self.assertNotIn("fps", x)
        self.assertEqual([x["interpolation"], y["interpolation"]], ["LINEAR", "STEP"])
        self.assertEqual(a["target_joints"], [y["node"]])
        self.assertEqual(len(a["target_nodes"]), 2)
        self.assertEqual(b["channels"][0]["joint_slots"][0]["slot"], 0)

    def test_c12(self):
        r = analyze(
            "face.glb",
            BytesIO(mixed()),
            animations=True,
            rig=True,
            materials=True,
            geometry=True,
        )
        self.assertEqual(r["status"], "valid", r["diagnostics"])
        facts = r["facts"]
        rig = facts["rig"]
        rotation, weights = facts["animations"]["clips"][0]["channels"]
        self.assertEqual(rotation["node"], rig["skins"][0]["joints"][0]["id"])
        self.assertEqual(rotation["values"][1], [0, 0, 1, 0])
        mesh = rig["morphs"][0]
        self.assertEqual(weights["morph_targets"], [t["id"] for t in mesh["targets"]])
        self.assertEqual(mesh["instances"][0]["channels"], [weights["id"]])
        self.assertEqual(weights["values"], [[0, 0.25], [1, 0.5]])
        self.assertEqual(weights["in_tangents"], [[-1, -2], [5, 6]])
        self.assertEqual(weights["out_tangents"], [[3, 4], [7, 8]])
        self.assertEqual(weights["keyframes"], 2)

    def test_invalid_isolation(self):
        f = Fixture()
        good = curve(f, [0, 1], [(1, 2, 3)] * 2)
        bad = curve(f, [1, 1], [(0, 0, 0)] * 2, "scale")
        r = report(f.make(nodes=[{}], animations=[clip(good, bad), clip(good)]))
        self.assertEqual(r["status"], "invalid")
        a, b = r["facts"]["animations"]["clips"]
        self.assertIsNone(a["duration"])
        self.assertEqual(a["channels"][0]["values"][1], [1, 2, 3])
        self.assertEqual(a["channels"][1]["status"], "invalid")
        self.assertEqual(b["duration"], 1)

    def test_malformed(self):
        f = Fixture()
        good = curve(f, [0], [(0, 0, 0)])
        cases = [
            clip(good, good),
            clip(curve(f, [0, 1], [(1, 2, 3)])),
            clip(curve(f, [-1], [(0, 0, 0)])),
            clip(curve(f, [0], [(float("nan"), 0, 0)])),
            clip(curve(f, [0], [(0, 0, 0, 0)], "rotation", shape="VEC4")),
            clip(curve(f, [0], [(0,)], "weights", shape="SCALAR")),
            clip(curve(f, [0], [(0, 0, 0)], interpolation="OTHER")),
        ]
        r = report(f.make(nodes=[{}], animations=cases))
        self.assertEqual(len(r["diagnostics"]), len(cases))
        self.assertTrue(
            all(c["status"] == "incomplete" for c in r["facts"]["animations"]["clips"])
        )

    def test_single_key_packed(self):
        f = Fixture()
        a = curve(f, [2], [(0, 0, 0, 255)], "rotation", shape="VEC4", component=5121)
        r = report(f.make(nodes=[{}], animations=[clip(a)]))
        c = r["facts"]["animations"]["clips"][0]
        self.assertEqual(c["duration"], 0)
        self.assertEqual(c["channels"][0]["values"], [[0, 0, 0, 1]])

    def test_external(self):
        data = glb(
            nodes=[{}],
            buffers=[dict(uri="missing", byteLength=12)],
            bufferViews=[dict(buffer=0, byteLength=12)],
            accessors=[
                dict(type="SCALAR", componentType=5126, count=1),
                dict(type="VEC3", componentType=5126, count=1, bufferView=0),
            ],
            animations=[clip((dict(input=0, output=1), dict(node=0, path="scale")))],
        )
        r = report(data)
        self.assertEqual(r["status"], "unknown")
        self.assertIsNone(r["facts"]["animations"]["clips"][0]["duration"])

    def test_budget_and_opt_in(self):
        r = report(multiple(), animation_values=3)
        self.assertEqual(r["status"], "skipped")
        self.assertIn("graph", r["facts"])
        self.assertNotIn("animations", r["facts"])
        self.assertNotIn(
            "animations", analyze("x.glb", BytesIO(multiple()), structure=True)["facts"]
        )
        self.assertEqual(report(glb())["facts"]["animations"]["clips"], [])

    def test_shared_sampler_and_skin_coverage(self):
        f = Fixture()
        a = clip(curve(f, [0, 1], [(0, 0, 0), (1, 0, 0)]))
        a["channels"].append(dict(sampler=0, target=dict(node=1, path="translation")))
        data = f.make(
            nodes=[dict(children=[1]), {}],
            skins=[dict(joints=[0, 1]), dict(joints=[1])],
            animations=[a],
        )
        result = report(data)["facts"]["animations"]["clips"][0]
        self.assertEqual(len(result["target_joints"]), 2)
        self.assertEqual(
            [o["slot"] for o in result["channels"][1]["joint_slots"]], [1, 0]
        )
        self.assertEqual(
            result["channels"][0]["values"], result["channels"][1]["values"]
        )

    def test_sparse_translation(self):
        import struct

        raw = (
            struct.pack("<2f", 0, 2) + bytes([1, 0, 0, 0]) + struct.pack("<3f", 1, 2, 3)
        )
        data = glb(
            raw,
            nodes=[{}],
            bufferViews=[
                dict(buffer=0, byteLength=8),
                dict(buffer=0, byteOffset=8, byteLength=1),
                dict(buffer=0, byteOffset=12, byteLength=12),
            ],
            accessors=[
                dict(bufferView=0, type="SCALAR", componentType=5126, count=2),
                dict(
                    type="VEC3",
                    componentType=5126,
                    count=2,
                    sparse=dict(
                        count=1,
                        indices=dict(bufferView=1, componentType=5121),
                        values=dict(bufferView=2),
                    ),
                ),
            ],
            animations=[
                clip((dict(input=0, output=1), dict(node=0, path="translation")))
            ],
        )
        channel = report(data)["facts"]["animations"]["clips"][0]["channels"][0]
        self.assertEqual(channel["values"], [[0, 0, 0], [1, 2, 3]])
        self.assertEqual(channel["interpolation"], "LINEAR")

    def test_signed_quantized_rotation(self):
        data = glb(
            bytes([0, 0, 0, 0, 0, 0, 166, 90]),
            nodes=[{}],
            bufferViews=[
                dict(buffer=0, byteLength=4),
                dict(buffer=0, byteOffset=4, byteLength=4),
            ],
            accessors=[
                dict(type="SCALAR", componentType=5126, count=1, bufferView=0),
                dict(
                    type="VEC4",
                    componentType=5120,
                    count=1,
                    normalized=True,
                    bufferView=1,
                ),
            ],
            animations=[clip((dict(input=0, output=1), dict(node=0, path="rotation")))],
        )
        r = report(data)
        self.assertEqual(r["status"], "valid")
        self.assertAlmostEqual(
            r["facts"]["animations"]["clips"][0]["channels"][0]["values"][0][2],
            -90 / 127,
        )

    def test_cubic_quaternion_derivatives(self):
        f = Fixture()
        frames = [(0, 0, 0, 0), (0, 0, 0, 1), (3, 0, 0, 0)] * 2
        a = clip(
            curve(
                f, [0, 1], frames, "rotation", interpolation="CUBICSPLINE", shape="VEC4"
            )
        )
        r = report(f.make(nodes=[{}], animations=[a]))
        self.assertEqual(r["status"], "valid")
        channel = r["facts"]["animations"]["clips"][0]["channels"][0]
        self.assertEqual(channel["out_tangents"][0], [3, 0, 0, 0])
        self.assertEqual(channel["values"], [[0, 0, 0, 1]] * 2)
