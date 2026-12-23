"""Isolated stdio fixture. Optional real Blender stays live across both reads."""

import json
import os
import subprocess
import sys

from mcp.server.fastmcp import FastMCP

server = FastMCP("summary-fixture", log_level="ERROR")
mode = sys.argv[1]
reads = 0
worker = None
if mode == "real":
    script = """
import bpy, json, sys
scene = bpy.context.scene
scene.name = '测试'
for i in range(21):
    scene.collection.objects.link(bpy.data.objects.new(str(i), None))
for line in sys.stdin:
    print('DATA=' + json.dumps(dict(scene=scene.name, frame=scene.frame_current,
        viewLayer=bpy.context.view_layer.name, sessionId=str(scene.session_uid),
        object_count=len(scene.objects))), flush=True)
"""
    worker = subprocess.Popen(
        [
            sys.argv[2],
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--offline-mode",
            "--python-expr",
            script,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )


@server.tool()
def get_scene_info(limit: int) -> str:
    global reads
    assert limit == 20
    reads += 1
    if worker:
        worker.stdin.write("summary\n")
        worker.stdin.flush()
        for line in worker.stdout:
            if line.startswith("DATA="):
                return line[5:]
        os._exit(1)
    if mode == "drop" and reads == 2:
        os._exit(1)
    if mode == "long":
        return "Scene '测试' | " + "x" * 20000
    if mode == "switch" and reads == 2:
        return "Scene: Other"
    return json.dumps(dict(scene="测试", object_count=21))


if __name__ == "__main__":
    try:
        server.run()
    finally:
        if worker:
            worker.stdin.close()
            worker.wait(timeout=3)
