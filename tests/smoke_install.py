"""Run with the installed wheel's interpreter, outside the source tree."""

import asyncio
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from blender_mcp_studio.core import inspect


async def smoke(root):
    suffix = ".exe" if os.name == "nt" else ""
    scripts = Path(sys.executable).parent
    file = "手.glb"
    data = b'{"asset":{"version":"2.0"}} '
    (root / file).write_bytes(
        struct.pack("<4sIII4s", b"glTF", 2, 20 + len(data), len(data), b"JSON") + data
    )
    os.environ.update(
        STUDIO_ASSETS=str(root),
        STUDIO_REVIEWS=str(root / "history"),
        STUDIO_UPSTREAM="",
        STUDIO_DB=str(root / "missing.db"),
    )
    with tempfile.TemporaryDirectory() as area:

        def scan(*args):
            return json.loads(
                subprocess.check_output(
                    [
                        scripts / ("studio-scan" + suffix),
                        "--db",
                        Path(area) / "library.db",
                        *args,
                    ]
                )
            )

        other = Path(area) / "second"
        other.mkdir()
        (other / "copy.glb").write_bytes((root / file).read_bytes())
        first = scan("add", root)["root"]
        second = scan("add", other, "--flat")["root"]
        assert len(scan("roots")) == 2
        assert scan("validate", first, file)["status"] == "valid"
        graph = scan("validate", first, file, "--structure")["facts"]["graph"]
        assert graph["sha256"] == inspect(file)["sha256"]
        geometry = scan("validate", first, file, "--geometry")["facts"]["geometry"]
        assert geometry["resources"]["meshes"] == 0
        assert scan("validate", first, file, "--rig")["facts"]["rig"]["skins"] == []
        assert (
            scan("validate", first, file, "--materials")["facts"]["materials"][
                "contents"
            ]
            == {}
        )
        assert (
            scan("validate", first, file, "--animations")["facts"]["animations"][
                "clips"
            ]
            == []
        )
        results = scan("scan", first, second)
        assert [r["parsed"] for r in results] == [1, 0]
        assert scan("status", results[0]["run"])["coverage_complete"] == 1
        saved = scan("analyze", first, file)
        assert saved["status"] == "completed"
        reused = scan("analyze", second, "copy.glb")
        assert reused["reused"] and reused["result_id"] == saved["result_id"]
        assert scan("report", saved["id"])["report"]["facts"]["graph"] == graph
        assert len(scan("history")) == 2
        scan("revoke", first)
        scan("authorize", first, "--exclude", file)
        assert scan("scan", first)[0]["hashed"] == 0
        scan("archive", second)
    initial = inspect(file)
    cli = scripts / ("studio-review" + suffix)
    subprocess.run(
        [cli, file, initial["sha256"], "revise", "Fixture", "Test"],
        check=True,
        stdout=subprocess.PIPE,
    )
    expected = json.loads(subprocess.check_output([cli, file]))
    assert expected == inspect(file) and expected["reviewCount"] == 1
    params = StdioServerParameters(
        command=str(scripts / ("blender-mcp-studio" + suffix)),
        env={k: v for k, v in os.environ.items() if k.startswith("STUDIO_")},
    )
    for _ in range(2):
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == {
                "scene_summary",
                "studio_status",
                "inspect_glb",
                "search_assets",
                "view_component",
                "plan_character",
                "confirm_plan",
                "choose_body",
                "shaping_guide",
                "shape_character",
                "compare_character",
                "list_motions",
                "apply_motion",
                "attach_parts",
                "check_character",
                "preview_motion",
                "make_hair",
                "compare_hair",
                "list_character_plugins",
                "install_character_plugin",
                "request_save",
                "export_character",
                "search_online_assets",
                "import_online_asset",
            }
            added = {t.name for t in tools if not t.annotations.readOnlyHint}
            assert added == {t.name for t in tools} - {
                "scene_summary", "studio_status", "inspect_glb", "search_assets", "view_component",
                "list_character_plugins", "list_motions", "search_online_assets", "shaping_guide",
            }  # fmt: skip
            assert not any(t.annotations.destructiveHint for t in tools)
            assert (await client.call_tool("scene_summary", {})).isError
            assert (await client.call_tool("inspect_glb", {"file": "../x.glb"})).isError
            guide = await client.call_tool("shaping_guide", {})
            assert "studio.part" in guide.content[0].text
            empty = await client.call_tool("search_assets", {"query": "剑"})
            assert not empty.isError and empty.structuredContent["total"] == 0, empty
            assert not (root / "missing.db").exists()
            result = await client.call_tool("inspect_glb", {"file": file})
            assert result.structuredContent == expected, result
    print(sys.platform, sys.version.split()[0], "installed CLI and stdio restart OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(smoke(Path(folder)))
