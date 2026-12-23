# SPDX-License-Identifier: MIT
"""Fixed worker: attach outer parts to the mounts of a character, or measure and draw one."""

from contextlib import contextmanager
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
import numpy

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_face  # noqa: E402
import _blender_plugins  # noqa: E402
import _blender_sway  # noqa: E402
import measures  # noqa: E402
from _blender_body import assign, character, crown, curves, head_size, is_animal, linear, measure, shape, turned  # noqa: E402
from _blender_motion import Contacts, load, region  # noqa: E402

VIEWS = (0, 40, 90, 180)  # Degrees around the character: front, front left, left, back
VIEW_SIZE = (420, 560)
WIDE_SIZE = (560, 460)  # For animals, which are longer than tall
EXPOSURE = 0.75
OUTLINE = "Studio outline"  # Modifier of the dark shell around free shapes
UPRIGHT = Matrix.Rotation(math.radians(90), 4, "X")
FACES = (None, "blink", "happy", "angry", "sad", "surprised")  # Close-ups below the four views


def mounts(rig):
    return {
        o["studio_mount"]: o
        for o in bpy.context.scene.objects
        if o.type == "EMPTY" and o.get("studio_mount") and o.parent == rig and o.parent_type == "BONE"
    }


def carrier(obj):
    """Bone of the mount that a part belongs to. Parts that sway are bound to the rig instead."""
    if obj.get("studio_sway"):
        rig = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)
        spot = mounts(rig).get(obj["studio_mount"]) if rig else None
        return spot and spot.parent_bone
    parent = obj.parent
    held = parent and parent.get("studio_mount") == obj["studio_mount"] and parent.parent_type == "BONE"
    return parent.parent_bone if held else None


@contextmanager
def without_lines():
    """Outlines double every mesh, which only costs time while something is measured."""
    shells = [m for o in bpy.context.scene.objects for m in o.modifiers if m.name == OUTLINE and m.show_viewport]
    for shell in shells:
        shell.show_viewport = False
    try:
        yield
    finally:
        for shell in shells:
            shell.show_viewport = True


def outer():
    return [o for o in bpy.context.scene.objects if o.get("studio_role") == "part"]


def shaped():
    """Free shapes that bend with the skeleton."""
    return [o for o in bpy.context.scene.objects if o.get("studio_role") == "made"]


# Attaching


def material(name, color, made):
    if color not in made:
        item = made[color] = bpy.data.materials.new(name)
        item.use_nodes = True
        item.diffuse_color = linear(color)
        shader = next(n for n in item.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = linear(color)
        shader.inputs["Roughness"].default_value = 0.7
    return made[color]


def imported(shape):
    """All meshes of a GLB as they look, without their rigs or animation."""
    added = load(shape["file"])
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    meshes = []
    for obj in added:
        if obj.type == "MESH" and obj.data.polygons:
            mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(graph), depsgraph=graph)
            mesh.transform(obj.matrix_world)
            if obj.matrix_world.determinant() < 0:
                mesh.flip_normals()
            meshes.append(mesh)
    for obj in added:
        bpy.data.objects.remove(obj)
    if not meshes:
        raise RuntimeError("The file has no mesh")
    spots = [v.co for m in meshes for v in m.vertices]
    longest = max(max(p[i] for p in spots) - min(p[i] for p in spots) for i in range(3))
    for mesh in meshes:
        turn = Euler([math.radians(v) for v in shape["turn"]]).to_matrix().to_4x4()
        mesh.transform(Matrix.Translation(shape["move"]) @ turn @ Matrix.Scale(shape["size"] / longest, 4))
    return meshes


def model(part, collection):
    """One mesh in part coordinates, from all shapes."""
    objects, made = [], {}
    for shape in part["shapes"]:
        if "file" in shape:
            meshes = imported(shape)
        else:
            mesh = bpy.data.meshes.new(part["name"])
            mesh.from_pydata(shape["points"], [], shape["faces"])
            mesh.validate(verbose=False)
            mesh.materials.append(material(part["name"], shape["color"], made))
            mesh.shade_smooth()
            mesh.set_sharp_from_angle(angle=math.radians(50))
            meshes = [mesh]
        for mesh in meshes:
            obj = bpy.data.objects.new(part["name"], mesh)
            collection.objects.link(obj)
            objects.append(obj)
    if len(objects) > 1:
        with bpy.context.temp_override(
            active_object=objects[0], object=objects[0],
            selected_objects=objects, selected_editable_objects=objects,
        ):  # fmt: skip
            bpy.ops.object.join()
    mesh = objects[0].data
    bpy.data.objects.remove(objects[0])
    return mesh


def attach(request, target):
    rig, body = character()
    places = mounts(rig)
    if wrong := {m for p in request["parts"] for m in p["mounts"]} - places.keys():
        return dict(missing=sorted(wrong), mounts=sorted(places))
    actions = set(bpy.data.actions)
    scene, frame = bpy.context.scene, bpy.context.scene.frame_current
    # Parts are placed on the rest pose, whatever motion is active.
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    contacts = Contacts(rig, body)
    rig.data.pose_position = "REST"
    bpy.context.view_layer.update()
    unit = head_size(rig, contacts.rest)
    collection, replaced = body.users_collection[0], []
    for part in request["parts"]:
        for obj in outer():
            if obj["studio_part"].lower() == part["name"].lower():
                old = obj.data
                bpy.data.objects.remove(obj)
                if not old.users:
                    bpy.data.meshes.remove(old)
                replaced.append(part["name"])
        shaped = model(part, collection)
        for index, name in enumerate(part["mounts"]):
            mesh = shaped if not index else shaped.copy()
            if index:
                mesh.transform(Matrix.Diagonal((-1, 1, 1, 1)))
                mesh.flip_normals()
            label = part["name"]
            if len(part["mounts"]) > 1:
                label += "_L" if name.startswith("left") else "_R"
            obj = bpy.data.objects.new(label, mesh)
            mesh.name = label
            collection.objects.link(obj)
            obj.parent = places[name]
            obj.matrix_world = Matrix.Translation(places[name].matrix_world.translation)
            obj["studio_role"], obj["studio_part"] = "part", part["name"]
            obj["studio_mount"], obj["studio_mirrored"] = name, bool(index)
            sources = [s["source"] for s in part["shapes"] if "source" in s]
            obj["studio_source"] = json.dumps(sources, ensure_ascii=False)
        # The second mesh is copied from the first one in head heights, so scale at the end.
        for obj in outer():
            if obj["studio_part"] == part["name"]:
                obj.data.transform(Matrix.Scale(unit, 4))
    for item in set(bpy.data.actions) - actions:
        bpy.data.actions.remove(item)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
    rig.data.pose_position = "POSE"
    _blender_sway.renew(rig, body)
    scene.frame_set(frame)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    return dict(
        headHeight=unit,
        replaced=sorted(set(replaced)),
        sway=_blender_sway.report(body),
        parts=[dict(name=o["studio_part"], object=o.name, mount=o["studio_mount"]) for o in outer()],
    )


# Checking


def islands(obj):
    """Vertex groups that hang together. Very scattered meshes count as one."""
    mesh = obj.data
    owner = list(range(len(mesh.vertices)))

    def root(i):
        while owner[i] != i:
            owner[i] = i = owner[owner[i]]
        return i

    for edge in mesh.edges:
        a, b = (root(i) for i in edge.vertices)
        owner[a] = b
    groups = {}
    for face in mesh.polygons:
        groups.setdefault(root(face.vertices[0]), []).append(tuple(face.vertices))
    return list(groups.values()) if len(groups) <= 64 else [sum(groups.values(), [])]


def inside(tree, point):
    spot, normal, _, _ = tree.find_nearest(point)
    return (point - spot).dot(normal) < 0


class Piece:
    def __init__(self, obj, points, faces):
        used = {v: i for i, v in enumerate(sorted({v for f in faces for v in f}))}
        self.object, self.points = obj, [points[v] for v in used]
        self.tree = BVHTree.FromPolygons(self.points, [[used[v] for v in f] for f in faces])

    def gap(self, tree):
        """Shortest way to another surface, or None when they already meet."""
        if self.tree.overlap(tree):
            return None
        best = None
        for point in self.points:
            spot = tree.find_nearest(point)[0]
            if best is None or (spot - point).length < best.length:
                best = spot - point
        return None if inside(tree, self.points[0]) else best


def floating(pieces, trees, limit):
    """Pieces that touch neither the body nor another piece that does, with the way to the nearest."""
    loose, ways, found = list(pieces), {}, True
    while loose and found:
        found = []
        for piece in loose:
            for other in trees:
                way = piece.gap(other)
                if way is None or way.length <= limit:
                    found.append(piece)
                    break
                if piece not in ways or way.length < ways[piece].length:
                    ways[piece] = way
        loose = [p for p in loose if p not in found]
        trees = [p.tree for p in found]
    return [(p, ways[p]) for p in loose]


def crossing(obj, points, faces, bodies, contacts):
    """Pairs of part faces and faces of other body regions. Sitting on its own region is normal."""
    own, out = region(bone)[0] if (bone := carrier(obj)) else None, {}
    for a, b in BVHTree.FromPolygons(points, faces).overlap(bodies):
        bone = contacts.owner[contacts.faces[b][0]]
        if region(bone)[0] != own:
            out[a, b] = bone
    return out


def world(obj):
    """Where the vertices are now, also when the part sways."""
    if obj.get("studio_sway"):
        return shape(obj, bpy.context.evaluated_depsgraph_get())[0]
    return [obj.matrix_world @ v.co for v in obj.data.vertices]


def weight(rig):
    """Triangles of everything that is seen, counted like the export does: an outline is a second skin."""
    total = 0
    for obj in rig.children_recursive:
        if obj.type == "MESH" and not obj.hide_render:
            faces = sum(len(f.vertices) - 2 for f in obj.data.polygons)
            total += faces * (2 if OUTLINE in obj.modifiers else 1)
    return total


def inspect(request, target):
    scene = bpy.context.scene
    rig, body = character()
    animal = is_animal(body)
    if animal:
        request |= request["animal"]
    active = rig.animation_data.action if rig.animation_data else None
    facts = measure(request)  # Leaves the rig in its rest pose without an action
    contacts = Contacts(rig, body)
    rest, tree = contacts.rest, BVHTree.FromPolygons(contacts.rest, contacts.faces)
    unit, height = head_size(rig, rest), crown(rig, rest)
    parts = [o for o in outer() if o.data.polygons]
    shapes = {o: [tuple(f.vertices) for f in o.data.polygons] for o in parts}
    placed = {o: world(o) for o in parts}

    def local(obj, vector, origin=None):
        """Back to the coordinates the part was written in."""
        v = (vector - (origin or Vector())) / unit
        v.x *= -1 if obj["studio_mirrored"] else 1
        return [round(x, 3) + 0.0 for x in v]

    def moment(obj, kind, name, frame, known=()):
        points = world(obj)
        now, _ = contacts.shape()
        found = crossing(obj, points, shapes[obj], BVHTree.FromPolygons(now, contacts.faces), contacts)
        found = {k: v for k, v in found.items() if k not in known}
        faces, bones = {a for a, _ in found}, list(found.values())
        at = None
        if faces:
            spots = [placed[obj][v] for f in faces for v in shapes[obj][f]]
            center = sum(spots, Vector()) / len(spots)
            at = local(obj, center, home[obj])
        row = dict(
            kind=kind, name=name, frame=frame, crossing=len(faces) / len(shapes[obj]), at=at,
            bones=sorted(set(bones), key=bones.count, reverse=True)[:3],
            lowest=min(p.z for p in points) / unit,
        )  # fmt: skip
        return row, set(found)

    spots = {n: o.matrix_world.translation.copy() for n, o in mounts(rig).items()}
    layout = measures.layout(rest, contacts.owner, spots, unit)
    plugins = _blender_plugins.measure(rig, body, request["names"])
    home = {o: spots.get(o["studio_mount"], Vector()) for o in parts}
    rows, known = {}, {}
    pieces = [Piece(o, placed[o], faces) for o in parts for faces in islands(o)]
    graph = bpy.context.evaluated_depsgraph_get()
    worn = {o: shape(o, graph) for o in shaped() if o.data.polygons}
    # A part may also sit on a free shape, which can be larger than the base body.
    loose = floating(pieces, [tree, *(BVHTree.FromPolygons(*w) for w in worn.values())], request["gap"] * unit)
    bones = set(rig.data.bones.keys())
    made = [
        dict(
            name=o["studio_part"], object=o.name, faces=len(o.data.polygons), lowest=min(p.z for p in points) / unit,
            unweighted=sum(not any(g.weight > 1e-4 and o.vertex_groups[g.group].name in bones for g in v.groups) for v in o.data.vertices),
        )
        for o, (points, _) in worn.items()
    ]  # fmt: skip
    for obj in parts:
        size = [max(p[i] for p in placed[obj]) - min(p[i] for p in placed[obj]) for i in range(3)]
        first, known[obj] = moment(obj, "rest", "rest", None)
        rows[obj] = dict(
            name=obj["studio_part"],
            object=obj.name,
            mount=obj["studio_mount"],
            bone=carrier(obj),
            expectedBone=request["mounts"].get(obj["studio_mount"]),
            vertices=len(obj.data.vertices),
            faces=len(shapes[obj]),
            sources=json.loads(obj.get("studio_source", "[]")),
            size=[round(v / unit, 3) for v in size],
            buried=sum(inside(tree, p) for p in placed[obj]) / len(placed[obj]),
            floating=[
                dict(
                    gap=way.length / unit,
                    center=local(obj, sum(p.points, Vector()) / len(p.points), home[obj]),
                    move=local(obj, way),
                )
                for p, way in loose
                if p.object == obj
            ],
            moments=[first],
        )
    for name, moves in request["poses"].items():
        turned(rig, moves)
        for obj in parts:
            rows[obj]["moments"].append(moment(obj, "pose", name, None, known[obj])[0])
    turned(rig, [])
    motions = [a for a in bpy.data.actions if any("pose.bones" in c.data_path for c in curves(a))]
    for action in motions if parts else []:
        assign(rig, action)
        start, end = (round(v) for v in action.frame_range)
        seen = {o: [] for o in parts}
        for frame in range(start, end + 1, max(1, (end - start) // 24)):
            scene.frame_set(frame)
            for obj in parts:
                seen[obj].append(moment(obj, "motion", action.name, frame, known[obj])[0])
        for obj, found in seen.items():
            worst, low = max(found, key=lambda m: m["crossing"]), min(found, key=lambda m: m["lowest"])
            rows[obj]["moments"].append(worst)
            if low is not worst:
                rows[obj]["moments"].append(low | dict(crossing=0))
    import _blender_hands  # It imports this module too

    hands, met = None if animal else _blender_hands.Hands(rig, body), []
    for action in motions if hands else ():
        assign(rig, action)
        start, end = (round(v) for v in action.frame_range)
        met += [r | dict(motion=action.name) for r in hands.worst(range(start, end + 1, max(1, (end - start) // 16)))]
    assign(rig, active)
    if active:
        scene.frame_set(scene.frame_start)
    else:
        turned(rig, [])
    bare = None
    if parts:
        import _blender_hair  # It imports this module too

        worn = [o for o in parts if _blender_hair.zone_of(o)]
        if worn and not body.hide_render and not animal:
            rig.data.pose_position = "REST"
            bpy.context.view_layer.update()
            bare = _blender_hair.scalp(_blender_hair.Head(rig, body), worn)
            rig.data.pose_position = "POSE"
            bpy.context.view_layer.update()
    triangles = weight(rig)
    draw(target, height, rig, unit, WIDE_SIZE if animal else VIEW_SIZE)
    state = _blender_plugins.state(body, request["names"])
    return dict(
        body=facts, hidden=bool(body.hide_render), shaped=made, layout=layout, parts=list(rows.values()), motions=[a.name for a in motions],
        motionSources={a.name: json.loads(a["studio_source"]) for a in motions if a.get("studio_source")},
        plugins=plugins, state=state, scalp=bare, faceMotion=_blender_face.playing(), triangles=triangles, hands=met,
    )  # fmt: skip


class Studio:
    """Plain orthographic pictures of the scene as pixel arrays. Rows run upwards."""

    def __init__(self, target, away):
        scene = bpy.context.scene
        self.file, self.away = str(Path(target).with_name("view.png")), away
        self.data = bpy.data.cameras.new("Preview")
        self.camera = bpy.data.objects.new("Preview", self.data)
        scene.collection.objects.link(self.camera)
        scene.camera, self.data.type = self.camera, "ORTHO"
        self.data.clip_end = 10 * away
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.view_settings.view_transform = "Standard"
        # The studio light alone shows every color too dark to compare it with a reference.
        scene.view_settings.exposure = EXPOSURE
        for obj in scene.objects:
            for shell in [m for m in obj.modifiers if m.name == OUTLINE]:
                shell.show_render = False  # These plain pictures do not tell front from back, so it would cover all
        shading = scene.display.shading
        shading.light, shading.color_type = "STUDIO", "TEXTURE"
        shading.show_cavity = True
        shading.background_type, shading.background_color = "VIEWPORT", [0.8 / 2**EXPOSURE] * 3

    def around(self, center, degrees):
        """Camera place that looks at center, turned from the front towards the left side."""
        turn = Matrix.Rotation(math.radians(degrees), 4, "Z")
        return Matrix.Translation(center + turn @ Vector((0, -self.away, 0))) @ turn @ UPRIGHT

    def shoot(self, place, size, scale):
        """The scale covers the longer image side."""
        render = bpy.context.scene.render
        render.resolution_x, render.resolution_y = size
        self.camera.matrix_world, self.data.ortho_scale = place, scale
        render.filepath = self.file
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(self.file)
        pixels = numpy.empty(size[0] * size[1] * 4, dtype=numpy.float32)
        image.pixels.foreach_get(pixels)
        bpy.data.images.remove(image)
        return pixels.reshape(size[1], size[0], 4)


def store(sheet, target):
    tall, width = sheet.shape[:2]
    image = bpy.data.images.new("Sheet", width, tall)
    image.pixels.foreach_set(sheet.ravel())
    image.filepath_raw, image.file_format = str(target), "PNG"
    image.save()


def bounds():
    """Corners of a box around everything that is drawn in the current pose."""
    graph = bpy.context.evaluated_depsgraph_get()
    seen = [o.evaluated_get(graph) for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    spots = [o.matrix_world @ Vector(c) for o in seen for c in o.bound_box]
    return [Vector(f(p[i] for p in spots) for i in range(3)) for f in (min, max)]


def draw(target, height, rig, unit, view=VIEW_SIZE):
    """Front, front left, left and back side by side, in the pose the file opens with.

    With the expression plugin, a second row shows the face with each expression.
    """
    low, high = bounds()
    center, half = (low + high) / 2, (high - low) / 2
    reach = math.hypot(half.x, half.y)
    studio = Studio(target, 10 * (height + reach))
    shoot = studio.shoot

    width, tall = view
    scale = 1.08 * max(high.z - low.z, 2 * reach * tall / width)
    sheet = numpy.concatenate(
        [shoot(studio.around(center, degrees), view, scale) for degrees in VIEWS], axis=1
    )
    face = _blender_face.find()
    if face and _blender_face.works([n for n in FACES if n]):
        size = sheet.shape[1] // len(FACES)
        head = rig.matrix_world @ rig.pose.bones["head"].matrix
        rest = rig.matrix_world @ rig.data.bones["head"].matrix_local
        # In front of the face, however the head is turned in this pose.
        front = studio.around(rest.translation + Vector((0, 0, 0.32 * unit)), 0)
        rows = []
        with _blender_face.Still(face) as show:
            for name in FACES:
                show(name)
                rows.append(shoot(head @ rest.inverted() @ front, (size, size), 0.95 * unit))
        # Image rows run upwards, so the lower row comes first.
        sheet = numpy.concatenate([numpy.concatenate(rows, axis=1), sheet])
    store(sheet, target)


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = (attach if mode == "attach" else inspect)(request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
