import base64
import hashlib
from io import BytesIO
import struct
import unittest
from unittest.mock import patch
import zlib

from blender_mcp_studio.analysis import analyze, Limits
from test_preflight import glb


def png(width=2, height=3):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes((width * 3 + 1) * height)))
        + chunk(b"IEND", b"")
    )


def inline(raw, mime="image/png"):
    return {"uri": "data:" + mime + ";base64," + base64.b64encode(raw).decode()}


def report(data, **limits):
    return analyze("asset.glb", BytesIO(data), materials=True, limits=Limits(**limits))


def fixture():
    image = png()
    return glb(
        b"abcd" + image,
        bufferViews=[dict(buffer=0, byteOffset=4, byteLength=len(image))],
        images=[dict(bufferView=0, mimeType="image/png"), inline(image)],
        samplers=[{}],
        textures=[dict(source=0, sampler=0), dict(source=1)],
        materials=[
            dict(
                name="A",
                pbrMetallicRoughness=dict(
                    baseColorTexture=dict(index=0, texCoord=1),
                    metallicRoughnessTexture=dict(index=1),
                ),
            ),
            dict(name="B", normalTexture=dict(index=0, texCoord=2, scale=0.25)),
        ],
    )


class Materials(unittest.TestCase):
    def test_c10(self):
        r = report(fixture())
        self.assertEqual(r["status"], "valid", r)
        m = r["facts"]["materials"]
        digest = hashlib.sha256(png()).hexdigest()
        self.assertEqual(
            m["contents"],
            {
                digest: dict(
                    bytes=len(png()),
                    format="image/png",
                    width=2,
                    height=3,
                    status="measured",
                )
            },
        )
        self.assertEqual([i["sha256"] for i in m["images"]], [digest, digest])
        self.assertNotEqual(m["images"][0]["id"], m["images"][1]["id"])
        self.assertEqual(
            [t["image"] for t in m["textures"]], [i["id"] for i in m["images"]]
        )
        a, b = m["materials"]
        self.assertEqual([s["uv"] for s in a["slots"]], [1, 0])
        self.assertEqual(b["slots"][0]["uv"], 2)
        self.assertEqual(b["slots"][0]["scale"], 0.25)
        self.assertEqual(a["slots"][0]["texture"], b["slots"][0]["texture"])
        self.assertEqual(
            sum(e["relation"] == "uses_texture" for e in r["facts"]["graph"]["links"]),
            3,
        )

    def test_c14(self):
        uris = [
            "../missing.png",
            "file:///untrusted.png",
            "https://example.invalid/img",
        ]
        data = glb(
            images=[{"uri": uri} for uri in uris],
            textures=[dict(source=i) for i in range(3)],
            materials=[dict(emissiveTexture=dict(index=2))],
        )
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("os.open", side_effect=AssertionError),
            patch("socket.socket", side_effect=AssertionError),
            patch("socket.getaddrinfo", side_effect=AssertionError),
        ):
            r = report(data)
        self.assertEqual(r["status"], "unknown")
        m = r["facts"]["materials"]
        self.assertEqual([im["uri"] for im in m["images"]], uris)
        self.assertEqual([im["status"] for im in m["images"]], ["unknown"] * 3)
        self.assertEqual(m["contents"], {})
        self.assertEqual(len(r["dependencies"]), 3)
        self.assertEqual(
            m["materials"][0]["slots"][0]["texture"], m["textures"][2]["id"]
        )

    def test_factors(self):
        data = glb(
            images=[inline(png())],
            textures=[dict(source=0)],
            extensionsUsed=["KHR_texture_transform"],
            materials=[
                {},
                dict(
                    alphaMode="MASK",
                    alphaCutoff=0.4,
                    doubleSided=True,
                    emissiveFactor=[0.1, 0.2, 0.3],
                    pbrMetallicRoughness=dict(
                        baseColorFactor=[0.1, 0.2, 0.3, 0.4],
                        metallicFactor=0.3,
                        roughnessFactor=0.75,
                    ),
                    occlusionTexture=dict(
                        index=0,
                        strength=0.4,
                        texCoord=1,
                        extensions={
                            "KHR_texture_transform": dict(texCoord=2, scale=[3, 4])
                        },
                    ),
                    extensions={"KHR_materials_unlit": {}},
                ),
            ],
        )
        d, m = report(data)["facts"]["materials"]["materials"]
        self.assertEqual(d["base_color"], [1] * 4)
        self.assertEqual(d["alpha_mode"], "OPAQUE")
        self.assertEqual(
            (m["metallic"], m["roughness"], m["alpha_cutoff"]), (0.3, 0.75, 0.4)
        )
        self.assertTrue(m["double_sided"])
        self.assertEqual(m["emissive"], [0.1, 0.2, 0.3])
        self.assertEqual(m["extensions"], ["KHR_materials_unlit"])
        slot = m["slots"][0]
        self.assertEqual(
            (slot["uv"], slot["effective_uv"], slot["strength"]), (1, 2, 0.4)
        )
        self.assertEqual(slot["transform"]["scale"], [3, 4])

    def test_jpeg_header(self):
        # APP segment followed by a progressive frame header. No pixel decoding.
        raw = bytes.fromhex(
            "ffd8 ffe0 0004 0000 ffc2 000b 08 0003 0005 01 01 11 00 ffd9"
        )
        r = report(glb(images=[inline(raw, "image/jpeg")]))
        item = next(iter(r["facts"]["materials"]["contents"].values()))
        self.assertEqual((item["width"], item["height"]), (5, 3))

    def test_invalid_and_independent(self):
        bad = bytearray(png())
        bad[16] ^= 1
        r = report(
            glb(
                images=[
                    inline(bad),
                    inline(png(), "image/jpeg"),
                    {"uri": "data:image/png;base64,!!!"},
                    inline(png()),
                ],
                materials=[
                    dict(doubleSided="no"),
                    dict(pbrMetallicRoughness=dict(metallicFactor=2)),
                    {},
                ],
            )
        )
        self.assertEqual(r["status"], "invalid")
        m = r["facts"]["materials"]
        self.assertEqual(
            [im["status"] for im in m["images"]], ["invalid"] * 3 + ["measured"]
        )
        self.assertEqual(
            [mat["status"] for mat in m["materials"]],
            ["invalid", "invalid", "measured"],
        )

    def test_unsupported(self):
        r = report(glb(images=[inline(b"webp", "image/webp")]))
        self.assertEqual(r["status"], "unsupported")
        self.assertNotIn(
            "width", next(iter(r["facts"]["materials"]["contents"].values()))
        )

    def test_external_buffer(self):
        data = glb(
            buffers=[dict(uri="other.bin", byteLength=64)],
            bufferViews=[dict(buffer=0, byteLength=64)],
            images=[dict(bufferView=0, mimeType="image/png")],
        )
        r = report(data)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["facts"]["materials"]["contents"], {})

    def test_limit_and_alias(self):
        raw = png()
        data = glb(
            raw,
            bufferViews=[dict(buffer=0, byteLength=len(raw))],
            images=[dict(bufferView=0, mimeType="image/png")] * 2,
        )
        self.assertEqual(report(data, image_bytes=len(raw))["status"], "valid")
        r = report(data, image_bytes=len(raw) - 1)
        self.assertEqual(r["status"], "skipped")
        self.assertEqual(r["facts"]["materials"]["contents"], {})

    def test_opt_in(self):
        data = fixture()
        old = analyze("x.glb", BytesIO(data), structure=True)
        self.assertEqual(old["status"], "unknown")
        self.assertNotIn("materials", old["facts"])
        r = analyze("x.glb", BytesIO(data), rig=True, geometry=True, materials=True)
        self.assertTrue({"rig", "geometry", "graph", "materials"}.issubset(r["facts"]))

    def test_required_extensions(self):
        extensions = [
            "KHR_texture_transform",
            "KHR_materials_emissive_strength",
            "KHR_materials_unlit",
        ]
        data = glb(
            extensionsUsed=extensions,
            extensionsRequired=extensions,
            materials=[
                dict(
                    extensions={
                        "KHR_materials_unlit": {},
                        "KHR_materials_emissive_strength": {"emissiveStrength": 2.5},
                    }
                )
            ],
        )
        r = report(data)
        self.assertEqual(r["status"], "valid")
        m = r["facts"]["materials"]["materials"][0]
        self.assertTrue(m["unlit"])
        self.assertEqual(m["emissive_strength"], 2.5)
        self.assertEqual(
            report(glb(extensionsRequired=["UNHANDLED"]))["status"], "unsupported"
        )
