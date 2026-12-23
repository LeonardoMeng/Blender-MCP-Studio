"""Judge a measured character against the base body standard. No Blender needed here."""

import math

from . import body, quadruped
from .body import STANDARD, flip

LIMITS = STANDARD["limits"]
CHECKS = {
    "body": "Exactly one body mesh and skeleton found",
    "bones": "All bones present",
    "hierarchy": "Bone hierarchy is correct",
    "symmetry": "Skeleton is symmetric",
    "restPose": "T-pose at rest, facing and standing on the ground",
    "proportions": "Proportions within the allowed ranges",
    "mesh": "Mesh is closed, all quads and symmetric",
    "topology": "Topology matches the standard body",
    "uv": "UVs are valid",
    "weights": "Weights are complete and stay on their own side",
    "mounts": "All mounts present and on the surface",
    "deformation": "No severe deformation in the test poses",
}


# A four-legged body has its own shape at rest, and its skin is not the one of the standard body.
ANIMAL_CHECKS = ("body", "bones", "hierarchy", "symmetry", "weights", "mounts", "deformation")


def _spec(standard):
    """Bones, mounts, limits and test poses that a body has to match."""
    if quadruped.is_animal(standard):
        return dict(
            bones=[dict(name=n, parent=p) for n, p in quadruped.bones()],
            mounts=[dict(name=n, bone=b) for n, b in quadruped.MOUNTS.items()],
            limits=LIMITS | quadruped.STANDARD["limits"], poses=quadruped.STANDARD["poses"],
        )  # fmt: skip
    return dict(bones=body.bones(), mounts=body.mounts(), limits=LIMITS, poses=STANDARD["poses"])


def _angle(a, b):
    size = math.hypot(*a) * math.hypot(*b)
    if not size:
        return 180.0
    cos = sum(x * y for x, y in zip(a, b)) / size
    return math.degrees(math.acos(max(-1, min(1, cos))))


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def evaluate(data, *, base=True, checks=None, optional=()):
    """Return one row per check. base=False skips the two checks only our mesh can pass.

    For bodies from a pack, checks names the ones that apply, and optional names absent bones.
    """
    rows, form = {}, _spec(data.get("standard"))
    L = form["limits"]
    skipped = [n for n in CHECKS if checks and n not in checks]
    skipped += [] if base else ["topology", "mounts"]

    def report(name, problems):
        rows[name] = dict(
            check=name, title=CHECKS[name], passed=not problems, problems=problems
        )

    found, rigs = data.get("bodies", []), data.get("rigs", [])
    problems = []
    if len(found) != 1:
        problems.append(f"Found {len(found)} body meshes, expected 1")
    elif len(rigs) != 1:
        problems.append(f"The body is bound to {len(rigs)} skeletons, expected 1")
    report("body", problems)
    if len(found) != 1:
        return _result(data, rows, skipped)

    height = None
    if "size" in data:
        height = data["size"]["high"][2] - data["size"]["low"][2]
    bones = {b["name"]: b for b in data.get("bones", [])}
    spec = {b["name"]: b for b in form["bones"] if b["name"] not in ("root", *optional)}
    missing = [n for n in spec if n not in bones]
    report("bones", [f"Missing bone {n}" for n in missing])

    if len(rigs) == 1:
        problems = []
        for name, want in spec.items():
            if name not in bones or want["parent"] in (None, "root"):
                continue
            # VRM allows helper bones in between, so look for the nearest standard one.
            parent = bones[name]["parent"]
            while parent and parent not in spec:
                parent = bones[parent]["parent"]
            if parent != want["parent"]:
                problems.append(f"{name} has parent {parent}, expected {want['parent']}")
        report("hierarchy", problems)

    if height and bones:
        problems = []
        for name, bone in bones.items():
            other = bones.get(flip(name))
            if name not in spec:
                continue  # Hair, tails and skirts may bring their own bones, and may be lopsided
            if other is None or not name.startswith("left") and other is not bone:
                continue
            x, y, z = other["head"]
            gap = math.dist(bone["head"], (-x, y, z)) / height
            if gap > L["jointSymmetry"]:
                problems.append(f"{name} differs from the other side by {gap:.1%} of the body height")
        report("symmetry", problems)

        problems = []
        for side, x in (("left", 1), ("right", -1)):
            for part, axis in (
                ("UpperArm", (x, 0, 0)),
                ("LowerArm", (x, 0, 0)),
                ("Hand", (x, 0, 0)),
                ("UpperLeg", (0, 0, -1)),
                ("LowerLeg", (0, 0, -1)),
            ):
                bone = bones.get(side + part)
                if bone:
                    off = _angle(_sub(bone["tail"], bone["head"]), axis)
                    if off > L["axisDegrees"]:
                        problems.append(f"{side + part} is {off:.0f}° off the standard direction")
            toes = bones.get(side + "Toes")
            if toes and toes["tail"][1] >= toes["head"][1]:
                problems.append(f"{side}Toes does not point to -Y")
        ground = data["size"]["low"][2]
        if abs(ground) > L["ground"] * height:
            problems.append(f"Soles are at a height of {ground:.3f} m, expected 0")
        for scale in data["scales"]:
            if min(scale) <= 0 or max(scale) - min(scale) > 1e-4 * max(scale):
                problems.append("Object scale is not uniform and positive")
                break
        report("restPose", problems)
        report("proportions", _proportions(bones, data, height))

    mesh, problems = data["mesh"], []
    for key, text in (
        ("nonQuads", "faces that are not quads"),
        ("openEdges", "open edges"),
        ("badEdges", "overlapping edges or edges with opposing normals"),
        ("loose", "loose vertices"),
    ):
        if mesh[key]:
            problems.append(f"{mesh[key]} {text}")
    if height and data["meshAsymmetry"] > L["meshSymmetry"] * height:
        problems.append(f"Left and right differ by up to {data['meshAsymmetry'] / height:.1%} of the body height")
    report("mesh", problems)

    if base:
        same = (
            mesh["loops"] is not None
            and body.topology(mesh["loops"]) == body.build()["topology"]
        )
        report("topology", [] if same else ["Faces or vertex order differ from the standard body"])
    uv, problems = data.get("uv"), []
    if not uv:
        problems.append("No UVs")
    else:
        if uv["low"] < -1e-4 or uv["high"] > 1.0001:
            problems.append("UVs outside the range 0 to 1")
        if uv["flat"]:
            problems.append(f"{uv['flat']} faces have no UV area")
    report("uv", problems)
    if "weights" in data:
        problems = []
        for key, text in (
            ("unweighted", "have no weights"),
            ("notNormalized", "have weights that do not add up to 1"),
            ("crowded", f"are influenced by more than {L['maxInfluences']} bones"),
            ("wrongSide", "are influenced by bones of the other side"),
        ):
            if data["weights"][key]:
                problems.append(f"{data['weights'][key]} vertices {text}")
        report("weights", problems)
        if base:
            report("mounts", _mounts(data, height, form))
        report("deformation", _deformation(data, form))
    return _result(data, rows, skipped)


def _proportions(bones, data, height):
    problems = []

    def inside(label, value, low, high):
        if not low <= value <= high:
            problems.append(f"{label} is {value:.2f}, allowed {low:.2f} to {high:.2f}")

    ranges = STANDARD["parameters"]
    inside("Height", height, ranges["height"]["min"], ranges["height"]["max"])
    if "head" in bones and "leftUpperLeg" in bones:
        # The head joint sits 5% of the head height above the chin.
        top = data["size"]["high"][2]
        head = (top - bones["head"]["head"][2]) / 0.95
        inside("Head ratio", height / head, ranges["headRatio"]["min"] - 0.05, ranges["headRatio"]["max"] + 0.05)
        chin = height - head
        crotch = (bones["leftUpperLeg"]["head"][2] - data["size"]["low"][2]) / chin
        inside("Leg length ratio", crotch, ranges["legLength"]["min"] - 0.01, ranges["legLength"]["max"] + 0.04)
    if {"leftUpperArm", "leftLowerArm", "leftHand"} <= set(bones):
        upper = math.dist(bones["leftUpperArm"]["head"], bones["leftLowerArm"]["head"])
        lower = math.dist(bones["leftLowerArm"]["head"], bones["leftHand"]["head"])
        inside("Lower to upper arm ratio", lower / upper if upper else 0, 0.75, 1.15)
    if {"leftUpperLeg", "leftLowerLeg", "leftFoot"} <= set(bones):
        upper = math.dist(bones["leftUpperLeg"]["head"], bones["leftLowerLeg"]["head"])
        lower = math.dist(bones["leftLowerLeg"]["head"], bones["leftFoot"]["head"])
        inside("Lower to upper leg ratio", lower / upper if upper else 0, 0.7, 1.15)
    return problems


def _mounts(data, height, form):
    problems, found = [], {m["name"]: m for m in data["mounts"]}
    for want in form["mounts"]:
        have = found.get(want["name"])
        if not have:
            problems.append(f"Missing mount {want['name']}")
        elif have["bone"] != want["bone"]:
            problems.append(f"{want['name']} follows {have['bone']}, expected {want['bone']}")
        elif height and have["gap"] > form["limits"]["mountGap"] * height:
            problems.append(f"{want['name']} is {have['gap'] / height:.1%} of the body height off the surface")
    return problems


def _deformation(data, form):
    problems, L = [], form["limits"]
    for name in form["poses"]:
        row = data["poses"].get(name)
        if not row:
            problems.append(f"{name}: not measured")
            continue
        if row["missingBones"]:
            problems.append(f"{name}: missing {', '.join(row['missingBones'])}, the pose was incomplete")
        if not row["movedVertices"]:
            problems.append(f"{name}: the mesh does not follow the bones")
        if row["stretchP99"] > L["edgeStretch"]:
            problems.append(f"{name}: edges stretched to {row['stretchP99']:.1f} times their length")
        if row["collapsedFaces"] > L["collapsedFaces"]:
            problems.append(f"{name}: {row['collapsedFaces']:.1%} of the faces collapsed")
        if not L["volumeLow"] <= row["volume"] <= L["volumeHigh"]:
            problems.append(f"{name}: volume changed to {row['volume']:.0%} of the original")
        if row["crossingFaces"] > L["crossingFaces"]:
            problems.append(f"{name}: {row['crossingFaces']:.1%} of the faces pass through each other")
    return problems


def _result(data, rows, skipped):
    # A check that could not run is not a pass.
    for name, title in CHECKS.items():
        if name not in rows and name not in skipped:
            rows[name] = dict(
                check=name, title=title, passed=False, problems=["Could not be measured because an earlier check failed"]
            )
    ordered = [rows[name] for name in CHECKS if name in rows and name not in skipped]
    return dict(
        standard=f"{STANDARD['id']}@{STANDARD['version']}",
        claimed=data.get("standard"),
        passed=all(r["passed"] for r in ordered),
        checks=ordered,
        skipped=skipped,
        poses=data.get("poses", {}),
    )
