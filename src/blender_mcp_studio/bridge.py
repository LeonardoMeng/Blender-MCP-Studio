"""Optional read-only external MCP adapter."""

import asyncio
import json
import os
import re
import subprocess
import uuid

from .background import selected
from . import core, mesh_capture
from . import rig_capture
from . import modifier_capture
from . import material_capture
from . import animation_capture
from .capture import capabilities, summary
from .structure import validate

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def status():
    program = selected()
    try:
        if not program:
            raise FileNotFoundError("Blender unavailable")
        result = subprocess.run(
            [program, "--version"],
            capture_output=True,
            timeout=7,
            check=True,
        )
        version = (
            result.stdout.partition(b"\n")[0].decode(errors="replace").strip() or None
        )
    except (OSError, subprocess.SubprocessError):
        version = None
    return dict(
        version=version,
        bridgeConfigured=bool(os.getenv("STUDIO_UPSTREAM")),
        readOnly=True,
        library=_library(),
        triangleLimit=core.triangle_limit(),
    )


def _library():
    """Where the assets are, or what is missing."""
    try:
        return dict(folder=str(core.library_root()), ready=True)
    except ValueError as e:
        return dict(folder=None, ready=False, problem=str(e))


LIMIT = 20
TEXT_LIMIT = 16384


async def _read(client):
    result = await asyncio.wait_for(
        client.call_tool("get_scene_info", {"limit": LIMIT}), 6
    )
    text = "\n".join(p.text for p in result.content if p.type == "text")
    if result.isError or not text.strip() or re.match(r"Error\b", text.lstrip(), re.I):
        raise RuntimeError("Invalid upstream summary")
    return text[:TEXT_LIMIT], len(text) > TEXT_LIMIT


def _metadata(text):
    # Known upstream formats only. Never infer identity from object names.
    match = re.match(r"Scene '([^'\r\n]+)' \| ", text) or re.match(
        r"Scene: ([^\r\n]+)", text
    )
    if match:
        return {"scene": match[1]}
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    if data.get("error"):
        raise RuntimeError("Upstream unavailable")
    result = {}
    for key in ("scene", "name", "sessionId", "viewLayer"):
        if isinstance(data.get(key), str) and data[key]:
            result.setdefault("scene" if key == "name" else key, data[key])
    for key in ("frame", "object_count"):
        if type(data.get(key)) is int:
            result[key] = data[key]
    return result


async def scene(target=None, *, level="summary", object_name=None):
    if level not in (
        "summary",
        "structure",
        "geometry",
        "rig",
        "modifiers",
        "materials",
        "animation",
    ):
        raise ValueError("Unsupported level")
    mesh_capture.request(level, object_name)
    command = os.getenv("STUDIO_UPSTREAM")
    if not command:
        raise ValueError(
            "Live bridge disabled. Configure STUDIO_UPSTREAM or use inspect_glb."
        )
    args = json.loads(os.getenv("STUDIO_UPSTREAM_ARGS") or "[]")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ValueError("Invalid STUDIO_UPSTREAM_ARGS")
    params = StdioServerParameters(command=command, args=args)
    connection = uuid.uuid4().hex
    try:
        async with (
            asyncio.timeout(23),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await asyncio.wait_for(client.initialize(), 5)
            tools = await asyncio.wait_for(client.list_tools(), 3)
            supports = any(t.name == "get_scene_structure" for t in tools.tools)
            geometry = any(t.name == "get_scene_geometry" for t in tools.tools)
            rig = any(t.name == "get_scene_rig" for t in tools.tools)
            modifiers = any(t.name == "get_scene_modifiers" for t in tools.tools)
            animation = any(t.name == "get_scene_animation" for t in tools.tools)
            materials = any(t.name == "get_scene_materials" for t in tools.tools)
            if level != "summary":
                if not {
                    "rig": rig,
                    "geometry": geometry,
                    "structure": supports,
                    "modifiers": modifiers,
                    "materials": materials,
                    "animation": animation,
                }[level]:
                    raise RuntimeError("Capture level unavailable")
                return await _structure(client, target, connection, level, object_name)
            if not any(t.name == "get_scene_info" for t in tools.tools):
                raise ValueError("Missing scene tool")
            first, clipped = await _read(client)
            text, truncated = await _read(client)
            before, after = _metadata(first), _metadata(text)
    except Exception:
        raise RuntimeError(
            "Scene unavailable. Check Blender and its existing MCP connection."
        ) from None
    if target is not None and before.get("scene") != target:
        raise ValueError("Requested scene unavailable or unverifiable")
    count = after.get("object_count")
    return summary(
        "active",
        target,
        after.get("scene"),
        source="get_scene_info",
        connectionId=connection,
        connected=True,
        capabilities=capabilities(
            True,
            structure=supports,
            geometry=geometry,
            rig=rig,
            modifiers=modifiers,
            materials=materials,
            animation=animation,
        ),
        untrustedText=text,
        truncated=truncated,
        upstreamLimit=LIMIT,
        enumeration="limited" if count is not None and count > LIMIT else "unknown",
        observationsDiffer=first != text or clipped != truncated,
        stateVerified=first == text
        and before == after
        and not (clipped or truncated)
        and {"scene", "sessionId", "viewLayer", "frame"} <= after.keys(),
        sessionId=after.get("sessionId"),
        viewLayer=after.get("viewLayer"),
        frame=after.get("frame"),
    )


async def _structure(client, target, connection, level, object_name):
    tool = "get_scene_" + level
    args = {"object_name": object_name} if object_name else {}

    async def read():
        response = await asyncio.wait_for(client.call_tool(tool, args), 8)
        if response.isError or len(response.content) != 1:
            raise ValueError("Incomplete capture")
        text = response.content[0].text
        if len(text.encode()) > 1 << 20:
            raise ValueError("Structure limit exceeded")
        data = json.loads(text)
        if (
            not all(
                isinstance(data[k], str) and data[k]
                for k in ("sessionId", "scene", "viewLayer", "version")
            )
            or type(data["frame"]) is not int
            or type(data["objectCount"]) is not int
        ):
            raise ValueError("Missing observation context")
        validate(data["graph"], data["scene"], data["objectCount"])
        return data

    data = await read()
    if data != await read():
        raise ValueError("Scene changed during capture")
    result = summary(
        "active",
        target,
        data["scene"],
        connectionId=connection,
        source=tool,
        stateVerified=True,
        connected=True,
        **{
            k: data[k]
            for k in (
                "version",
                "sessionId",
                "frame",
                "subframe",
                "viewLayer",
                "objectCount",
                "graph",
            )
        },
    )
    result["level"] = level
    for key in ("saveState", "projectPath", "fps", "unitScale"):
        if key in data:
            result[key] = data[key]
    if level == "animation":
        result[level] = data[level]
        animation_capture.validate(result)
    if level == "materials":
        result[level] = data[level]
        material_capture.validate(result)
    if level in ("rig", "modifiers"):
        result[level] = data[level]
        (rig_capture if level == "rig" else modifier_capture).validate(result)
    if object_name:
        result["level"] = "geometry"
        result["geometry"] = data["geometry"]
        mesh_capture.validate(result, object_name)
    return result
