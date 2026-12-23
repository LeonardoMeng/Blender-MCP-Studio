# SPDX-License-Identifier: MIT
"""Fixed worker: install a character plugin, or read which ones a character has.

A manifest only names plugins. The code that runs is the one registered here.
"""

import json
from pathlib import Path
import sys

import bpy

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_face  # noqa: E402
import _blender_outfit  # noqa: E402
import _blender_sway  # noqa: E402
from _blender_body import character  # noqa: E402

# Each module has install(rig, body, data, options), works(names) and measure(rig, body, names).
CODE = {"expression": _blender_face, "outfit": _blender_outfit, "sway": _blender_sway}


def labels(body):
    return json.loads(body.get("studio_plugins", "{}"))


def kind(body):
    """male, female or chibi, from the standard the body was made with."""
    standard = body["studio_standard"]
    return "chibi" if standard.startswith("studio-chibi") else standard.split("/")[-1].split("@")[0]


def state(body, names):
    """Plugins that work, and plugins that were installed but are damaged or removed since."""
    out = dict(body=kind(body), installed={}, broken=[])
    for uid, version in labels(body).items():
        if uid in CODE and CODE[uid].works(names.get(uid, [])):
            out["installed"][uid] = version
        else:
            out["broken"].append(uid)
    return out


def measure(rig, body, names):
    """Facts for each installed plugin. Expects the rest pose without an action."""
    return {
        uid: CODE[uid].measure(rig, body, names.get(uid, [])) if uid in CODE else None
        for uid in labels(body)
    }


def install(request, target):
    rig, body = character()
    now = state(body, request["names"])
    if now["body"] not in request["bodies"]:
        return dict(missing=dict(body=now["body"]))
    scene, frame = bpy.context.scene, bpy.context.scene.frame_current
    data = rig.animation_data
    action = data.action if data else None
    slot = data.action_slot if action else None
    pose = {b.name: b.matrix_basis.copy() for b in rig.pose.bones}
    # Installed on the rest pose, whatever motion is active.
    if action:
        data.action = None
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    bpy.context.view_layer.update()
    added = []
    for row in request["plugins"]:
        uid = row["id"]
        if uid in now["installed"] and not row["asked"]:
            continue  # A dependency that is already there stays as it is
        try:
            CODE[uid].install(rig, body, row["data"], row["options"])
        except _blender_sway.Problem as error:
            return dict(problem=str(error))
        body["studio_plugins"] = json.dumps(labels(body) | {uid: row["version"]})
        added.append(uid)
    if "sway" not in added:
        _blender_sway.renew(rig, body)  # New clothes may have a skirt, or none any more
    bpy.context.view_layer.update()
    checks = measure(rig, body, request["names"])
    for bone in rig.pose.bones:
        if bone.name in pose:
            bone.matrix_basis = pose[bone.name]
    if action:
        data.action, data.action_slot = action, slot
    scene.frame_set(frame)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    near = [o["studio_part"] for o in scene.objects
            if o.get("studio_role") == "part" and o.get("studio_mount") == "face"]  # fmt: skip
    return state(body, request["names"]) | dict(
        added=added, replaced=[u for u in added if u in now["installed"]], checks=checks,
        faceParts=sorted(set(near)), sway=_blender_sway.report(body),
    )  # fmt: skip


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    if mode == "install":
        result = install(request, target)
    else:
        result = state(character()[1], request["names"])
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
