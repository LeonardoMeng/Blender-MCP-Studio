# SPDX-License-Identifier: MIT
"""Four-legged bodies inside Blender: one closed skin around the skeleton, and what differs from people."""

import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
import _studio_kit as kit  # noqa: E402
import measures  # noqa: E402
from _blender_body import PAWS, place  # noqa: E402

FINE = 52  # Cells of the skin over the height or length of the animal


def loft(rows):
    """A closed trunk along the body. A row is (y, top, bottom, half width)."""
    rows = kit.curve(rows, 6)
    a = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    rings = [
        np.stack([w * np.sin(a), np.full(40, y), (top + low) / 2 + (top - low) / 2 * np.cos(a)], axis=1)
        for y, top, low, w in rows
    ]
    return kit.grid(rings, wrap=True, caps=True, flip=rows[0][0] < rows[-1][0])


def chain(points, spots, names, reach):
    """Weights along bones that follow each other, blended around the joints between them."""
    out = [dict() for _ in points]
    spots = [np.array(s, float) for s in spots]
    away, along = [], []
    for a, b in zip(spots, spots[1:]):
        way = b - a
        t = ((points - a) @ way) / max(way @ way, 1e-12)
        along.append(t * np.linalg.norm(way))
        away.append(np.linalg.norm(points - a - np.clip(t, 0, 1)[:, None] * way, axis=1))
    owner = np.argmin(away, axis=0)
    for i, k in enumerate(owner):
        long = np.linalg.norm(spots[k + 1] - spots[k])
        start, end = along[k][i], long - along[k][i]
        row = {names[k]: 1.0}
        if k and start < reach:
            row[names[k - 1]] = 0.5 * (1 - max(0.0, start) / reach)
        elif k + 1 < len(names) and end < reach:
            row[names[k + 1]] = 0.5 * (1 - max(0.0, end) / reach)
        total = sum(row.values())
        out[i] = {b: w / total for b, w in row.items()}
    return out


def pieces(data):
    """Shapes of the body, each with the bones that carry its points."""
    m, ends = data["measures"], {b["name"]: (b["head"], b["tail"]) for b in data["bones"]}
    back, elbow, deep, front, chest, rump, wide, leg = (m[k] for k in ("back", "elbow", "deep", "front", "chest", "rump", "wide", "leg"))
    size, hip = m["size"], ends["hips"][0][1]
    trunk = loft([
        (rump, back - 0.28 * deep, back - 0.52 * deep, 0.3 * wide),
        (rump - 0.12 * deep, back - 0.1 * deep, back - 0.72 * deep, 0.7 * wide),
        (min(hip, rump - 0.3 * deep), back - 0.02 * deep, back - 0.84 * deep, 0.92 * wide),
        ((hip + front) / 2, back - 0.04 * deep, back - 0.86 * deep, 0.94 * wide),
        (front + 0.15 * deep, back, elbow, wide),
        (min(front, chest + 0.3 * deep), back - 0.05 * deep, elbow + 0.06 * deep, 0.88 * wide),
        (chest, back - 0.34 * deep, elbow + 0.4 * deep, 0.4 * wide),
    ])  # fmt: skip
    middle = ["hips", "spine", "chest"]
    spots = [ends["hips"][0], ends["spine"][0], ends["chest"][0], ends["chest"][1]]
    rows = [(trunk, chain(trunk.points * (0, 1, 0), [(0, s[1], 0) for s in spots], middle, 0.3 * deep))]
    skull, (start, base) = m["skull"], ends["neck"]
    low = (0, start[1] + 0.12 * deep, start[2] - 0.08 * deep)
    neck = kit.tube([low, base, skull], [0.78 * deep, 0.62 * (0.5 * deep + 0.5 * size), 0.7 * size], [1.5 * wide, 0.68 * size, 0.7 * size], (1, 0, 0), 28, 20)
    rows.append((neck, chain(neck.points, [low, start, base, skull], ["chest", "neck", "head"], 0.18 * deep)))
    head = kit.ball(skull, (0.5 * size, 0.48 * size, 0.5 * size), 2.1)
    x, y, z = skull
    nose = y - 0.46 * size - m["muzzle"]
    muzzle = kit.tube([(x, y, z - 0.12 * size), (x, y - 0.4 * size, z - 0.17 * size), (x, nose, z - 0.2 * size)], [0.62 * size, 0.46 * size, 0.28 * size], [0.7 * size, 0.46 * size, 0.28 * size], (1, 0, 0), 24, 16)
    rows += [(s, [{"head": 1.0}] * len(s.points)) for s in (head, muzzle)]
    tail = [f"tail{i + 1}" for i in range(sum(b["name"].startswith("tail") for b in data["bones"]))]
    path = [ends[n][0] for n in tail] + [ends[tail[-1]][1]]
    made = kit.tube(path, [m["tail"], m["tail"], 0.85 * m["tail"], 0.5 * m["tail"]], sides=16, steps=40)
    before = tuple(2 * a - b for a, b in zip(path[0], path[1]))
    rows.append((made, chain(made.points, [before, *path], ["hips", *tail], math.dist(path[0], path[1]) * 0.5)))
    for side, s in (("left", 1), ("right", -1)):
        for names, thick in (
            (("Shoulder", "UpperArm", "LowerArm", "Hand", "Fingers"), (0.5 * deep, 0.52 * deep, max(1.25 * leg, 0.3 * deep), 1.05 * leg, leg)),
            (("UpperLeg", "LowerLeg", "Foot", "Toes"), (0.62 * deep, max(1.3 * leg, 0.38 * deep), 1.02 * leg, leg)),
        ):
            bones = [side + n for n in names]
            spots = [ends[b][0] for b in bones] + [ends[bones[-1]][1]]
            flat = [min(t, 1.25 * wide) if i < 2 else min(t, 1.3 * leg) for i, t in enumerate(thick)]
            # The upper end lies inside the trunk, and a round muscle covers it
            deeper = [(spots[0][0] * 0.35, *spots[0][1:]), *spots[1:-1]]
            limb = kit.tube(deeper, list(thick), flat, (1, 0, 0), 24, 48, smooth=False)
            rows.append((limb, chain(limb.points, spots, bones, 0.4 * leg)))
            a, b = (np.array(p) for p in (spots[1:3] if len(names) == 5 else spots[:2]))
            muscle = kit.ball((0.86 * wide * s, *((a + b) / 2)[1:]), (0.3 * wide, 0.3 * deep, 0.4 * deep), 2, 24, 32)
            rows.append((muscle, chain(muscle.points, spots, bones, 0.1 * deep)))
            ball, tip = spots[-2], spots[-1]
            foot = kit.ball((ball[0] + 0.02 * s * leg, (ball[1] + tip[1]) / 2 + 0.12 * leg, 0.42 * leg), (0.62 * leg, 0.85 * leg, 0.42 * leg), 2.4, 18, 28)
            rows.append((foot, [{bones[-1]: 1.0}] * len(foot.points)))
    return rows


def flattened(rows, limit=4):
    out = []
    for row in rows:
        top = sorted(((w, b) for b, w in row.items() if w > 0.004), reverse=True)[:limit]
        total = sum(w for w, _ in top)
        out.append({b: w / total for w, b in top})
    return out


def opposite(bone):
    return "right" + bone[4:] if bone.startswith("left") else "left" + bone[5:] if bone.startswith("right") else bone


def skin(data):
    """All pieces melted into one closed skin, with weights from the pieces around each point."""
    rows, m = pieces(data), data["measures"]
    long = max(m["back"], m["rump"] - m["chest"])
    whole = kit.melt([s for s, _ in rows], long / FINE, 3)
    # One half and its mirror image, so that both sides are alike
    mesh = bpy.data.meshes.new("half")
    mesh.from_pydata([tuple(p) for p in whole.points], [], whole.faces)
    import bmesh

    work = bmesh.new()
    work.from_mesh(mesh)
    bmesh.ops.symmetrize(work, input=[*work.verts, *work.edges, *work.faces], direction="X", dist=1e-5 * long)
    bmesh.ops.recalc_face_normals(work, faces=work.faces)
    work.to_mesh(mesh)
    work.free()
    points = np.array([tuple(v.co) for v in mesh.vertices])
    points[:, 2] -= points[:, 2].min()
    faces = [tuple(f.vertices) for f in mesh.polygons]
    bpy.data.meshes.remove(mesh)

    source = np.concatenate([s.points for s, _ in rows])
    table = [w for _, ws in rows for w in ws]
    tree = KDTree(len(source))
    for i, p in enumerate(source):
        tree.insert(p, i)
    tree.balance()
    weights = []
    for p in points:
        row, side = {}, "left" if p[0] > 0.02 * long else "right" if p[0] < -0.02 * long else None
        for _, i, away in tree.find_n(p, 10):
            for bone, w in table[i].items():
                if side and bone.startswith(opposite(side + "x")[:-1]):
                    continue
                row[bone] = row.get(bone, 0) + w / (away + 0.01 * long) ** 2
        total = sum(row.values()) or 1
        weights.append({b: w / total for b, w in row.items()} or {"hips": 1.0})
    near = [set() for _ in points]
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            near[a].add(b)
            near[b].add(a)
    paws = {b for pair in PAWS.values() for b in pair}
    for _ in range(4):  # Soft changes on the trunk, but paws stay whole
        new = []
        for i, row in enumerate(weights):
            if sum(w for b, w in row.items() if b in paws) > 0.5:
                new.append(row)
                continue
            mixed = {b: 0.5 * w for b, w in row.items()}
            for j in near[i]:
                for b, w in weights[j].items():
                    mixed[b] = mixed.get(b, 0) + 0.5 * w / len(near[i])
            new.append(mixed)
        weights = new
    return points, faces, flattened(weights)


def build(data, target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 30
    points, faces, weights = skin(data)
    tree, spots = BVHTree.FromPolygons([Vector(p) for p in points], faces), {}
    far = 3 * data["parameters"]["height"]
    for name, spec in data["mounts"].items():
        out = Vector(spec["out"]).normalized()
        spot, _, _, _ = tree.ray_cast(Vector(spec["start"]) + out * far, -out)
        if spot is None:
            raise RuntimeError(f"No surface for mount {name}")
        spots[name] = dict(bone=spec["bone"], location=tuple(spot), normal=tuple(out))
    uv = [[(points[v][1], points[v][2]) for v in f] for f in faces]
    rig, body = place(
        data | dict(points=[tuple(map(float, p)) for p in points], faces=faces, uv=uv, weights=weights, mounts=spots,
                    materials=("Body_Skin",), material=[0] * len(faces))
    )  # fmt: skip
    # The tail or the ears may be higher than the head, so the measures that others need are written down.
    rig["studio_head"], rig["studio_crown"] = data["measures"]["size"], data["parameters"]["height"]
    bpy.ops.wm.save_as_mainfile(filepath=target, compress=True, check_existing=False)
    owner = [max(row, key=row.get) for row in weights]
    layout = measures.layout([tuple(p) for p in points], owner, {n: s["location"] for n, s in spots.items()}, data["measures"]["size"])
    return dict(vertices=len(points), faces=len(faces), layout=layout)


def main():
    _, source, target, report = sys.argv[sys.argv.index("--") + 1 :]
    with open(source, encoding="utf-8") as stream:
        result = build(json.load(stream), target)
    with open(report, "w", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == "__main__":
    main()
