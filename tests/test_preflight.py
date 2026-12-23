from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio.analysis import Limits, analyze
from blender_mcp_studio.ledger import Ledger, Scope
from blender_mcp_studio.library import library
from blender_mcp_studio.scanner import add, validate


def chunk(kind, data):
    data += (b" " if kind == b"JSON" else b"\0") * (-len(data) % 4)
    return struct.pack("<I4s", len(data), kind) + data


def glb(binary=None, **fields):
    doc = {"asset": {"version": "2.0"}, **fields}
    if binary is not None:
        doc.setdefault("buffers", [{"byteLength": len(binary)}])
    body = chunk(b"JSON", json.dumps(doc).encode())
    if binary is not None:
        body += chunk(b"BIN\0", binary)
    return struct.pack("<4sII", b"glTF", 2, len(body) + 12) + body


def check(data, **limits):
    return analyze("手.GLB", BytesIO(data), limits=Limits(**limits))


def geometry(**overrides):
    accessor = dict(bufferView=0, componentType=5126, type="VEC3", count=2)
    return glb(
        bytes(24),
        bufferViews=[dict(buffer=0, byteLength=24)],
        accessors=[{**accessor, **overrides}],
    )


class Reader(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(analyze("model.fbx", None)["status"], "unsupported")
        self.assertEqual(check(geometry())["status"], "valid")

    def test_c14(self):
        data = glb(
            images=[{"uri": "../missing.png"}, {"uri": "https://example.invalid/file"}],
            buffers=[{"uri": "file:///missing", "byteLength": 10}],
        )
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("os.open", side_effect=AssertionError),
            patch("socket.socket", side_effect=AssertionError),
        ):
            report = check(data)
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(len(report["dependencies"]), 3)
        self.assertEqual(report["facts"]["version"], "2.0")

    def test_c15(self):
        ext = "KHR_draco_mesh_compression"
        report = check(
            glb(
                b"data",
                extensionsRequired=[ext],
                extensionsUsed=[ext],
                bufferViews=[dict(buffer=0, byteLength=4)],
                accessors=[dict(componentType=5126, count=3, type="VEC3")],
                meshes=[
                    dict(
                        primitives=[
                            dict(
                                attributes={"POSITION": 0},
                                extensions={
                                    ext: dict(bufferView=0, attributes={"POSITION": 0})
                                },
                            )
                        ]
                    )
                ],
            )
        )
        self.assertEqual(report["status"], "unsupported")
        self.assertIn(ext, report["diagnostics"][0]["reason"])
        self.assertEqual(report["facts"]["version"], "2.0")

    def test_c16(self):
        for data in (
            glb()[:-1],
            glb()[:12] + struct.pack("<I", 9999) + glb()[16:],
            geometry(count=3),
            geometry(byteOffset=1),
            geometry(componentType=999),
            geometry(type=[]),
            geometry(count=True),
            glb(bytes(8), bufferViews=[dict(buffer=0, byteLength=9)]),
            glb(bytes(8), bufferViews=[dict(buffer=0, byteLength=8, byteStride=6)]),
            glb(
                bytes(8),
                bufferViews=[dict(buffer=0, byteLength=8, byteStride=4)],
                accessors=[
                    dict(bufferView=0, componentType=5126, type="VEC2", count=1)
                ],
            ),
        ):
            with self.subTest(data=data):
                result = check(data)
                self.assertEqual(result["status"], "invalid")
                self.assertTrue(result["diagnostics"][0]["location"])
        self.assertEqual(check(glb())["status"], "valid")

    def test_primitive_indices(self):
        for last, status in ((2, "valid"), (3, "invalid")):
            data = glb(
                bytes(36) + bytes([0, 1, last]),
                bufferViews=[
                    dict(buffer=0, byteLength=36),
                    dict(buffer=0, byteOffset=36, byteLength=3),
                ],
                accessors=[
                    dict(bufferView=0, componentType=5126, type="VEC3", count=3),
                    dict(bufferView=1, componentType=5121, type="SCALAR", count=3),
                ],
                meshes=[dict(primitives=[dict(attributes={"POSITION": 0}, indices=1)])],
            )
            self.assertEqual(check(data)["status"], status)

    def test_diagnostic_limit(self):
        result = check(glb(images=[{"uri": "x"}] * 110, nodes=[dict(mesh=4)]))
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(len(result["diagnostics"]), 100)
        self.assertEqual(result["diagnostics"][-1]["status"], "invalid")

    def test_sparse(self):
        for indices, expected in [
            (b"\0\2", "valid"),
            (b"\2\0", "invalid"),
            (b"\0\3", "invalid"),
            (b"\1\1", "invalid"),
        ]:
            sample = glb(
                indices + bytes(10),
                bufferViews=[
                    dict(buffer=0, byteLength=2),
                    dict(buffer=0, byteOffset=4, byteLength=8),
                ],
                accessors=[
                    dict(
                        componentType=5126,
                        type="SCALAR",
                        count=3,
                        sparse=dict(
                            count=2,
                            indices=dict(bufferView=0, componentType=5121),
                            values=dict(bufferView=1),
                        ),
                    )
                ],
            )
            self.assertEqual(check(sample)["status"], expected)

    def test_matrix_padding(self):
        for size, expected in [(9, "invalid"), (11, "valid"), (12, "valid")]:
            data = glb(
                bytes(size),
                bufferViews=[dict(buffer=0, byteLength=size)],
                accessors=[
                    dict(bufferView=0, componentType=5121, type="MAT3", count=1)
                ],
            )
            self.assertEqual(check(data)["status"], expected)

    def test_reference_safety(self):
        for doc in (
            dict(nodes=[dict(children=[1]), dict(children=[0])]),
            dict(nodes=[dict(mesh=-1)]),
            dict(scenes=[dict(nodes=[True])]),
            dict(skins=[dict(joints=[4])]),
            dict(animations=[{}]),
            dict(textures=[dict(source=1)]),
        ):
            self.assertEqual(check(glb(**doc))["status"], "invalid")

    def test_limits(self):
        for limits in (
            dict(file_bytes=10),
            dict(json_bytes=10),
            dict(items=1),
            dict(seconds=0),
            dict(decoded_bytes=23),
        ):
            self.assertEqual(check(geometry(), **limits)["status"], "skipped")
        self.assertEqual(
            check(glb(nodes=[dict(children=[1]), {}]), depth=1)["status"], "skipped"
        )


class Authorized(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.db = self.enterContext(library(folder / "db"))
        self.ledger = Ledger(self.db)
        self.root = folder / "root"
        self.root.mkdir()
        self.path = self.root / "a.glb"
        self.path.write_bytes(geometry())
        self.id = add(self.ledger, self.root, "tester", Scope(exclude=("blocked.glb",)))

    def test_scope(self):
        for name in ("blocked.glb", "../a.glb", "/a.glb"):
            with self.assertRaises((PermissionError, ValueError)):
                validate(self.ledger, self.id, name)
        self.assertEqual(validate(self.ledger, self.id, "a.glb")["status"], "valid")
        self.assertEqual(
            self.db.execute("select coverage_complete from scan_runs").fetchone()[0], 0
        )
        self.assertFalse(self.db.execute("select * from locations").fetchall())
        self.assertEqual(self.path.read_bytes(), geometry())

    def test_change(self):
        def write(*args, **kwargs):
            self.path.write_bytes(glb())
            return {"status": "valid"}

        with (
            patch("blender_mcp_studio.analysis.analyze", write),
            self.assertRaises(OSError),
        ):
            validate(self.ledger, self.id, "a.glb")

    def test_revoke(self):
        def stop(*args, **kwargs):
            self.ledger.revoke(self.id, "stop")
            return {"status": "valid"}

        with (
            patch("blender_mcp_studio.analysis.analyze", stop),
            self.assertRaises(PermissionError),
        ):
            validate(self.ledger, self.id, "a.glb")
        self.assertEqual(
            self.db.execute("select status from scan_runs").fetchone()[0], "interrupted"
        )
