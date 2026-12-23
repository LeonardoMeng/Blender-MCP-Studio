# SPDX-License-Identifier: MIT
"""Worker for free shapes. run executes a script of the client in a locked process, finish checks and
draws the result in another one that the script never touches.
"""

from contextlib import redirect_stdout
import io
import json
import math
from pathlib import Path
import sys
import traceback

import bpy
from mathutils import Matrix, Vector
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
import _blender_places  # noqa: E402
import _blender_sway  # noqa: E402
import _studio_kit as kit  # noqa: E402
from _blender_body import character, crown, head_size, is_animal, shape, turned  # noqa: E402
from _blender_outer import Studio, mounts, store  # noqa: E402
from _blender_preview import number  # noqa: E402

TALL = 620  # Pixels of the largest view in the comparison
GRAY = 0.93
PLACES, CLOSE = 8, 230  # How many differences are named and enlarged, and their size in pixels
SAID = 4000  # Letters that a script can print


def quiet(rig):
    """The T pose without a motion. Returns what has to come back."""
    data = rig.animation_data
    action = data.action if data else None
    slot = data.action_slot if action else None
    if action:
        data.action = None
    for bone in rig.pose.bones:
        bone.matrix_basis.identity()
    bpy.context.view_layer.update()
    return action, slot


def base(rig, body):
    """What a script must leave alone: skeleton, base body and motions."""
    return (
        [(b.name, b.parent and b.parent.name, *map(tuple, b.matrix_local)) for b in rig.data.bones],
        [tuple(v.co) for v in body.data.vertices], [g.name for g in body.vertex_groups], tuple(body.items()),
        [tuple(c) for o in (rig, body) for c in o.matrix_world], sorted(a.name for a in bpy.data.actions),
    )  # fmt: skip


def run(request, target):
    rig, body = character()
    before, request["arms"] = quiet(rig), 0 if is_animal(body) else request["arms"]
    known, intact, said = set(bpy.data.objects), base(rig, body), io.StringIO()
    studio = kit.Kit(rig, body, request["sheet"], mounts(rig), request["arms"])
    space = dict(__name__="script", bpy=bpy, np=np, math=math, Vector=Vector, Matrix=Matrix, studio=studio)
    try:
        with redirect_stdout(said):
            for name, text in request["scripts"]:
                exec(compile(text, name, "exec"), space)  # noqa: S102  This is the purpose of the tool
    except BaseException as error:  # noqa: BLE001  Also a script that calls exit
        rows = [f for f in traceback.extract_tb(error.__traceback__) if f.filename in dict(request["scripts"])]
        if isinstance(error, SyntaxError) and error.lineno:
            where = f"{error.filename}, line {error.lineno}"
        else:
            where = f"{rows[-1].filename}, line {rows[-1].lineno}" if rows else "script"
        return dict(error=f"{where}: {type(error).__name__}: {error}", said=said.getvalue()[-SAID:])
    try:
        same = base(rig, body) == intact
    except ReferenceError:
        same = False
    if not same:
        return dict(error="The script changed the skeleton, the base body or the motions. They have to stay as they are, so that motions and checks work. Make parts with studio.part instead")
    loose = [o.name for o in bpy.data.objects if o not in known and not o.get("studio_role")]
    if loose:
        return dict(error=f"These objects do not belong to the character: {', '.join(loose[:5])}. Hand their points and faces to studio.Shape and studio.part, then remove them")
    if not studio.touched and not studio.removed and said.getvalue() and not request["keep"]:
        # A script that measures. The original goes on, with a picture if a place was asked for.
        return dict(said=said.getvalue()[-SAID:], only=True)
    if not studio.touched and not studio.removed:
        return dict(error="The script made no part. Call studio.part")
    if before[0]:
        rig.animation_data.action, rig.animation_data.action_slot = before
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    return dict(touched=list(dict.fromkeys(studio.touched)), removed=studio.removed, said=said.getvalue()[-SAID:])


def clean():
    """Nothing in the result may run code or point to other files when a person opens it."""
    for text in list(bpy.data.texts):
        bpy.data.texts.remove(text)
    for name in dir(bpy.data):
        items = getattr(bpy.data, name)
        if isinstance(items, bpy.types.bpy_prop_collection):
            for item in items:
                data = getattr(item, "animation_data", None)
                for driver in list(data.drivers) if data else []:
                    data.drivers.remove(driver)
    if bpy.data.libraries:
        raise RuntimeError("Linked files are not allowed")
    for image in bpy.data.images:
        if image.source == "FILE" and not image.packed_file:
            raise RuntimeError("Images have to be packed")


def made():
    return [o for o in bpy.context.scene.objects if o.get("studio_shaped") and o.type == "MESH"]


def facts(rig):
    """What a client should know about each shaped part."""
    out, bones = [], set(rig.data.bones.keys())
    for obj in made():
        mesh = obj.data
        mesh.calc_loop_triangles()
        spots = [obj.matrix_world @ v.co for v in mesh.vertices]
        names = {g.index: g.name for g in obj.vertex_groups}
        bare = 0
        if obj["studio_role"] == "made":
            bare = sum(not any(g.weight > 1e-4 and names[g.group] in bones for g in v.groups) for v in mesh.vertices)
        shell = 2 if kit.OUTLINE in obj.modifiers else 1
        out.append(
            dict(
                name=obj["studio_part"], follows=obj.get("studio_hair") and f"hair {obj['studio_hair']}" or obj.get("studio_mount") or "body",
                triangles=len(mesh.loop_triangles) * shell, unweighted=bare,
                low=[round(min(p[i] for p in spots), 3) for i in range(3)],
                high=[round(max(p[i] for p in spots), 3) for i in range(3)],
            )
        )  # fmt: skip
    return out


# Comparing


def scaled(picture, wide, tall):
    """Resize by averaging, good enough for looking and comparing."""
    h, w = picture.shape[:2]
    many = max(1, math.ceil(max(h / tall, w / wide)))
    y = np.clip(((np.arange(tall * many) + 0.5) * h / (tall * many)).astype(int), 0, h - 1)
    x = np.clip(((np.arange(wide * many) + 0.5) * w / (wide * many)).astype(int), 0, w - 1)
    return picture[np.ix_(y, x)].reshape(tall, many, wide, many, -1).mean((1, 3))


def crop(picture, box):
    """A box of the picture, white where it reaches over the edge."""
    x0, y0, x1, y1 = box
    out = np.ones((y1 - y0, x1 - x0, 3), np.float32)
    h, w = picture.shape[:2]
    a, b, c, d = max(0, x0), min(w, x1), max(0, y0), min(h, y1)
    if a < b and c < d:
        out[c - y0 : d - y0, a - x0 : b - x0] = picture[c:d, a:b]
    return out


class Set:
    """Even light and colors as they are in the paint, so that they can be compared with a drawing."""

    def __init__(self, target, height):
        self.studio = Studio(target, 10 * height)
        scene = bpy.context.scene
        for obj in made():
            if kit.OUTLINE in obj.modifiers:
                obj.modifiers[kit.OUTLINE].show_render = True
        scene.render.engine = "BLENDER_EEVEE"
        scene.view_settings.exposure = 0
        scene.render.film_transparent = True
        scene.eevee.taa_render_samples = 16
        world = scene.world = bpy.data.worlds.new("Preview")
        world.use_nodes = True
        back = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        back.inputs[0].default_value, back.inputs[1].default_value = (1, 1, 1, 1), 0.72
        light = bpy.data.lights.new("Preview", "SUN")
        light.energy, light.use_shadow = 1.3, False
        self.sun = bpy.data.objects.new("Preview", light)
        scene.collection.objects.link(self.sun)

    def shoot(self, center, degrees, size, scale):
        place = self.place = self.studio.around(center, degrees)
        self.sun.matrix_world = place @ Matrix.Rotation(math.radians(-35), 4, "X")
        picture = self.studio.shoot(place, size, scale)[::-1]
        return picture[..., :3], picture[..., 3]


def laid(rig, guide, scene, view, drawn, place, corner, zoom, size):
    """The unseen guide body and its bones over the picture, to find the proportions before building."""
    hidden, guide.hide_render = guide.hide_render, False
    _, cover = scene.shoot(*place)
    guide.hide_render = hidden
    ground = np.median(np.concatenate([drawn[0], drawn[-1], drawn[:, 0], drawn[:, -1]]), axis=0)
    want, have = ~kit.flood(np.abs(drawn - ground).max(2) < kit.NEAR), cover > 0.5
    out = drawn * (1 - 0.35 * have[..., None]) + np.array((0.1, 0.35, 0.95)) * 0.35 * have[..., None]
    rows, columns = np.ogrid[: out.shape[0], : out.shape[1]]
    for bone in rig.data.bones:
        if bone.name == "root" or bone.name.startswith("sway_"):
            continue
        ends = [rig.matrix_world @ p for p in (bone.head_local, bone.tail_local)]
        a, b = (
            (((p[view["axis"]] * view["sign"]) / size + view["middle"] - corner[0]) * zoom, (view["floor"] - p.z / size - corner[1]) * zoom)
            for p in ends
        )
        way = (b[0] - a[0], b[1] - a[1])
        t = np.clip(((columns - a[0]) * way[0] + (rows - a[1]) * way[1]) / max(1e-9, way[0] ** 2 + way[1] ** 2), 0, 1)
        out[np.hypot(columns - a[0] - t * way[0], rows - a[1] - t * way[1]) < 1.6] = (0.9, 0.1, 0.1)
        out[np.hypot(columns - a[0], rows - a[1]) < 4.5] = (0.1, 0.1, 0.1)
    return out.astype(np.float32), round(float((want & have).sum() / max(1, (want | have).sum())), 3)


def compare(rig, height, request, target):
    """Reference, model and their difference for each view, all at the same scale and place."""
    sheet, focus = request["sheet"], request["focus"]
    scene, columns, rows, places = Set(target, height), [], [], []
    views = [v for v in sheet if not focus or v["view"] == focus["view"]]
    tallest = max((focus["box"] if focus else v["box"])[3] - (focus["box"] if focus else v["box"])[1] for v in views) if views else 1
    zoom = min(TALL * (1.6 if focus else 1) / tallest, 4)
    guide = character()[1]
    source = kit.Kit(rig, guide, sheet, mounts(rig)) if views else None
    turned(rig, kit.stand(request["arms"]))
    for view in views:
        x0, y0, x1, y1 = box = focus["box"] if focus else view["box"]
        wide, tall = (max(8, round(v * zoom)) for v in (x1 - x0, y1 - y0))
        size = height / (view["floor"] - view["crown"])  # Metres per pixel
        across, up = ((x0 + x1) / 2 - view["middle"]) * size * view["sign"], (view["floor"] - (y0 + y1) / 2) * size
        center = Vector((0, across, up)) if view["view"] == "side" else Vector((across, 0, up))
        degrees = dict(front=0, back=180).get(view["view"], 90 if view["sign"] > 0 else -90)
        reach = max(wide, tall) / zoom * size
        seen, cover = scene.shoot(center, degrees, (wide, tall), reach)
        drawn = scaled(crop(source.picture(view["view"]), box), wide, tall)
        if not made() and is_animal(guide):
            drawn, fit = laid(rig, guide, scene, view, drawn, (center, degrees, (wide, tall), reach), (x0, y0), zoom, size)
            rows.append(dict(view=view["view"], guide=fit))
        if not made():
            columns.append(drawn)  # Nothing to compare yet, but a closer look at the picture helps
            continue
        frame = np.concatenate([drawn[0], drawn[-1], drawn[:, 0], drawn[:, -1]])
        ground = np.median(frame, axis=0)
        want, have = ~kit.flood(np.abs(drawn - ground).max(2) < kit.NEAR), cover > 0.5
        shown = seen * cover[..., None] + GRAY * (1 - cover[..., None])
        both, mark = want & have, np.ones((tall, wide, 3), np.float32)
        mark[both], mark[want & ~have], mark[have & ~want] = 0.72, (0.85, 0.2, 0.2), (0.2, 0.35, 0.9)
        columns.append(np.concatenate([drawn, shown, mark]))
        apart = float(np.abs(drawn[both] - seen[both]).mean()) if both.any() else 1.0
        rows.append(
            dict(view=view["view"], match=round(float(both.sum() / max(1, (want | have).sum())), 3),
                 missing=round(float((want & ~have).sum() / max(1, want.sum())), 3),
                 tooMuch=round(float((have & ~want).sum() / max(1, want.sum())), 3), color=round(apart, 3))
        )  # fmt: skip
        chin = (view["chin"] - y0) * zoom
        spots = _blender_places.find(drawn, seen, want, have, ground, chin, _blender_places.Parts(scene.place, (wide, tall), reach))
        for spot in spots:
            a, b, c, d = (v / zoom for v in spot["box"])
            box = [round(x0 + a), round(y0 + b), round(x0 + c), round(y0 + d)]
            places.append(spot | dict(view=view["view"], box=box, sight=(view, size, degrees)))
    places = choose(places)
    for index, spot in enumerate(places, 1):
        spot["number"] = index
    if places:
        enlarge(scene, places, source, target)
    if made() and not focus:
        # Drawings only show flat views. A view from the side front tells whether the form is right.
        graph = bpy.context.evaluated_depsgraph_get()
        spots = [p for o in made() for p in shape(o, graph)[0]]
        low, high = (Vector(f(p[i] for p in spots) for i in range(3)) for f in (min, max))
        tall = columns[0].shape[0] // 3 if columns else TALL
        reach = 1.06 * max(high.z - low.z, 2 * max(abs(v) for v in (*low.xy, *high.xy)))
        turns = [scene.shoot((low + high) / 2, d, (tall, tall), reach) for d in ((40, -40, 140) if columns else (0, 40, 90, 180))]
        turns = [seen * cover[..., None] + GRAY * (1 - cover[..., None]) for seen, cover in turns]
        columns += [np.concatenate(turns, axis=0)] if columns else [np.concatenate(turns, axis=1)]
    tall = max(c.shape[0] for c in columns)
    columns = [np.concatenate([c, np.ones((tall - len(c), c.shape[1], 3), np.float32)]) for c in columns]
    whole = np.concatenate(columns, axis=1)
    store(np.concatenate([whole, np.ones((*whole.shape[:2], 1), np.float32)], axis=2)[::-1].astype(np.float32).copy(), target)
    turned(rig, [])
    return rows, places


def choose(places):
    """The worst ones, but not all from one view or about one part, because then the others stay unseen."""
    out, parts = [], {}
    for spot in sorted(places, key=lambda p: -p["score"]):
        used = parts.get(spot["part"], 0)
        if len(out) < PLACES and sum(o["view"] == spot["view"] for o in out) < PLACES // 2 and used < 2:
            parts[spot["part"]] = used + 1
            out.append(spot)
    return out


def enlarge(scene, places, source, target):
    """Each place twice: the reference above, the model below."""
    columns = []
    for spot in places:
        view, size, degrees = spot.pop("sight")
        a, b, c, d = spot["box"]
        half = max(c - a, d - b, (view["floor"] - view["crown"]) * 0.12) * 0.65
        x, y = (a + c) / 2, (b + d) / 2
        box = [round(v) for v in (x - half, y - half, x + half, y + half)]
        across, up = (x - view["middle"]) * size * view["sign"], (view["floor"] - y) * size
        center = Vector((0, across, up)) if view["view"] == "side" else Vector((across, 0, up))
        seen, cover = scene.shoot(center, degrees, (CLOSE, CLOSE), 2 * half * size)
        drawn = scaled(crop(source.picture(view["view"]), box), CLOSE, CLOSE)
        pair = [drawn.copy(), seen * cover[..., None] + GRAY * (1 - cover[..., None])]
        pair[0] = pair[0][::-1].copy()
        pair[0][-26:, :24] = 1
        number(pair[0], spot["number"])
        pair[0] = pair[0][::-1]
        for picture in pair:
            picture[:, -2:] = picture[-2:] = 1
        columns.append(np.concatenate(pair))
    whole = np.concatenate(columns, axis=1)
    store(np.concatenate([whole, np.ones((*whole.shape[:2], 1))], axis=2)[::-1].astype(np.float32).copy(), Path(target).with_name("places.png"))


def finish(request, target, picture):
    scene, frame = bpy.context.scene, bpy.context.scene.frame_current
    rig, body = character()
    before, request["arms"] = quiet(rig), 0 if is_animal(body) else request["arms"]
    points, _ = shape(body, bpy.context.evaluated_depsgraph_get())
    if target:
        clean()
        if request["arms"] >= 30:  # Relaxed motions let the arms hang like this too
            body["studio_arms"] = request["arms"]
        _blender_sway.renew(rig, body)
        bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True)
    height = crown(rig, points)
    layout = dict(height=height, chin=1 - head_size(rig, points) / height, animal=is_animal(body))
    out = dict(layout=layout, parts=facts(rig), sway=_blender_sway.report(body), hidden=bool(body.hide_render))
    if target:
        if before[0]:
            rig.animation_data.action, rig.animation_data.action_slot = before
        scene.frame_set(frame)
        bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
        quiet(rig)
    if made() or request["sheet"]:
        out["views"], out["differences"] = compare(rig, height, request, picture)
    return out


def main():
    mode, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        request = json.load(stream)
    if mode == "run":
        result = run(request, target)
    else:
        result = finish(request, target if mode == "finish" else None, str(Path(target).with_name("picture.png")))
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
