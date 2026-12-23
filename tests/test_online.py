import asyncio
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import unittest
from unittest.mock import patch
import zlib

import httpx

from blender_mcp_studio import core, online, outer, server, starter
from test_outer import BIN, Folder


def png():
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))  # noqa: E731
    head = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    rows = zlib.compress((b"\0" + b"\x90\x60\x30" * 2) * 2)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


PNG = png()
FILES = "https://dl.polyhaven.org/file/"


def gltf(image="textures/wood%20diff.png"):
    """A post of 0.2 x 0.4 x 1 m, standing on the origin."""
    points = [(x, y, z) for x in (-0.1, 0.1) for y in (0, 1) for z in (-0.2, 0.2)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    index = [i for a, b, c, d in quads for i in (a, b, c, a, c, d)]
    blob = b"".join(struct.pack("<3f", *p) for p in points)
    blob += b"".join(struct.pack("<2f", p[0] * 5 + 0.5, p[1]) for p in points)
    blob += struct.pack("<36H", *index)
    view = lambda start, size: dict(buffer=0, byteOffset=start, byteLength=size)  # noqa: E731
    data = dict(
        asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, name="Post")],
        meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, TEXCOORD_0=1), indices=2, material=0)])],
        materials=[dict(name="Wood", pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))],
        textures=[dict(source=0)], images=[dict(uri=image)],
        buffers=[dict(uri="post.bin", byteLength=len(blob))],
        bufferViews=[view(0, 96), view(96, 64), view(160, 72)],
        accessors=[
            dict(bufferView=0, componentType=5126, count=8, type="VEC3", min=[-0.1, 0, -0.2], max=[0.1, 1, 0.2]),
            dict(bufferView=1, componentType=5126, count=8, type="VEC2"),
            dict(bufferView=2, componentType=5123, count=36, type="SCALAR"),
        ],
    )  # fmt: skip
    return json.dumps(data).encode(), blob


def hdr():
    row = bytes((128, 128, 128, 129)) * 8
    return b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 4 +X 8\n" + row * 4


class Haven:
    """A small stand-in for the service, with one asset of each kind."""

    def __init__(self):
        self.calls, self.agents, self.down = [], set(), False
        main, blob = gltf()
        self.blobs = {"post.gltf": main, "post.bin": blob, "wood.png": PNG, "sky.hdr": hdr()}
        entry = {n: self.entry(n) for n in self.blobs}
        nested = dict(gltf={"1k": dict(gltf=entry["post.gltf"] | dict(
            include={"post.bin": entry["post.bin"], "textures/wood diff.png": entry["wood.png"]}))})  # fmt: skip
        self.listing = dict(post=nested, planks=nested, sky=dict(hdri={"1k": dict(hdr=entry["sky.hdr"])}))
        self.info = {
            n: dict(
                type=t, name=n.title(), authors={"Ann": "All", "Bo": "Photos"}, tags=["wood"], files_hash="ab" * 20,
                description="A thing", thumbnail_url=f"https://cdn.polyhaven.com/{n}.png?width=256&format=webp",
            ) | ({} if t == 0 else dict(dimensions=[200, 400, 1000][: t + 1]))
            for n, t in (("post", 2), ("planks", 1), ("sky", 0))
        }  # fmt: skip

    def entry(self, name):
        data = self.blobs[name]
        return dict(url=FILES + name, size=len(data), md5=hashlib.md5(data).hexdigest())

    def __call__(self, request):
        self.calls.append(str(request.url))
        self.agents.add(request.headers["user-agent"])
        if self.down:
            raise httpx.ConnectError("down", request=request)
        host, path = request.url.host, request.url.path
        if host == "cdn.polyhaven.com":
            return httpx.Response(200, content=PNG)
        if host == "dl.polyhaven.org":
            return httpx.Response(200, content=self.blobs[path.rsplit("/", 1)[1]])
        name = path.rsplit("/", 1)[1]
        if path == "/search":
            hits = [dict(slug=n, score=1) for n in ("gone", "post")]
            return httpx.Response(200, json=dict(results=hits))
        if path == "/assets":
            return httpx.Response(200, json=self.info)
        table = self.info if path.startswith("/info/") else self.listing
        return httpx.Response(200, json=table[name]) if name in table else httpx.Response(404)


class Online(Folder):
    def setUp(self):
        super().setUp()
        self.haven = Haven()
        online._catalogs.clear()
        self.addCleanup(online._catalogs.clear)
        real = httpx.Client
        transport = httpx.MockTransport(self.haven)
        for change in (
            patch.dict(os.environ, STUDIO_ONLINE=str(self.root / "online")),
            patch.object(online.httpx, "Client", lambda **k: real(**k | dict(transport=transport))),
        ):
            change.start()
            self.addCleanup(change.stop)

    def left(self):
        return [p for n in ("online", "assets") for p in (self.root / n).glob("*")]


class Service(Online):
    def test_search_gives_license_author_and_picture(self):
        result, pictures = online.search("木桩")
        self.assertEqual([r["asset"] for r in result["results"]], ["post"])
        row = result["results"][0]
        self.assertEqual((row["license"], row["author"], row["sizeMeters"][2]), ("CC0-1.0", "Ann, Bo", 1))
        self.assertEqual(pictures, [PNG])
        online.search("again")
        self.assertEqual(sum("/assets" in c for c in self.haven.calls), 1)
        self.assertNotIn("python-httpx", " ".join(self.haven.agents))

    def test_search_tool_pairs_names_with_pictures(self):
        found = asyncio.run(server.search_online_assets("post"))
        self.assertEqual([c.type for c in found.content], ["text", "text", "image"])
        self.assertEqual(found.content[1].text, "post")

    def test_bad_requests_never_reach_the_network(self):
        for call in (
            lambda: online.search(" "), lambda: online.search("x", "sound"), lambda: online.search("x", limit=99),
            lambda: online.load("../x"), lambda: online.load("post", "64k"),
        ):  # fmt: skip
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(self.haven.calls, [])

    def test_failures_leave_nothing_behind(self):
        h, main = self.haven, self.haven.listing["post"]["gltf"]["1k"]["gltf"]
        bad = [
            ("server", dict(url="https://example.com/x")), ("server", dict(url="http://dl.polyhaven.org/x")),
            ("damaged", dict(md5="0" * 32)), ("size limit", dict(size=online.MAX_FILE + 1)),
            ("size limit", dict(size=1)), ("unsafe", dict(include={"../x.bin": h.entry("post.bin")})),
            ("not part", dict(include={})),
        ]  # fmt: skip
        with patch.object(starter, "_run", side_effect=AssertionError):
            for reason, change in bad:
                h.listing["post"] = dict(gltf={"1k": dict(gltf=main | change)})
                with self.subTest(change), self.assertRaisesRegex(ValueError, reason):
                    online.load("post")
            with self.assertRaisesRegex(ValueError, "Not available"):
                online.load("post", "4k")
            with self.assertRaisesRegex(ValueError, "no such"):
                online.load("absent")
            h.down = True
            with self.assertRaisesRegex(ValueError, "Cannot reach"):
                online.load("post")
        self.assertEqual(self.left(), [])

    def test_packed_model_is_valid_and_names_its_source(self):
        raw = self.root / "raw"
        (raw / "textures").mkdir(parents=True)
        main, blob = gltf()
        (raw / "main.gltf").write_bytes(main)
        (raw / "post.bin").write_bytes(blob)
        (raw / "textures/wood diff.png").write_bytes(PNG)
        source = dict(title="Post", author="Ann", url="u", license="CC0-1.0", provider="Poly Haven")
        data = online.pack(raw, source)
        (self.root / "assets").mkdir()
        core.asset_path("post.glb").write_bytes(data)
        self.assertEqual(core.measure("post.glb")["meshes"], 1)
        self.assertEqual(online.source_of("post.glb"), source | dict(file="post.glb"))
        size = struct.unpack("<I", data[12:16])[0]
        head, body = json.loads(data[20 : 20 + size]), data[28 + size :]
        view = head["bufferViews"][head["images"][0]["bufferView"]]
        self.assertEqual(body[view["byteOffset"] :][: view["byteLength"]], PNG)

    def test_unknown_origin_stays_unknown(self):
        (self.root / "assets").mkdir()
        for extras in ({}, dict(extras=[]), dict(extras=dict(studioSource=dict(license=["x"])))):
            text = json.dumps(dict(asset=dict(version="2.0") | extras)).encode()
            text += b" " * (-len(text) % 4)
            data = struct.pack("<4sIII4s", b"glTF", 2, 20 + len(text), len(text), b"JSON") + text
            core.asset_path("x.glb").write_bytes(data)
            found = online.source_of("x.glb")
            self.assertEqual((found["title"], found["license"]), ("x.glb", None))


@unittest.skipUnless(BIN, "requires Blender")
class Imported(Online):
    def test_model_is_measured_reused_and_credited_in_a_character(self):
        first = online.load("post", binary=BIN)
        for a, b in zip(first["measuredMeters"], (0.2, 0.4, 1)):
            self.assertAlmostEqual(a, b, places=3)
        self.assertTrue(Path(first["preview"]).read_bytes().startswith(b"\x89PNG"))
        count = len(self.haven.calls)
        again = online.load("post", binary=BIN)
        self.assertFalse(again["downloaded"])
        self.assertEqual(len(self.haven.calls), count + 1)
        self.assertEqual(online.imported()[0]["license"], "CC0-1.0")

        starter.choose_body("chibi", "a", binary=BIN)
        shape = dict(type="model", file=first["glb"], size=1, turn=[90, 0, 0], move=[0, 0, 0.5])
        made = outer.attach_parts("a", [dict(name="post", mount="rightGrip", shapes=[shape])], "b", binary=BIN)
        report = outer.check_character("b", binary=BIN)
        self.assertEqual(report["parts"][0]["size"], [0.2, 1.0, 0.4])
        credit = report["sources"][0]
        self.assertEqual((credit["used"], credit["license"], credit["author"]), ("part post", "CC0-1.0", "Ann, Bo"))
        code = (
            "import bpy;o=bpy.data.objects['post'];m=o.parent.matrix_world.translation;u=%r;"
            "s=[(o.matrix_world@v.co-m)/u for v in o.data.vertices];"
            "print('AT',*(round(f(p[i] for p in s),3) for i in (1,2) for f in (min,max)))" % made["headHeight"]
        )
        args = [BIN, "-b", "--factory-startup", made["file"], "--python-exit-code", "7", "--python-expr", code]
        seen = subprocess.run(args, check=True, capture_output=True, text=True, timeout=60).stdout
        spots = [float(v) for v in seen.split("AT ")[1].splitlines()[0].split()]
        for a, b in zip(spots, (-1, 0, 0.3, 0.7)):
            self.assertAlmostEqual(a, b, places=2)

    def test_texture_and_light_can_be_appended_with_their_license(self):
        for name, kind in (("planks", "materials"), ("sky", "worlds")):
            made = online.load(name, binary=BIN)
            code = (
                "import bpy;w=bpy.data.libraries.load(%r);f,t=w.__enter__();t.%s=f.%s;w.__exit__(None,None,None);"
                "d=next(x for x in bpy.data.%s if x.asset_data);a=d.asset_data;"
                "n=[i for i in d.node_tree.nodes if i.type.startswith('TEX')];"
                "print('SEEN',d.name,a.author,a.license,all(i.image.packed_file and i.image.size[0] for i in n),len(n))"
                % (made["blend"], kind, kind, kind)
            )
            args = [BIN, "-b", "--factory-startup", "--python-exit-code", "7", "--python-expr", code]
            seen = subprocess.run(args, check=True, capture_output=True, text=True, timeout=60).stdout
            with self.subTest(name):
                self.assertIn(f"SEEN {name.title()} Ann, Bo CC0-1.0 True 1", seen)


if __name__ == "__main__":
    unittest.main()
