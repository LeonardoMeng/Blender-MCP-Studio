# SPDX-License-Identifier: MIT
"""Fixed worker executed only by Blender with --python."""

import json
import os
import runpy
import sys

import bpy

expected, level, target, options = sys.argv[sys.argv.index("--") + 1 :]
if not bpy.app.background or os.path.realpath(bpy.data.filepath) != expected:
    raise RuntimeError("Background input mismatch")
scene = bpy.context.scene
options = json.loads(options)
if (
    level in ("structure", "geometry", "rig", "modifiers", "materials", "animation")
    and target
):
    matches = [s for s in bpy.data.scenes if s.name == target]
    if len(matches) != 1:
        raise ValueError("Expected one scene")
    scene = matches[0]
if level == "geometry":
    window = bpy.context.window
    window.scene = scene
    if options["viewLayer"] is not None:
        window.view_layer = scene.view_layers[options["viewLayer"]]
    if options["frame"] is not None:
        scene.frame_set(options["frame"], subframe=0.0)
    if bpy.context.scene != scene:
        raise ValueError("Wrong evaluation scene")
data = dict(
    version=bpy.app.version_string,
    fps=scene.render.fps / scene.render.fps_base,
    unitScale=scene.unit_settings.scale_length,
    background=True,
    scene=scene.name,
    viewLayer=(
        bpy.context.view_layer.name
        if scene == bpy.context.scene
        else scene.view_layers[0].name
    ),
    frame=scene.frame_current,
    subframe=scene.frame_subframe,
    objectCount=len(scene.objects),
)
if level in ("structure", "geometry", "rig", "modifiers", "materials", "animation"):
    worker = os.path.join(os.path.dirname(__file__), "_blender_structure.py")
    data["graph"] = runpy.run_path(worker)["collect"](scene)
if level == "geometry":
    worker = os.path.join(os.path.dirname(__file__), "_blender_geometry.py")
    data["geometry"] = runpy.run_path(worker)["collect"](
        options["objectName"], data["graph"]
    )
if level == "rig":
    worker = os.path.join(os.path.dirname(__file__), "_blender_rig.py")
    data["rig"] = runpy.run_path(worker)["collect"](scene)
if level == "modifiers":
    worker = os.path.join(os.path.dirname(__file__), "_blender_modifiers.py")
    data["modifiers"] = runpy.run_path(worker)["collect"](scene)
if level == "materials":
    worker = os.path.join(os.path.dirname(__file__), "_blender_materials.py")
    data["materials"] = runpy.run_path(worker)["collect"](scene)
if level == "animation":
    worker = os.path.join(os.path.dirname(__file__), "_blender_animation.py")
    data["animation"] = runpy.run_path(worker)["collect"](scene)
if options.get("inventory") and level != "materials":
    worker = os.path.join(os.path.dirname(__file__), "_blender_materials.py")
    data["inventory"] = list(runpy.run_path(worker)["inventory"]())
print("STUDIO_SUMMARY=" + json.dumps(data, allow_nan=False), flush=True)
