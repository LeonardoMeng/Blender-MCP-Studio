from io import BytesIO
from itertools import product
import math
import struct
import unittest
from blender_mcp_studio.analysis import analyze, Limits
from test_preflight import glb


def report(data, **limits):
    return analyze("asset.glb", BytesIO(data), geometry=True, limits=Limits(**limits))


def sample(points, indices=None, *, mode=4, nodes=None, scenes=None, **extra):
    raw = b"".join(struct.pack("<3f", *p) for p in points)
    views = [dict(buffer=0, byteLength=len(raw))]
    accessors = [dict(bufferView=0, componentType=5126, type="VEC3", count=len(points))]
    primitive = dict(attributes={"POSITION": 0}, material=0, mode=mode)
    if indices is not None:
        primitive["indices"] = 1
        views.append(dict(buffer=0, byteOffset=len(raw), byteLength=len(indices)))
        accessors.append(
            dict(bufferView=1, componentType=5121, type="SCALAR", count=len(indices))
        )
        raw += bytes(indices)
    return glb(
        raw,
        bufferViews=views,
        accessors=accessors,
        materials=[{}],
        scenes=scenes or [dict(nodes=[0])],
        nodes=nodes or [dict(mesh=0)],
        meshes=[dict(primitives=[primitive])],
        **extra,
    )


def cube(**kwargs):
    return sample(
        list(product((-1, 1), repeat=3)),
        [
            0,
            1,
            3,
            0,
            3,
            2,
            4,
            6,
            7,
            4,
            7,
            5,
            0,
            4,
            5,
            0,
            5,
            1,
            2,
            3,
            7,
            2,
            7,
            6,
            0,
            2,
            6,
            0,
            6,
            4,
            1,
            5,
            7,
            1,
            7,
            3,
        ],
        **kwargs,
    )


TRI = [(0, 0, 0), (2, 0, 0), (0, 1, 0)]


class Geometry(unittest.TestCase):
    def geometry(self, data):
        r = report(data)
        self.assertEqual(r["status"], "valid", r["diagnostics"])
        return r["facts"]["geometry"]

    def test_c01_indexed_cube(self):
        g = self.geometry(cube())
        self.assertEqual(
            g["resources"],
            dict(meshes=1, primitives=1, vertices=8, indices=36, triangles=12),
        )
        self.assertEqual(
            g["meshes"][0]["local_bounds"],
            dict(min=[-1] * 3, max=[1] * 3, size=[2] * 3, center=[0] * 3),
        )
        self.assertEqual(g["scenes"][0]["world_bounds"], g["meshes"][0]["local_bounds"])
        self.assertEqual(g["unit"], "m")
        self.assertEqual(g["pose"], "static_base")

    def test_c02_nonuniform(self):
        g = self.geometry(cube(nodes=[dict(mesh=0, scale=[2, 3, 4])]))
        self.assertEqual(g["meshes"][0]["local_bounds"]["size"], [2] * 3)
        self.assertEqual(g["instances"][0]["world_bounds"]["size"], [4, 6, 8])
        self.assertEqual(g["scenes"][0]["world_bounds"]["center"], [0] * 3)

    def test_c03_shared_mesh(self):
        data = cube(
            nodes=[dict(name="鞋", mesh=0, translation=[x, 0, 0]) for x in (-3, 3)],
            scenes=[dict(nodes=[0, 1]), dict(nodes=[1])],
        )
        r = report(data)
        g = r["facts"]["geometry"]
        self.assertEqual(len(g["meshes"]), 1)
        self.assertEqual(len({n["node"] for n in g["instances"]}), 2)
        self.assertEqual({n["mesh"] for n in g["instances"]}, {g["meshes"][0]["id"]})
        self.assertEqual(
            sum(c["kind"] == "material" for c in r["facts"]["graph"]["components"]), 1
        )
        self.assertEqual(g["resources"]["triangles"], 12)
        self.assertEqual(
            g["scenes"][0]["counts"],
            dict(vertices=16, indices=72, triangles=24, meshes=2, primitives=2),
        )
        self.assertEqual(g["scenes"][0]["world_bounds"]["size"], [8, 2, 2])
        self.assertEqual(g["scenes"][1]["counts"], g["resources"])

    def test_exact_rotation_and_parent(self):
        angle = math.pi / 8
        data = sample(
            TRI,
            nodes=[
                dict(children=[1], translation=[1, 2, 3]),
                dict(mesh=0, rotation=[0, 0, math.sin(angle), math.cos(angle)]),
            ],
        )
        box = self.geometry(data)["scenes"][0]["world_bounds"]
        self.assertAlmostEqual(box["max"][1], 2 + math.sqrt(2))
        self.assertAlmostEqual(box["min"][0], 1 - math.sqrt(0.5))

    def test_topologies(self):
        for mode, expected in enumerate((0, 0, 0, 0, 2, 4, 4)):
            g = self.geometry(sample(TRI * 2, mode=mode))
            self.assertEqual(g["resources"]["triangles"], expected)
            self.assertEqual(g["resources"]["indices"], 0)
        for mode in (1, 7, True):
            self.assertEqual(report(sample(TRI, mode=mode))["status"], "invalid")
        self.assertEqual(
            report(sample(TRI * 2, [0, 1, 2, 3], mode=5))["facts"]["geometry"][
                "resources"
            ]["triangles"],
            2,
        )

    def test_interleaved_attributes(self):
        raw = b"".join(struct.pack("<7f", 42, *v, 0, 0, 1) for v in TRI)
        data = glb(
            raw,
            bufferViews=[dict(buffer=0, byteLength=len(raw), byteStride=28)],
            accessors=[
                dict(
                    bufferView=0, byteOffset=offset, count=3, componentType=5126, type=t
                )
                for offset, t in [(4, "VEC3"), (16, "VEC3"), (4, "VEC2"), (4, "VEC4")]
            ],
            meshes=[
                dict(
                    primitives=[
                        dict(
                            attributes=dict(
                                POSITION=0, NORMAL=1, TEXCOORD_0=2, COLOR_0=3, TANGENT=3
                            )
                        )
                    ]
                )
            ],
        )
        part = self.geometry(data)["meshes"][0]["parts"][0]
        self.assertEqual(
            part["attributes"],
            dict(normal=True, tangent=True, uv=["TEXCOORD_0"], colors=["COLOR_0"]),
        )
        self.assertEqual(part["local_bounds"]["max"], [2, 1, 0])

    def test_sparse_zero_base(self):
        data = glb(
            bytes([1, 2, 0, 0]) + struct.pack("<6f", 2, 0, 0, 0, 1, 0),
            bufferViews=[
                dict(buffer=0, byteLength=2),
                dict(buffer=0, byteOffset=4, byteLength=24),
            ],
            accessors=[
                dict(
                    componentType=5126,
                    type="VEC3",
                    count=3,
                    sparse=dict(
                        count=2,
                        indices=dict(bufferView=0, componentType=5121),
                        values=dict(bufferView=1),
                    ),
                )
            ],
            meshes=[dict(primitives=[dict(attributes=dict(POSITION=0))])],
        )
        self.assertEqual(
            self.geometry(data)["meshes"][0]["local_bounds"]["max"], [2, 1, 0]
        )

    def test_partial_external_and_unreachable(self):
        data = glb(
            buffers=[dict(uri="../external.bin", byteLength=36)],
            bufferViews=[dict(buffer=0, byteLength=36)],
            accessors=[
                dict(bufferView=0, componentType=5126, type="VEC3", count=3),
                dict(componentType=5126, type="VEC3", count=3),
            ],
            meshes=[
                dict(primitives=[dict(attributes=dict(POSITION=i))]) for i in (0, 1)
            ],
            nodes=[dict(mesh=0), dict(mesh=1)],
            scenes=[dict(nodes=[0])],
        )
        result = report(data)
        self.assertEqual(result["status"], "unknown")
        g = result["facts"]["geometry"]
        self.assertIsNone(g["scenes"][0]["world_bounds"])
        self.assertEqual(g["resources"]["meshes"], 2)
        self.assertEqual(g["scenes"][0]["counts"]["meshes"], 1)
        self.assertEqual(g["meshes"][1]["local_bounds"]["size"], [0] * 3)

    def test_invalid_and_limits(self):
        r = report(sample([(math.nan, 0, 0)] * 3))
        self.assertEqual(r["status"], "invalid")
        self.assertIsNone(r["facts"]["geometry"]["meshes"][0]["local_bounds"])
        r = report(cube(), geometry_work=15)
        self.assertEqual(r["status"], "skipped")
        self.assertNotIn("geometry", r["facts"])
        self.assertIn("graph", r["facts"])
        self.assertNotIn(
            "geometry", analyze("x.glb", BytesIO(cube()), structure=True)["facts"]
        )

    def test_multiple_primitives_and_missing_position(self):
        data = glb(
            accessors=[dict(type="VEC3", componentType=5126, count=3)],
            meshes=[
                dict(
                    primitives=[
                        dict(attributes=dict(POSITION=0)),
                        dict(attributes=dict(NORMAL=0)),
                    ]
                )
            ],
            nodes=[dict(mesh=0)],
            scenes=[dict(nodes=[0])],
        )
        result = report(data)
        self.assertEqual(result["status"], "unknown")
        g = result["facts"]["geometry"]
        self.assertEqual(g["resources"]["primitives"], 2)
        self.assertEqual(g["resources"]["vertices"], 6)
        self.assertEqual(g["meshes"][0]["parts"][0]["status"], "measured")
        self.assertIsNone(g["meshes"][0]["local_bounds"])
        self.assertIsNone(g["scenes"][0]["world_bounds"])

    def test_instancing_extension(self):
        data = cube(nodes=[dict(mesh=0, extensions={"EXT_mesh_gpu_instancing": {}})])
        result = report(data)
        self.assertEqual(result["status"], "unsupported")
        self.assertNotIn("scenes", result["facts"]["geometry"])
