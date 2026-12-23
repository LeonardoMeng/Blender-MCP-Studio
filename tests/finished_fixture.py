"""D.9 opt-in Blender worker. Run only via test_finished with reviewed inputs."""

import json
from pathlib import Path
import runpy
import sys

import bpy
from mathutils import Vector

source, work, collector = map(Path, sys.argv[-3:])
active = runpy.run_path(str(collector))["active"]


def load(name, exclude=None):
    bpy.ops.import_scene.gltf(filepath=str(source / (name + ".glb")))
    return next(
        o for o in bpy.context.scene.objects if o.type == "ARMATURE" and o != exclude
    )


def observe(label):
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(work / (label + ".blend")))

    def state():
        return (
            scene.frame_current,
            bpy.context.mode,
            bpy.context.object,
            tuple(bpy.context.selected_objects),
            bpy.data.is_dirty,
        )

    before = state()
    result = json.loads(active(label))
    assert before == state()
    (work / (label + ".json")).write_text(json.dumps(result))
    print("CASE", label, scene.frame_current, len(scene.objects), flush=True)


def points(o):
    evaluated = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]


def preview(label):
    cam = bpy.data.objects.new("ReviewCamera", bpy.data.cameras.new("Review"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type = "ORTHO"
    vs = [
        v
        for o in scene.objects
        if o.type == "MESH" and not o.hide_render and o.name != "Icosphere"
        for v in points(o)
    ]
    lo, hi = [Vector(fn(x) for x in zip(*vs)) for fn in (min, max)]
    size = max(hi - lo) * 1.25
    cam.data.ortho_scale = size
    offset = Vector((0.32, -2, 0.24)) * size
    cam.location = (lo + hi) / 2 + offset
    cam.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
    scene.world = bpy.data.worlds.new("Review")
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (1, 1, 1, 1)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 300
    scene.render.resolution_percentage = 100
    scene.render.filepath = str(work / (label + ".png"))
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)


for name, action in [
    ("Worker", None),
    ("Medieval", "Walk"),
    ("Suit", "Walk"),
    ("Knight", "1H_Melee_Attack_Chop"),
    ("Fox", "Survey"),
]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    objects = bpy.data.objects
    arm = load(name)
    scene = bpy.context.scene
    if action and name != "Medieval":
        arm.animation_data.action = bpy.data.actions[action]
    scene.frame_set(0)
    if name == "Knight":
        for o in list(scene.objects):
            if o.parent_bone.startswith("handslot") and o.name != "1H_Sword":
                bpy.data.objects.remove(o, do_unlink=True)
        sword = objects["1H_Sword"]
        assert (
            sword.parent_bone == "handslot.r"
            and objects["Knight_Helmet"].parent_bone == "head"
        )

        def grip():
            return (
                arm.matrix_world @ arm.pose.bones[sword.parent_bone].matrix
            ).inverted() @ sword.matrix_world

        initial = grip()
        start = sword.matrix_world.copy()
    if name == "Fox":
        tail = [b for b in arm.pose.bones if "Tail" in b.name]
        mesh = objects["fox"]
        assert (
            len(tail) == 3 and tail[1].parent == tail[0] and tail[2].parent == tail[1]
        )
        assert tail[0].parent.name == "b_Hip_01" and not tail[-1].children
        assert mesh.modifiers[0].object == arm
        for bone in tail:
            idx = mesh.vertex_groups[bone.name].index
            ids = [
                v.index
                for v in mesh.data.vertices
                if any(g.group == idx and g.weight > 0 for g in v.groups)
            ]
            assert ids
            print("CASE", bone.name, bone.parent.name, len(ids))
        first = points(mesh)
        tips = [b.tail.copy() for b in tail]
    if name in ("Worker", "Medieval"):
        slots = (4, 2, 5, 2) if name == "Worker" else (6, 2, 5, 1)
        for part, count in zip(("Body", "Feet", "Head", "Legs"), slots):
            piece = objects[name + "_" + part]
            assert len(piece.material_slots) == count
            assert all(slot.material for slot in piece.material_slots)
            assert piece.modifiers[0].object == arm
        assert not bpy.data.libraries
        assert not any(
            i.source == "FILE" and not i.packed_file for i in bpy.data.images
        )
    observe(name)
    if name != "Fox":
        preview(name)
    if not action:
        continue
    if name == "Medieval":
        arm.animation_data.action = bpy.data.actions[action]
    scene.frame_set(12)
    if name == "Suit":
        observe("SuitWalk")
        preview("SuitWalk")
        old = objects["Suit_Head"]
        original_body = points(objects["Suit_Body"])
        keep = set(scene.objects) - {old}
        other = load("Adventurer", arm)
        head = objects["Adventurer_Head"]
        assert head.matrix_world == old.matrix_world
        for g in head.vertex_groups:
            if g.name in other.data.bones:
                assert (
                    other.data.bones[g.name].matrix_local
                    == arm.data.bones[g.name].matrix_local
                )
        head.parent = arm
        head.modifiers[0].object = arm
        for o in list(scene.objects):
            if o not in keep and o != head:
                bpy.data.objects.remove(o, do_unlink=True)
        assert head.modifiers[0].object == arm and "Suit_Head" not in scene.objects
        bpy.context.view_layer.update()
        assert len(head.material_slots) > 0
        assert points(objects["Suit_Body"]) == original_body
    if name == "Knight":
        error = max(abs(x) for row in grip() - initial for x in row)
        print("CASE grip", error, list(initial.translation))
        assert error < 1e-4 and start != sword.matrix_world
    if name == "Fox":
        delta = [(b.tail - t).length for b, t in zip(tail, tips)]
        last = points(mesh)
        change = max((last[i] - first[i]).length for i in ids)
        print("CASE motion", delta, change)
        assert min(delta) > 1e-5 and change > 1e-5
    observe(name + "12")
    preview(name + "12")
    if name == "Knight":
        bpy.data.objects.remove(sword, do_unlink=True)
        observe("Unarmed")
        preview("Unarmed")
