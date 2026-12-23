"""Capture live state, then a disk baseline and a later in-memory edit."""

import bpy
import runpy
import sys
from pathlib import Path

worker, output = sys.argv[-2:]
active = runpy.run_path(worker)["active"]
base = Path(output).parent
scene = bpy.context.scene
scene.name = "观察"


def observe(name):
    (base / name).write_text(active("same-session"), encoding="utf-8")


observe("new.json")
bpy.ops.wm.save_as_mainfile(filepath=output)
bpy.ops.mesh.primitive_cube_add()
# Background scripts do not automatically create the editor undo boundary.
bpy.ops.ed.undo_push(message="Add second cube")
observe("dirty.json")
