# SPDX-License-Identifier: MIT
"""Fixed worker: import a CC0 body with standard bone names, or retarget clips onto a body."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_adjust  # noqa: E402
import _blender_face  # noqa: E402
import _blender_gait  # noqa: E402
import _blender_feet  # noqa: E402
import _blender_hands  # noqa: E402
import _blender_plugins  # noqa: E402
import _blender_sway  # noqa: E402
import measures  # noqa: E402
from _blender_body import (  # noqa: E402
    PAWS, activate, assign, character, crossings, curves, head_size, hide, is_animal, mount, one, repeat, shape,
)  # fmt: skip

FPS = 30
LIES = 0.03  # Share of the leg length. Trunk or head this low means that the body lies on the floor.
MEETS = 0.005  # Share of the faces that may meet unnoticed, as in LIMITS of starter.py
AIR = 0.01  # Share of the body height. Above this, nothing touches the floor.


def load(path):
    """Import one glTF file and return only the objects it added."""
    known = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path, disable_bone_shape=True)
    return [o for o in bpy.data.objects if o not in known]


def tint(obj):
    """Give the material the color that the pack keeps in a second color layer, such as dark eyebrows.

    Programs only read the first layer, which is plain white, so the eyebrows would stay white.
    """
    layers = obj.data.color_attributes
    if len(layers) < 2:
        return
    color, *others = {tuple(item.color) for item in layers[-1].data}
    if others:
        raise RuntimeError(f"{obj.name} has more than one color in {layers[-1].name}")
    for material in obj.data.materials:
        tree = material.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        mix = shader.inputs["Base Color"].links[0].from_node
        link = next(i.links[0] for i in mix.inputs if i.is_linked and i.links[0].from_node.type == "ATTRIBUTE")
        socket, source = link.to_socket, link.from_node
        tree.links.remove(link)
        tree.nodes.remove(source)
        socket.default_value = color
    while layers:
        layers.remove(layers[0])


def add_mounts(rig, body, collection, table):
    """Put each mount where a line towards the body first meets its surface."""
    points, faces = shape(body, bpy.context.evaluated_depsgraph_get())
    tree, unit = BVHTree.FromPolygons(points, faces), head_size(rig, points)
    for spec in table:
        out = Vector(spec["direction"]).normalized()
        start = rig.matrix_world @ rig.data.bones[spec["from"]].head_local
        start += Vector(spec["offset"]) * unit
        spot = tree.ray_cast(start + out * unit * 3, -out)[0]
        if spot is None:
            raise RuntimeError(f"No surface for mount {spec['name']}")
        mount(rig, collection, spec["name"], spec["bone"], spot, out, 0.2 * unit)


def place(request, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    added = load(request["file"])
    rig = one((o for o in added if o.type == "ARMATURE"), "armature")
    meshes = [o for o in added if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
    for obj in added:
        if obj is not rig and obj not in meshes:
            bpy.data.objects.remove(obj)
    names = request["bones"]
    missing = names.keys() - rig.data.bones.keys()
    if missing:
        raise RuntimeError(f"Missing bones: {sorted(missing)}")
    # Renaming a bone also renames the vertex groups of its meshes.
    for old, new in names.items():
        rig.data.bones[old].name = new
    collection = bpy.data.collections.new("StudioBody")
    scene.collection.children.link(collection)
    for obj in (rig, *meshes):
        for old in list(obj.users_collection):
            old.objects.unlink(obj)
        collection.objects.link(obj)
    for obj in meshes:
        tint(obj)
    rig.name = rig.data.name = "BodyRig"
    body = max(meshes, key=lambda o: len(o.data.polygons))
    body.name = body.data.name = "Body"
    body["studio_role"] = "body"
    body["studio_standard"] = request["standard"]
    if not request.get("visible", True):
        hide(body)
    activate(rig)
    bpy.ops.file.pack_all()
    absent = [i.name for i in bpy.data.images if i.source == "FILE" and not i.packed_file]
    if absent:
        raise RuntimeError(f"Missing textures: {absent}")
    for image in bpy.data.images:
        # The images are inside the file now. Do not keep the folders of this computer with them.
        if image.packed_file:
            name = image.filepath.replace("\\", "/").rsplit("/", 1)[-1]
            # Blender writes the whole text buffer, so a long path first wipes the rest of the old one.
            for path in ("x" * 1000, f"//{name}"):
                for packed in image.packed_files:
                    packed.filepath = path
                image.filepath_raw = path
    bpy.context.view_layer.update()
    add_mounts(rig, body, collection, request["mounts"])
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    contacts = Contacts(rig, body)
    points = contacts.rest
    spots = {o["studio_mount"]: o.matrix_world.translation for o in scene.objects if o.get("studio_mount")}
    return dict(
        layout=measures.layout(points, contacts.owner, spots, head_size(rig, points)),
        height=max(p.z for p in points) - min(p.z for p in points),
        vertices=len(body.data.vertices),
        faces=len(body.data.polygons),
        bones=len(rig.data.bones),
        meshes=[o.name for o in meshes],
        mounts=sorted(m["name"] for m in request["mounts"]),
    )


def rotation(matrix):
    return matrix.to_quaternion().normalized()


def leg(points):
    """Length of the left leg, which decides how far the hips may travel."""
    hip, knee, ankle = points
    return (hip - knee).length + (knee - ankle).length


LEG = ("leftUpperLeg", "leftLowerLeg", "leftFoot")


def sample(rig, action, names, fps, skins=()):
    """World turns away from the rest pose, per standard bone and frame.

    With the meshes of the source it also tells how high its lowest point is above the floor.

    All supported rigs rest in a T pose facing -Y, so these turns mean the same on any of them.
    """
    assign(rig, action)
    start, end = action.frame_range
    count = max(1, round((end - start) * fps / bpy.context.scene.render.fps))
    turn = rotation(rig.matrix_world)
    size = rig.matrix_world.to_scale().x
    rest = {n: turn @ rotation(rig.data.bones[o].matrix_local) for o, n in names.items()}
    hips = next(o for o, n in names.items() if n == "hips")
    home = rig.matrix_world @ rig.data.bones[hips].head_local
    old = {n: o for o, n in names.items()}
    length = leg([rig.data.bones[old[n]].head_local * size for n in LEG])
    joints = [s + n for s in ("left", "right") for n in ("Foot", "Toes")]
    home_feet = {n: rig.matrix_world @ rig.data.bones[old[n]].head_local for n in joints}
    frames = []
    for index in range(count + 1):
        time = start + (end - start) * index / count
        bpy.context.scene.frame_set(math.floor(time), subframe=time % 1)
        turns = {
            n: turn @ rotation(rig.pose.bones[o].matrix) @ rest[n].inverted() for o, n in names.items()
        }
        feet = {n: rig.matrix_world @ rig.pose.bones[old[n]].head for n in joints}
        lows, trunk = [], dict(torso=[], head=[])
        for skin, middle in skins:
            points = [p.z for p in shape(skin, bpy.context.evaluated_depsgraph_get())[0]]
            lows += points
            for part, chosen in middle.items():
                trunk[part] += [points[i] for i in chosen]
        on = [min(z, default=math.inf) / length < LIES for z in trunk.values()]
        frames.append(
            dict(
                low=min(lows, default=0) / length,
                lying=any(on),
                flat=all(on),
                turns=turns,
                track=_blender_feet.track(home_feet, feet, turns, length),
                shift=(rig.matrix_world @ rig.pose.bones[hips].head - home) / length,
            )
        )
    return frames


def trunk(obj, names):
    """Vertices of a source mesh that belong to its torso and to its head."""
    groups = {g.index: names.get(g.name) for g in obj.vertex_groups}
    out = dict(torso=[], head=[])
    for v in obj.data.vertices:
        bone = groups[max(v.groups, key=lambda g: g.weight).group] if v.groups else None
        if bone and region(bone)[0] in out:
            out[region(bone)[0]].append(v.index)
    return out


def region(bone):
    """Coarse body region and whether the bone sits at the joint to the torso."""
    side = next((s for s in ("left", "right") if bone.startswith(s)), None)
    if not side:
        return "head" if bone in ("head", "neck") else "torso", bone == "neck"
    part = bone[len(side) :]
    if part in ("Eye", "Ear"):
        return "head", False
    if part in ("UpperLeg", "LowerLeg", "Foot", "Toes"):
        return side + "Leg", part == "UpperLeg"
    return side + "Arm", part in ("Shoulder", "UpperArm")


def collides(a, b):
    """Folds at a joint and closed fingers are normal. Different body regions meeting is not."""
    (one, near), (two, close) = region(a), region(b)
    if one == two:
        return False
    return not (near and close or "torso" in (one, two) and (near or close))


class Poser:
    """Turns source frames into local bone values for one body."""

    def __init__(self, rig):
        self.rig = rig
        self.world = rotation(rig.matrix_world)
        self.bones = [b for b in rig.data.bones if not b.parent]
        for bone in self.bones:  # Parents first
            self.bones.extend(bone.children)
        self.rest = {b.name: rotation(b.matrix_local) for b in self.bones}
        self.length = leg([rig.data.bones[n].head_local for n in LEG])

    def values(self, frame):
        """Rotation per bone and the hips location. Bones the source lacks follow their parent."""
        out, posed, place = {}, {}, None
        for bone in self.bones:
            carried = self.rest[bone.name]
            if bone.parent:
                parent = bone.parent.name
                carried = posed[parent] @ self.rest[parent].inverted() @ carried
            turn = frame["turns"].get(bone.name)
            goal = carried
            if turn is not None:
                goal = self.world.inverted() @ turn @ self.world @ self.rest[bone.name]
            posed[bone.name] = goal
            out[bone.name] = carried.inverted() @ goal
            if bone.name == "hips":
                shift = self.world.inverted() @ frame["shift"] * self.length
                place = carried.inverted() @ shift
        return out, place

    def show(self, frame):
        turns, place = self.values(frame)
        for name, value in turns.items():
            self.rig.pose.bones[name].rotation_quaternion = value
        self.rig.pose.bones["hips"].location = place
        bpy.context.view_layer.update()

    def write(self, frames, name, loop=True):
        """Every bone is keyed, so nothing is left over from the motion shown before."""
        old = bpy.data.actions.get(name)
        if old:
            bpy.data.actions.remove(old)
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        assign(self.rig, action)
        before = {}
        for index, frame in enumerate(frames):
            turns, place = self.values(frame)
            for bone, value in turns.items():
                if index and bone not in frame["turns"]:
                    continue
                # Not make_compatible, which gives NaN when two frames are almost the same.
                if bone in before and value.dot(before[bone]) < 0:
                    value = -value
                before[bone] = value
                pose = self.rig.pose.bones[bone]
                pose.rotation_quaternion = value
                pose.keyframe_insert("rotation_quaternion", frame=index)
            pose = self.rig.pose.bones["hips"]
            pose.location = place
            pose.keyframe_insert("location", frame=index)
        # Source clips are sampled on every frame and played linearly.
        for curve in curves(action):
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
        if loop:
            repeat(action)
        return action


def spread(frames, limb, degrees, legs):
    """Open one arm towards horizontal, or set both feet further apart.

    Beyond 32 degrees the elbow opens instead, because a level upper arm still lifts the hand to
    the hair when the elbow is bent.
    """
    if limb == "legs":
        return [legs.widen(f, degrees) for f in frames]
    out = []
    for frame in frames:
        turns = dict(frame["turns"])
        if limb == "head":  # Bend the neck less, for a head that is too large to tuck in
            torso = turns[next(n for n in ("upperChest", "chest", "spine") if n in turns)]
            for name in ("neck", "head"):
                if name in turns:
                    bent = torso.inverted() @ turns[name]
                    share = min(1, math.radians(degrees) / bent.angle) if bent.angle > 1e-6 else 0
                    turns[name] = torso @ bent.slerp(Quaternion(), share)
        if limb.endswith("Low"):  # Lower the whole arm
            side, across = limb[: -len("ArmLow")], Vector((1 if limb.startswith("left") else -1, 0, 0))
            hand = turns[side + "UpperArm"] @ across + turns[side + "LowerArm"] @ across
            axis = hand.cross(Vector((0, 0, -1)))
            if axis.length > 1e-3:
                extra = Quaternion(axis, math.radians(degrees))
                for name in turns:
                    if region(name)[0] == side + "Arm" and name != side + "Shoulder":
                        turns[name] = extra @ turns[name]
        for side, x in (("left", 1), ("right", -1)):
            if limb == side + "Arm":
                # In the T pose the arm points along X, so its turn gives its direction.
                across = Vector((x, 0, 0))
                parts = [n for n in turns if region(n)[0] == limb and n != side + "Shoulder"]
                for bone, angle in (("UpperArm", min(degrees, 32)), ("LowerArm", degrees - 32)):
                    if angle <= 0:
                        continue
                    full = (turns[side + bone] @ across).rotation_difference(across)
                    share = min(1, math.radians(angle) / full.angle) if full.angle > 1e-6 else 0
                    extra = Quaternion().slerp(full, share)
                    for name in parts:
                        if bone == "UpperArm" or name != side + "UpperArm":
                            turns[name] = extra @ turns[name]
        out.append(frame | dict(turns=turns))
    return out


class Contacts:
    """Finds body regions that pass through each other, compared with the rest pose."""

    def __init__(self, rig, body):
        self.body = body
        rig.data.pose_position = "REST"
        bpy.context.view_layer.update()
        self.rest, self.faces = self.shape()
        self.known = crossings(self.rest, self.faces)
        rig.data.pose_position = "POSE"
        names = {g.index: g.name for g in body.vertex_groups}
        self.owner = []
        for v in body.data.vertices:
            bone = rig.data.bones[names[max(v.groups, key=lambda g: g.weight).group]]
            # Finger tips keep their pack names. They belong to the nearest standard bone.
            while bone.parent and "_leaf_" in bone.name:
                bone = bone.parent
            self.owner.append(bone.name)
        self.worn = None
        self.feet_of = {s: (s + "Foot", s + "Toes") for s in ("left", "right")}
        if is_animal(body):
            self.feet_of = PAWS
        self.soles = {s: [i for i, o in enumerate(self.owner) if o in b] for s, b in self.feet_of.items()}
        self.shoes, self.coat = self.shod(rig) if body.get("studio_hidden") else {}, []
        if is_animal(body) and body.get("studio_hidden"):  # An animal lies on what is seen, not on the unseen body
            import _blender_outer  # It imports this module too

            self.coat = _blender_outer.shaped()

    def shod(self, rig):
        """Points of free shapes that move with a foot. They touch the floor instead of the hidden body."""
        import _blender_outer  # It imports this module too

        out = {}
        for obj in _blender_outer.shaped():
            names = {g.index: g.name for g in obj.vertex_groups}
            for v in obj.data.vertices:
                bone = names[max(v.groups, key=lambda g: g.weight).group] if v.groups else ""
                side = next((s for s, bones in self.feet_of.items() if bone in bones), None)
                if side:
                    out.setdefault(side, {}).setdefault(obj, []).append(v.index)
        return out

    def feet(self, points):
        """What touches the floor on each side now. points is the skin from shape."""
        out, graph, seen = {}, bpy.context.evaluated_depsgraph_get(), {}
        for side, chosen in self.soles.items():
            if side not in self.shoes:
                out[side] = [points[i] for i in chosen]
                continue
            out[side] = []
            for obj, rows in self.shoes[side].items():
                if obj not in seen:
                    seen[obj] = _blender_gait.places(obj, graph)
                out[side] += [Vector(p) for p in seen[obj][rows].tolist()]
        return out

    def lowest(self, points):
        """Height of the lowest point above the floor. points is the skin from shape."""
        if self.coat:
            graph = bpy.context.evaluated_depsgraph_get()
            return min(float(_blender_gait.places(o, graph)[:, 2].min()) for o in self.coat)
        inside = {i for side in self.shoes for i in self.soles[side]}
        worn = [p.z for side, rows in self.feet(points).items() if side in self.shoes for p in rows]
        return min(min(p.z for i, p in enumerate(points) if i not in inside), *worn, math.inf)

    def wear(self, rig):
        """Also keep arms away from hair and other parts on the head. Expects the rest pose."""
        import _blender_outer  # It imports this module too

        self.rig, self.head = rig, rig.data.bones["head"].matrix_local.copy()
        points, faces = [], []
        for obj in bpy.context.scene.objects:
            if obj.get("studio_role") == "part" and _blender_outer.carrier(obj) == "head":
                start = len(points)
                # Where it is on the rest pose, relative to the head bone
                space = self.head.inverted() @ rig.matrix_world.inverted() @ obj.matrix_world
                points += [space @ v.co for v in obj.data.vertices]
                faces += [[start + v for v in f.vertices] for f in obj.data.polygons]
        self.arms = [i for i, f in enumerate(self.faces) if region(self.owner[f[0]])[0].endswith("Arm")]
        if faces:
            self.worn = BVHTree.FromPolygons(points, faces)
            # Long hair may already touch the arms of the T pose.
            self.touching = {a for a, _ in self.meet(self.rest, self.head)}

    def meet(self, points, head):
        back = head.inverted() @ self.rig.matrix_world.inverted()
        used = sorted({v for i in self.arms for v in self.faces[i]})
        place = {v: i for i, v in enumerate(used)}
        arms = BVHTree.FromPolygons([back @ points[v] for v in used], [[place[v] for v in self.faces[i]] for i in self.arms])
        return [(self.arms[a], b) for a, b in arms.overlap(self.worn)]

    def shape(self):
        return shape(self.body, bpy.context.evaluated_depsgraph_get())

    def find(self, points):
        """Colliding face pairs, by the pair of bones they belong to."""
        out = {}
        for a, b in crossings(points, self.faces) - self.known:
            pair = tuple(sorted((self.owner[self.faces[a][0]], self.owner[self.faces[b][0]])))
            if collides(*pair):
                out.setdefault(pair, set()).update((a, b))
        if self.worn:
            for a, _ in self.meet(points, self.rig.pose.bones["head"].matrix):
                if a not in self.touching:
                    out.setdefault(("hair", self.owner[self.faces[a][0]]), set()).add(a)
        return out

    def region(self, bone):
        return region(bone)[0]

    def share(self, found):
        return len(set().union(*found.values())) / len(self.faces) if found else 0


def limbs(pair):
    """Which limbs could move to separate this pair."""
    regions = {region(n)[0] for n in pair}
    if regions == {"leftLeg", "rightLeg"}:
        return {"legs"}
    if regions == {"torso", "head"}:
        return {"head"}
    return {r for r in regions if r.endswith("Arm")}


def clear(poser, contacts, legs, frames):
    """Open limbs by the smallest constant angle that separates them, at most 32 degrees.

    Wide hair may also need the elbow to open, by up to 40 more.
    """
    used = {}

    def scan(rows, limb=None):
        out = []
        for frame in rows:
            poser.show(frame)
            found = contacts.find(contacts.shape()[0])
            out.append({p: f for p, f in found.items() if not limb or limb in limbs(p)})
        return out

    hits = scan(frames[::2])
    for limb in sorted({x for found in hits for pair in found for x in limbs(pair)}):
        size = [
            contacts.share({p: f for p, f in found.items() if limb in limbs(p)}) for found in hits
        ]
        worst = sorted((i for i, s in enumerate(size) if s), key=lambda i: -size[i])[:6]
        wide = any("hair" in pair for found in hits for pair in found if limb in limbs(pair))
        ways = [limb]
        if limb.endswith("Arm") and not wide:
            ways.append(limb + "Low")  # Opening an arm in front of the body can lift it into a large head
        for _ in range(3):
            rows, best, angle = [frames[2 * i] for i in worst], max(size), 0
            for way in ways:
                for degrees in range(4, 73 if wide or limb == "head" else 33, 4):
                    left = max(contacts.share(f) for f in scan(spread(rows, way, degrees, legs), limb))
                    if left < best:
                        best, angle, chosen = left, degrees, way
                    if best < 0.001:
                        break
                if best < 0.001:
                    break
            if not angle:
                break
            moved = spread(frames, chosen, angle, legs)
            # What is enough for the worst moments can be too little for another one. Then that one counts too.
            rest = {i: contacts.share(f) for i, f in enumerate(scan(moved[::2], limb)) if i not in worst}
            most = max(rest, key=rest.get, default=None)
            if most is None or rest[most] <= max(best, MEETS):
                break
            worst.append(most)
        if angle:
            frames, used[chosen] = moved, angle
    return frames, used


def ground(rig, contacts, action, count):
    """Move the whole clip vertically so its lowest point touches the floor."""
    scene = bpy.context.scene
    lowest = math.inf
    for index in range(count + 1):
        scene.frame_set(index)
        lowest = min(lowest, contacts.lowest(contacts.shape()[0]))
    up = Vector((0, 0, -lowest))
    hips = rig.data.bones["hips"]
    local = (rig.matrix_world.to_3x3() @ hips.matrix_local.to_3x3()).inverted() @ up
    for curve in curves(action):
        if curve.data_path.endswith('["hips"].location'):
            for key in curve.keyframe_points:
                key.co.y += local[curve.array_index]
                key.handle_left.y += local[curve.array_index]
                key.handle_right.y += local[curve.array_index]
            curve.update()
    return -lowest


def measure(contacts, count):
    """Problems that proportions can cause: limbs entering the body, floor contact, loop seam."""
    scene, rest = bpy.context.scene, contacts.rest
    height = max(p.z for p in rest) - min(p.z for p in rest)
    first = last = None
    travel, low, worst, air = 0, math.inf, (0, 0, {}), []
    for index in range(count + 1):
        scene.frame_set(index)
        points, _ = contacts.shape()
        first = first or points
        last = points
        travel = max(travel, max((p - q).length for p, q in zip(points, first)))
        lowest = contacts.lowest(points)
        low = min(low, lowest)
        if lowest > AIR * height:
            if air and air[-1][1] == index - 1:
                air[-1][1] = index
            else:
                air.append([index, index])
        found = contacts.find(points)
        if contacts.share(found) > worst[0]:
            worst = (contacts.share(found), index, found)
    pairs = sorted(worst[2], key=lambda p: len(worst[2][p]), reverse=True)
    return dict(
        travel=travel / height,
        lowest=low / height,
        airborne=air,
        loopGap=max((p - q).length for p, q in zip(first, last)) / height,
        crossingFaces=worst[0],
        crossingFrame=worst[1],
        crossingBones=[" / ".join(p) for p in pairs[:5]],
    )


def apply(request, target):
    """Body motions are keyed on the rig and face motions on the face, so both play together."""
    scene = bpy.context.scene
    rig, body = character()
    have = _blender_plugins.state(body, request["names"])
    animal, known = is_animal(body), request["animal"]
    wrong = [m for m in request["needs"] if (m not in known if animal else m in known and m not in request["people"])]
    kind = "studio" if have["body"] == "chibi" else "quaternius"
    motions = request["rigs"][kind]
    if not animal:  # Not every motion has a clip for every body
        wrong += [m for m in request["needs"] if m not in request["face"] and m not in {c["name"] for c in motions} and m not in wrong]
    if wrong:
        return dict(missing=dict(motions=wrong, body=have["body"]))
    able = set(request["bodies"].get(have["body"], []))
    able.update(c for uid in have["installed"] for c in request["provides"][uid])
    wishes = request["adjust"]
    if wishes and animal:
        return dict(missing=dict(adjust=sorted(wishes), body=have["body"]))
    lacking = {m: sorted(set(n) - able) for m, n in request["needs"].items() if set(n) - able}
    if lacking:
        return dict(missing=dict(capabilities=lacking, body=have["body"]))
    for motion in motions if not animal else ():
        if not motion["file"]:
            return dict(missing=dict(pack=motion["pack"]))
    fps = scene.render.fps / scene.render.fps_base
    import _blender_outer  # It imports this module too

    with _blender_outer.without_lines():
        sways = "sway" in have["installed"]
        if animal:
            out = _blender_gait.move(rig, body, list(request["needs"]), known, fps, sways)
        else:
            out = move(rig, body, motions, fps, sways, wishes) if motions else {}
    face, playing = request["face"], _blender_face.playing()
    if not face and playing in request["faces"]:
        # Fit the face motion that is already there to the new body loop.
        _blender_face.animate(rig, {playing: request["faces"][playing]}, fps)
    elif face:
        out |= _blender_face.animate(rig, face, fps)
    active = rig.animation_data.action if rig.animation_data else None
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False, copy=True)
    return dict(motions=out, active=dict(body=active and active.name, face=_blender_face.playing()))


def move(rig, body, motions, fps, sways, wishes):
    scene = bpy.context.scene
    sampled = {}
    kinds = ("objects", "actions", "meshes", "armatures", "materials", "images", "collections")
    for path in {m["file"] for m in motions}:
        known = {k: set(getattr(bpy.data, k)) for k in kinds}
        added = load(path)
        source = one((o for o in added if o.type == "ARMATURE"), "source armature")
        skins = [o for o in added if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
        for motion in motions:
            if motion["file"] == path:
                clip = one(
                    (a for a in set(bpy.data.actions) - known["actions"]
                     if a.name.split(".")[0] == motion["clip"]),
                    f"clip {motion['clip']}",
                )  # fmt: skip
                sampled[motion["name"]] = sample(
                    source, clip, motion["bones"], fps,
                    () if motion["loop"] else [(o, trunk(o, motion["bones"])) for o in skins],
                )
        for kind in kinds:
            store = getattr(bpy.data, kind)
            for item in set(store) - known[kind]:
                store.remove(item)
    for bone in rig.pose.bones:
        bone.matrix_basis = Matrix()
        bone.rotation_mode = "QUATERNION"
    poser, contacts, legs, out = Poser(rig), Contacts(rig, body), _blender_feet.Legs(rig), {}
    chibi, hands = str(body.get("studio_standard", "")).startswith("studio-chibi"), _blender_hands.Hands(rig, body)
    hang = body.get("studio_arms")
    assign(rig, None)
    contacts.wear(rig)
    for motion in motions:
        name, loop = motion["name"], motion["loop"]
        assign(rig, None)
        lowered, straight = {}, 0
        if chibi and not motion["holds"]:  # A weapon needs the wrist
            sampled[name] = _blender_hands.calm(sampled[name])
            if motion["relaxed"]:
                sampled[name], lowered, straight = _blender_hands.relax(poser, hands, sampled[name], hang)
        wish = wishes.get(name)
        if wish:
            sampled[name] = _blender_adjust.adjust(sampled[name], wish, loop)
        planted, shifts = _blender_feet.plant(poser, contacts, legs, sampled[name], loop)
        if wish and wish["kneeBend"] is not None:
            planted = _blender_adjust.knees(poser, contacts, legs, planted, wish["kneeBend"])
        bent = _blender_feet.turned(sampled[name], planted)
        frames, opened = clear(poser, contacts, legs, planted)
        if not loop:
            frames = _blender_feet.support(poser, contacts, legs, frames)
        action = poser.write(frames, name, loop)
        pose = _blender_adjust.describe(rig, frames)
        count = len(frames) - 1
        offset = ground(rig, contacts, action, count)
        action["studio_source"] = json.dumps(motion["source"])
        out[name] = dict(pack=motion["pack"], loop=loop, frames=count, seconds=count / fps, opened=opened, lowered=lowered, elbowsStraightened=straight, legsBent=bent, groundOffset=offset)
        out[name]["pose"] = pose
        if wish:
            action["studio_adjust"] = json.dumps(wish)
        out[name] |= measure(contacts, count) | dict(hands=hands.worst(range(0, count + 1, 2)))
        action.use_frame_range, action.use_cyclic = True, loop
        action.frame_start, action.frame_end = 0, count
        action["studio_play"] = json.dumps(dict(once=not loop, shifts=shifts, crossing=motion["crossing"]))
    if sways:
        _blender_sway.bake(rig, body, set(out))
    first = motions[0]["name"]
    assign(rig, bpy.data.actions[first])
    scene.frame_start = 0
    # The last frame of a loop repeats the first one.
    scene.frame_end = max(1, out[first]["frames"] - out[first]["loop"])
    scene.frame_set(0)
    return out


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = (place if mode == "body" else apply)(request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
