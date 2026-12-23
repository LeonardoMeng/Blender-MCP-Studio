import sys
import subprocess
from pathlib import Path
from mcp.server.fastmcp import FastMCP

server = FastMCP("structure-test", log_level="ERROR")
proc = subprocess.Popen(
    [
        sys.argv[1],
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--offline-mode",
        "--python-exit-code",
        "7",
        "--python",
        str(
            Path(__file__).with_name(
                {
                    "_blender_modifiers.py": "modifier_fixture.py",
                    "_blender_materials.py": "material_fixture.py",
                    "_blender_animation.py": "animation_fixture.py",
                    "_blender_rig.py": "rig_fixture.py",
                    "_blender_geometry.py": "mesh_fixture.py",
                }.get(Path(sys.argv[2]).name, "structure_fixture.py")
            )
        ),
        "--",
        sys.argv[2],
        "",
    ],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
targets = iter(sys.argv[3:])


@server.tool()
def get_scene_structure() -> str:
    proc.stdin.write(next(targets) + "\n")
    proc.stdin.flush()
    for line in proc.stdout:
        if line.startswith("DATA="):
            return line[5:]
    raise RuntimeError("Worker disconnected")


@server.tool()
def get_scene_geometry(object_name: str) -> str:
    proc.stdin.write(object_name + "\n")
    proc.stdin.flush()
    for line in proc.stdout:
        if line.startswith("DATA="):
            return line[5:]
    raise RuntimeError("Worker disconnected")


@server.tool()
def get_scene_rig() -> str:
    return get_scene_geometry("")


@server.tool()
def get_scene_modifiers() -> str:
    return get_scene_geometry("")


@server.tool()
def get_scene_materials() -> str:
    return get_scene_geometry("")


@server.tool()
def get_scene_animation() -> str:
    return get_scene_geometry("")


try:
    server.run()
finally:
    proc.stdin.close()
    proc.wait(timeout=4)
