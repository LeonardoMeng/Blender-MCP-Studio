# SPDX-License-Identifier: MIT
"""Fixed worker: lay hair on a head, look for bare scalp, and compare hair with pictures."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_outer as outer  # noqa: E402
import _blender_sway  # noqa: E402
import strands  # noqa: E402
from _blender_body import character, crown, head_size, is_animal, linear  # noqa: E402
from _blender_motion import Contacts  # noqa: E402

TURNS = {"front": 0, "left": 90, "back": 180, "right": 270}
PIXELS = 160  # Per head height, for comparing
TILE = 360  # Height of the pictures in the sheet
CODES = {  # Flat colors that mark zones in a render
    "cap": (1, 0, 0), "bangs": (0, 1, 0), "left": (0, 0, 1), "right": (1, 1, 0),
    "back": (1, 0, 1), "tails": (0, 1, 1), "other": (1, 1, 1),
}  # fmt: skip
NAMES = list(CODES)
OUTLINE = [round(1.2 - 0.2 * i, 1) for i in range(30)]


def zone_of(obj):
    """Zone of a hair object. Hair that a client modeled itself is one zone."""
    if obj.get("studio_role") != "part":
        return None
    name = obj["studio_part"].lower()
    loose = obj["studio_mount"] == "hair" or "hair" in name or "发" in name
    return obj.get("studio_hair") or ("other" if loose else None)


class Head:
    """The head and body of a character in its rest pose, in head heights above the chin."""

    def __init__(self, rig, body):
        contacts = Contacts(rig, body)
        rig.data.pose_position = "REST"
        bpy.context.view_layer.update()
        self.points, self.faces, self.owner = contacts.rest, contacts.faces, contacts.owner
        self.unit = head_size(rig, self.points)
        self.chin = crown(rig, self.points) - self.unit
        self.rig = rig
        points = [Vector((p.x, p.y, p.z - self.chin)) / self.unit for p in self.points]
        mine = [f for f in self.faces if all(self.owner[v] in ("head", "neck", "leftEye", "rightEye") for v in f)]
        self.tree = BVHTree.FromPolygons(points, mine)
        self.body = BVHTree.FromPolygons(points, [f for f in self.faces if self.owner[f[0]] not in ("head", "leftEye", "rightEye")])
        level = [p.y for f in mine for p in (points[v] for v in f) if abs(p.z - 0.5) < 0.12]
        self.depth = (min(level) + max(level)) / 2
        self.low = min(p.z for p in points)

    def world(self, p):
        return Vector(p) * self.unit + Vector((0, 0, self.chin))

    def _out(self, middle, way):
        spot = self.tree.ray_cast(middle + way * 3, -way)[0]
        return (spot - middle).length if spot else None

    def _marks(self):
        bones = self.rig.data.bones
        at = lambda n, end="head_local": (  # noqa: E731
            (self.rig.matrix_world @ getattr(bones[n], end)).z - self.chin
        ) / self.unit
        eyes = at("leftEye") if "leftEye" in bones else 0.47
        shoulder, hips, knees = at("leftUpperArm"), at("leftUpperLeg"), at("leftLowerLeg")
        marks = dict(
            brow=eyes + (0.19 if eyes < 0.42 else 0.11), eyes=eyes, nose=0.68 * eyes, mouth=0.36 * eyes,
            chin=0.0, neck=shoulder / 2, shoulder=shoulder, chest=0.62 * shoulder + 0.38 * hips,
            waist=0.3 * shoulder + 0.7 * hips, hips=hips, knees=knees,
        )  # fmt: skip
        return marks

    def field(self):
        middle, skull, girth = Vector((0, self.depth, strands.MIDDLE)), [], []
        for i in range(72):
            a = math.radians(5 * i)
            flat = Vector((math.sin(a), -math.cos(a), 0))
            rows = []
            for j in range(37):
                t = math.radians(5 * j)
                rows.append(self._out(middle, flat * math.sin(t) + Vector((0, 0, math.cos(t)))) or rows[-1])
            skull.append(rows)
            line = [self._out(Vector((0, self.depth, k / 40)), flat) for k in range(41)]
            known = [v for v in line if v]
            girth.append([v or known[0 if k < 20 else -1] for k, v in enumerate(line)])
        soft = lambda rows, end: [  # noqa: E731
            [sum(rows[(i + n) % 72][j] for n in (-1, 0, 1)) / 3 if 2 < j < end else rows[i][j] for j in range(len(rows[0]))]
            for i in range(72)
        ]
        xs = [round(-2 + 0.05 * m, 2) for m in range(81)]
        zs = [round(0.05 - 0.05 * k, 2) for k in range(int((0.05 - self.low) / 0.05) + 1)]
        front, back = [], []
        for x in xs:
            hit = lambda y, way: [  # noqa: E731
                (s := self.body.ray_cast(Vector((x, y, z)), Vector((0, way, 0)))[0]) and s.y for z in zs  # noqa: B023
            ]
            front.append(hit(-5, 1))
            back.append(hit(5, -1))
        return strands.Field(self.depth, soft(skull, 37), soft(girth, 41), xs, zs, front, back, self._marks())


def scalp(head, parts):
    """Bare spots on the part of the head that a hairstyle covers, and how much is covered at all.

    A spot is bare when someone straight in front of it sees skin. Around the ears and the nape
    many hairstyles end, so there only a strip with hair on both sides counts.
    """
    trees = [
        BVHTree.FromPolygons([(o.matrix_world @ v.co) for v in o.data.vertices], [tuple(f.vertices) for f in o.data.polygons])
        for o in parts
    ]
    line = [(0, 0.88), (40, 0.86), (75, 0.72), (90, 0.4), (115, 0.25), (180, 0.22)]
    middle = Vector((0, head.depth, strands.MIDDLE))
    low = [(0, 9), (74, 9), (75, 0.08), (180, 0.08)]
    count, bare = 0, []
    for ring in range(1, 46):
        t, steps, seen = math.radians(3 * ring), max(6, round(120 * math.sin(math.radians(3 * ring)))), []
        for step in range(steps):
            a = 2 * math.pi * step / steps
            way = Vector((math.sin(a) * math.sin(t), -math.cos(a) * math.sin(t), math.cos(t)))
            spot, normal, _, _ = head.tree.ray_cast(middle + way * 3, -way)
            turn = abs(math.degrees(a) if a <= math.pi else math.degrees(a) - 360)
            if spot is None or spot.z < min(strands.along(line, turn), strands.along(low, turn)):
                seen.append(None)
                continue
            start = head.world(spot + normal * 0.002)
            free = not any(tree.ray_cast(start, normal, 3 * head.unit)[0] for tree in trees)
            seen.append((spot, free, spot.z >= strands.along(line, turn)))
        reach = max(1, round(steps * 25 / 360))
        for step, row in enumerate(seen):
            if not row:
                continue
            spot, free, always = row
            count += always
            beside = [
                any((near := seen[(step + way * n) % steps]) and not near[1] for n in range(1, reach + 1)) for way in (1, -1)
            ]
            if free and (always or all(beside)):
                bare.append(spot)
    spots = []
    left = list(bare)
    while left:
        near = [p for p in left if (p - left[0]).length < 0.25]
        left = [p for p in left if (p - left[0]).length >= 0.25]
        spots.append((len(near), sum(near, Vector()) / len(near)))
    spots.sort(key=lambda s: -s[0])
    return dict(
        covered=max(0, 1 - len(bare) / count),
        bare=len(bare) / count,
        spots=[dict(share=n / count, at=[round(v, 2) for v in p]) for n, p in spots[:3]],
    )


# Making


def stored(body):
    return json.loads(body["studio_hair"]) if body.get("studio_hair") else None


def lay(rig, body, head, changes, defaults):
    """Replace the zones of a character with freshly made ones."""
    spec = strands.merge(stored(body), changes)
    hair = strands.full(spec, defaults)
    mount = outer.mounts(rig)["hair"]
    home = mount.matrix_world.translation
    base = (Vector(home) - Vector((0, 0, head.chin))) / head.unit
    collection, paints = body.users_collection[0], {}
    for obj in outer.outer():
        if obj.get("studio_hair"):
            old = obj.data
            bpy.data.objects.remove(obj)
            bpy.data.meshes.remove(old)
    bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
    for name, made in strands.build(head.field(), hair).items():
        points, faces, which = [], [], []
        for rows, paint in ((made["pieces"], 0), (made["ties"], 1)):
            for piece in rows:
                start = len(points)
                points += piece[0]
                faces += [[start + v for v in f] for f in piece[1]]
                which += [paint] * len(piece[1])
        mesh = bpy.data.meshes.new(f"hair {name}")
        mesh.from_pydata([(Vector(p) - base) * head.unit for p in points], [], faces)
        mesh.materials.append(outer.material("Hair", hair["color"], paints))
        if made["ties"]:
            mesh.materials.append(outer.material("HairTie", hair["tails"]["tie"], paints))
        if mesh.validate(verbose=False) or len(mesh.polygons) != len(which):
            raise RuntimeError(f"Generated hair is invalid: {name}")
        for face, paint in zip(mesh.polygons, which):
            face.material_index = paint
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(60))
        obj = bpy.data.objects.new(f"hair {name}", mesh)
        collection.objects.link(obj)
        obj.parent = mount
        obj.matrix_world.identity()
        obj.matrix_world.translation = home
        obj["studio_role"], obj["studio_part"], obj["studio_hair"] = "part", f"hair {name}", name
        obj["studio_mount"], obj["studio_mirrored"], obj["studio_source"] = "hair", False, "[]"
        # Middle lines from root to tip in part coordinates, for bones that make the hair sway
        lines = [[[round(a - b, 4) for a, b in zip(p, base)] for p in piece[2]] for piece in made["pieces"] if piece[2]]
        obj["studio_strands"] = json.dumps(lines)
    body["studio_hair"] = json.dumps(spec)
    bpy.context.view_layer.update()
    return hair


# Looking


def flat(studio, on):
    """Switch between a shaded picture and one where colors mark the zones."""
    scene = bpy.context.scene
    shading = scene.display.shading
    scene.display.render_aa = "OFF" if on else "8"
    scene.view_settings.exposure = 0 if on else outer.EXPOSURE
    shading.light, shading.color_type = ("FLAT", "OBJECT") if on else ("STUDIO", "TEXTURE")
    shading.show_cavity = not on
    shading.background_color = [0, 0, 0] if on else [0.8 / 2**outer.EXPOSURE] * 3
    for obj in scene.objects:
        if obj.type == "MESH":
            code = CODES.get(zone_of(obj), (0.2, 0.2, 0.2))
            obj.color = (*code, 1)


def codes(pixels):
    """Zone number of each pixel, -1 without hair, and whether anything is there."""
    rgb = pixels[..., :3]
    # Gray marks what is not hair. White hair modeled by the client is the only other gray.
    zones = numpy.full(rgb.shape[:2], -1, dtype=int)
    for index, code in enumerate(CODES.values()):
        zones[(numpy.abs(rgb - numpy.array(code)) < 0.1).all(axis=2)] = index
    return zones, rgb.max(axis=2) > 0.05


def lab(rgb):
    v = numpy.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = v @ numpy.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    f = numpy.cbrt(xyz / numpy.array([0.9505, 1, 1.089]) + 1e-6)
    return numpy.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def rgb(text):
    return [int(text[i : i + 2], 16) / 255 for i in (1, 3, 5)]


def calm(mask, times=2):
    """Majority of the neighbours, against specks and thin lines."""
    for _ in range(times):
        near = numpy.zeros(mask.shape, dtype=int)
        wide = numpy.pad(mask.astype(int), 2, mode="edge")
        for dy in range(5):
            for dx in range(5):
                near += wide[dy : dy + mask.shape[0], dx : dx + mask.shape[1]]
        mask = near >= 13
    return mask


def reference(view, top):
    """Hair and background of one picture, at PIXELS per head height, rows running up."""
    try:
        image = bpy.data.images.load(view["file"])
        width, tall = image.size
    except RuntimeError:
        width = tall = 0
    if not width or not tall:
        return None, f"{view['view']}: this picture cannot be read"
    x0, y0, x1, y1 = view["box"]
    if x1 > width or y1 > tall:
        return None, f"{view['view']}: box is outside the picture, which is {width} by {tall}"
    pixels = numpy.empty(width * tall * image.channels, dtype=numpy.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(tall, width, image.channels)
    if image.channels < 3:
        pixels = numpy.repeat(pixels[..., :1], 3, axis=2)
    elif image.channels == 4:
        pixels = pixels[..., :3] * pixels[..., 3:] + numpy.array(rgb(view["background"])) * (1 - pixels[..., 3:])
    bpy.data.images.remove(image)
    scale = (view["chin"] - view["top"]) / top  # Picture pixels per head height
    size = [round((b - a) / scale * PIXELS) for a, b in ((x0, x1), (y0, y1))]
    if max(size) > 3000:
        return None, f"{view['view']}: box is far larger than the head. Check top and chin"
    columns = numpy.minimum(x0 + ((numpy.arange(size[0]) + 0.5) * scale / PIXELS).astype(int), x1 - 1)
    rows = numpy.minimum(y0 + ((numpy.arange(size[1]) + 0.5) * scale / PIXELS).astype(int), y1 - 1)[::-1]
    crop = pixels[tall - 1 - rows][:, columns]
    paints = [*view["hair"], *view["other"], view["background"]]
    known = lab(numpy.array([rgb(p) for p in paints]))
    seen = lab(crop.astype(float))
    nearest = numpy.stack([((seen - k) ** 2).sum(axis=2) for k in known]).argmin(axis=0)
    hair, empty = calm(nearest < len(view["hair"])), nearest == len(paints) - 1
    skip = numpy.zeros(hair.shape, dtype=bool)
    for a, b, c, d in view["ignore"]:
        skip |= ((columns >= a) & (columns < c))[None, :] & ((rows >= b) & (rows < d))[:, None]
    # Height above the chin of the lowest pixel row
    floor = (view["chin"] - y1) / scale
    return dict(picture=crop, hair=hair & ~skip, empty=empty, skip=skip, floor=floor), None


def shifted(rows, dx, blank):
    out = numpy.full_like(rows, blank)
    if dx >= 0:
        out[:, dx:] = rows[:, : rows.shape[1] - dx]
    else:
        out[:, :dx] = rows[:, -dx:]
    return out


def nearest_zone(zones, wanted):
    """Zone of the closest model hair for each wanted pixel, by letting zones grow."""
    zones = zones.copy()
    for _ in range(max(zones.shape)):
        if not (wanted & (zones < 0)).any() or not (zones >= 0).any():
            break
        for axis, way in ((0, 1), (0, -1), (1, 1), (1, -1)):
            moved = numpy.roll(zones, way, axis=axis)
            edge = [slice(None)] * 2
            edge[axis] = 0 if way == 1 else -1
            moved[tuple(edge)] = -1
            zones = numpy.where(zones < 0, moved, zones)
    return zones


def compare(studio, head, view, top):
    """Difference between one picture and the model, in words, numbers and three pictures."""
    ref, problem = reference(view, top)
    if problem:
        return None, None, problem
    tall, width = ref["hair"].shape
    if not ref["hair"].any():
        return None, None, f"{view['view']}: no pixel in the box is closest to a hair color"
    middle = Vector((0, head.depth, ref["floor"] + tall / PIXELS / 2))
    place = studio.around(head.world(middle), TURNS[view["view"]])
    # The reference may stand anywhere in its box, so the model is drawn wider and moved over it.
    side = width + 2 * PIXELS
    size, scale = (side, tall), max(side, tall) / PIXELS * head.unit
    flat(studio, True)
    zones, solid = codes(studio.shoot(place, size, scale))
    flat(studio, False)
    looks = studio.shoot(place, size, scale)[..., :3]
    want, low = ref["hair"], int(max(0, -ref["floor"] * PIXELS))
    best = None
    for dx in range(-PIXELS, PIXELS + 1, 2):
        part = zones[:, PIXELS + dx : PIXELS + dx + width] >= 0
        both = (part & want)[low:].sum() / max(1, ((part | want) & ~ref["skip"])[low:].sum())
        if best is None or both > best[0]:
            best = both, dx
    cut = slice(PIXELS + best[1], PIXELS + best[1] + width)
    zones, solid, looks = zones[:, cut], solid[:, cut], looks[:, cut]
    have = zones >= 0
    # Below the chin arms, clothes and pose differ, so only places that are free in both count.
    under = numpy.zeros(want.shape, dtype=bool)
    under[:low] = True
    missing = want & ~have & ~(under & solid)
    extra = have & ~want & ~ref["skip"] & ~(under & ~ref["empty"])
    near, total = nearest_zone(zones, missing), want.sum()
    parts = {
        name: dict(missing=float((missing & (near == i)).sum() / total), extra=float((extra & (zones == i)).sum() / total))
        for i, name in enumerate(NAMES)
        if ((missing & (near == i)) | (zones == i)).any()
    }
    axis = width / 2 - best[1]  # Column of the character's axis

    def ends(mask, row):
        spots = numpy.nonzero(mask[row])[0]
        return [round(float((spots[i] - axis) / PIXELS), 2) for i in (0, -1)] if len(spots) else None

    outline = []
    for z in OUTLINE:
        row = int((z - ref["floor"]) * PIXELS)
        if 0 <= row < tall and (want[row].any() or have[row].any()):
            outline.append(dict(z=z, reference=ends(want, row), model=ends(have, row)))
    out = dict(
        view=view["view"], match=float((want & have).sum() / (want | missing | extra).sum()), zones=parts, outline=outline
    )
    if view["view"] == "front":
        out["fringe"] = []
        for x in (-0.3, -0.2, -0.1, 0, 0.1, 0.2, 0.3):
            column = round(axis + x * PIXELS)
            tips = []
            for mask in (want, have):
                # Down from the forehead to the first place without hair
                start = min(tall - 1, int((0.86 - ref["floor"]) * PIXELS))
                line = mask[: start + 1, column][::-1] if 0 <= column < width else numpy.array([False])
                free = numpy.nonzero(~line)[0]
                tips.append(round(float(0.86 - (free[0] if len(free) else len(line)) / PIXELS), 2))
            out["fringe"].append(dict(x=x, reference=tips[0], model=tips[1]))
    # Match gray, missing red, extra blue
    paint = numpy.full((tall, width, 3), 0.96, dtype=numpy.float32)
    paint[want & have] = (0.6, 0.6, 0.6)
    paint[(want & ~have) | (have & ~want)] = (0.82, 0.82, 0.82)
    paint[missing], paint[extra] = (0.9, 0.25, 0.2), (0.2, 0.4, 0.95)
    return out, [ref["picture"], looks, paint], None


def tile(pixels):
    """Resized to the common height, with a border."""
    tall, width = pixels.shape[:2]
    wide = max(1, round(width * TILE / tall))
    rows = (numpy.arange(TILE) * tall / TILE).astype(int)
    columns = (numpy.arange(wide) * width / wide).astype(int)
    out = numpy.ones((TILE + 8, wide + 8, 4), dtype=numpy.float32)
    out[4:-4, 4:-4, :3] = pixels[rows][:, columns][..., :3]
    return out


def stack(rows):
    """Rows of tiles from top to bottom, for an image whose rows run up."""
    rows = [numpy.concatenate(r, axis=1) for r in rows]
    wide = max(r.shape[1] for r in rows)
    fill = lambda r: numpy.concatenate(  # noqa: E731
        [r, numpy.ones((r.shape[0], wide - r.shape[1], 4), dtype=numpy.float32)], axis=1
    )
    return numpy.concatenate([fill(r) for r in rows][::-1])


def look(head, target):
    """The head with all hair from the front, front left, left, back and right."""
    spots = [
        o.matrix_world @ Vector(c) for o in bpy.context.scene.objects if zone_of(o) for c in o.bound_box
    ] + [head.world((x, head.depth + y, z)) for x in (-0.55, 0.55) for y in (-0.55, 0.55) for z in (-0.3, 1.1)]
    low, high = (Vector(f(p[i] for p in spots) for i in range(3)) for f in (min, max))
    center, half = (low + high) / 2, (high - low) / 2
    reach = 1.05 * math.hypot(half.x, half.y)
    studio = outer.Studio(target, 20 * head.unit)
    flat(studio, False)
    tall = 1.05 * half.z
    size = (round(480 * reach / tall), 480) if reach < 2 * tall else (960, round(960 * tall / reach))
    rows = [
        studio.shoot(studio.around(center, degrees), size, 2 * max(reach, tall))[..., :3]
        for degrees in (0, 40, 90, 180, 270)
    ]
    return studio, [tile(r) for r in rows]


def run(mode, request, target):
    rig, body = character()
    if "hair" not in outer.mounts(rig):
        return dict(missing="mounts")
    if is_animal(body):
        return dict(problem="Hair by zones is made for people. Make fur, mane and tufts of an animal with shape_character")
    actions, scene, frame = set(bpy.data.actions), bpy.context.scene, bpy.context.scene.frame_current
    # Hair is made and compared on the rest pose, whatever motion is active.
    head = Head(rig, body)
    result = {}
    if mode == "make":
        result["hair"] = lay(rig, body, head, request["changes"], request["defaults"])
        for item in set(bpy.data.actions) - actions:
            bpy.data.actions.remove(item)
        rig.data.pose_position = "POSE"
        _blender_sway.renew(rig, body)
        result["sway"] = _blender_sway.report(body)
        scene.frame_set(frame)
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
        rig.data.pose_position = "REST"
        bpy.context.view_layer.update()
    else:
        spec = stored(body)
        result["hair"] = strands.full(spec, request["defaults"]) if spec else None
    parts = [o for o in outer.outer() if zone_of(o) and o.data.polygons]
    if not parts:
        return result | dict(problem="This character has no hair to compare. Use make_hair first")
    result["otherHair"] = sorted({o["studio_part"] for o in parts if zone_of(o) == "other"})
    result["scalp"] = scalp(head, parts)
    result["marks"] = {k: round(v, 3) for k, v in head._marks().items()}
    studio, tiles = look(head, target)
    sheet, result["views"] = [tiles], []
    top = 1 + (result["hair"] or request["defaults"])["cap"]["volume"]
    for view in request["views"]:
        row, pictures, problem = compare(studio, head, view, top)
        if problem:
            return result | dict(problem=problem)
        result["views"].append(row)
        if len(result["views"]) % 2:  # Two views share a row
            sheet.append([])
        sheet[-1] += [tile(p) for p in pictures]
    outer.store(stack(sheet), Path(target).with_name("view.png"))
    return result


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    result = run(mode, request, target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
