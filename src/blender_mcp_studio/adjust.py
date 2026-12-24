# SPDX-License-Identifier: MIT
"""What a client may change about a ready motion. The work is done by _blender_adjust.py."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Factor = Annotated[float, Field(ge=0, le=2)]
Limit = Annotated[float, Field(ge=0, le=180)]


class Arm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    armsOut: float | None = Field(None, ge=-90, le=90, description="Degrees to move the whole arm away from the body, below 0 towards it")
    armsForward: float | None = Field(None, ge=-90, le=90, description="Degrees to move the whole arm forward, below 0 back")
    armSwing: Factor | None = Field(None, description="Factor for how far the upper arm moves around its mean. 0 holds it still")
    elbowBend: Factor | None = Field(None, description="Factor for the bend of the elbow. 0 is a straight arm")
    wristBend: Limit | None = Field(None, description="Most degrees that the hand may bend against the forearm")
    wristTwist: Limit | None = Field(None, description="Most degrees that the hand may roll around the forearm")
    fingerBend: Factor | None = Field(None, description="Factor for the bend of the fingers. 0 is a flat hand")


class Adjust(Arm):
    left: Arm | None = Field(None, description="Only for the left arm of the character, in place of the values for both")
    right: Arm | None = Field(None, description="Only for the right arm of the character")
    lean: float = Field(0, ge=-45, le=45, description="Degrees to lean the trunk forward, below 0 back")
    chestTwist: float = Field(0, ge=-45, le=45, description="Degrees that the chest turns along with the arms when they swing furthest. Keeps the arms out of the back, and looks livelier")
    shoulderFollow: float | None = Field(None, ge=0, le=1, description="Share of the swing of the arm that the shoulder rolls along with, in place of its own movement. 0 holds it still. For armor or wings bound to leftShoulder and rightShoulder, so that they give way to the arm")
    kneeBend: Annotated[float, Field(ge=30, le=180)] | None = Field(None, description="Most degrees that a knee may bend while its foot is in the air")
    stride: float = Field(1, ge=0.3, le=1.5, description="Factor for how far the feet move forward and back")
    bounce: float = Field(1, ge=0, le=2, description="Factor for how deep the hips sink below their highest point. Below 1 crouches less on every step, which also leaves room for kneeBend")
    speed: float = Field(1, ge=0.25, le=3, description="Factor for the tempo. Below 1 is slower and looks heavier")


PLAIN = dict(armsOut=0, armsForward=0, armSwing=1, elbowBend=1, wristBend=None, wristTwist=None, fingerBend=1)


def filled(wish):
    """All values for the worker, or None if nothing changes."""
    wish = Adjust.model_validate(wish)
    given = wish.model_dump(exclude_none=True, exclude_defaults=True)
    if not any(v != {} for v in given.values()):
        return None
    both = PLAIN | {k: v for k, v in given.items() if k in PLAIN}
    whole = {k: getattr(wish, k) for k in ("lean", "chestTwist", "shoulderFollow", "kneeBend", "stride", "bounce", "speed")}
    return both | whole | {s: given.get(s, {}) for s in ("left", "right")}
