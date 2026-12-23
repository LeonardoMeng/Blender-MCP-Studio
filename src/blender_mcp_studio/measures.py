"""Where things are on a character, in head heights. Shared by the package and the workers, no Blender.

X is the character's left, Y points behind it and Z is the height above the floor.
"""

REGIONS = {
    "head": ("head",),
    "neck": ("neck",),
    "torso": ("hips", "spine", "chest"),
    "leftArm": ("leftShoulder", "leftUpperArm", "leftLowerArm"),
    "leftHand": ("leftHand", "leftThumb", "leftIndex", "leftMiddle", "leftRing", "leftLittle"),
    "leftLeg": ("leftUpperLeg", "leftLowerLeg"),
    "leftFoot": ("leftFoot", "leftToes"),
}


def layout(points, owner, mounts, unit):
    """owner is the main bone of each point. The right side mirrors the left one."""
    floor = min(p[2] for p in points)

    def scaled(p):
        return [round(v / unit, 3) + 0.0 for v in (p[0], p[1], p[2] - floor)]

    found = {}
    for point, bone in zip(points, owner):
        name = next((n for n, starts in REGIONS.items() if bone.startswith(starts)), None)
        if name:
            found.setdefault(name, []).append(point)
    return dict(
        unit="head heights. X to the character's left, Y behind it, Z up from the floor, in the rest pose",
        partCoordinates="A part point is the wanted place minus the place of its mount",
        mounts={name: scaled(p) for name, p in sorted(mounts.items())},
        body={
            name: dict(
                low=scaled([min(p[i] for p in found[name]) for i in range(3)]),
                high=scaled([max(p[i] for p in found[name]) for i in range(3)]),
            )
            for name in REGIONS
            if name in found
        },
    )
