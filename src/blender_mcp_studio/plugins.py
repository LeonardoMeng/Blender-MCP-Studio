"""Character plugins: what a base body lacks and what can be added to it. No Blender needed here.

plugins.json describes each plugin. The code behind it is registered here and in the worker, so a
manifest alone can never run anything.
"""

import json
from pathlib import Path
import re

from . import face, outfit

DATA = json.loads(Path(__file__).with_name("plugins.json").read_text(encoding="utf-8"))
# Data for the worker, the names it must find on the character, and the limits of its checks.
BUILD = {"expression": lambda options: face.build(options["blushColor"] != "none"), "outfit": outfit.build, "sway": lambda options: {}}
NAMES = {"expression": list(face.EXPRESSIONS), "outfit": [], "sway": []}
# Lengths are in head heights. Set to catch obvious faults, not to rate looks.
LIMITS = dict(
    moved=0.02, shut=0.2, still=0.98, low=0.001, high=0.04, drift=0.002,
    through=0.02, bent=0.06, far=0.2, sunk=-0.02,
    shift=0.005, swing=0.003, seam=0.02, jump=0.5, burst=1.5,
)  # fmt: skip


def ready(uid):
    return DATA["plugins"][uid]["status"] == "available"


def provides():
    return {uid: row["provides"] for uid, row in DATA["plugins"].items()}


def bodies(uid):
    return {b for b, row in DATA["plugins"][uid]["bodies"].items() if row["supported"]}


def refusal(uid, body):
    """Why this plugin cannot go on this body, or None."""
    row = DATA["plugins"][uid]
    if body not in bodies(uid):
        reason = row["bodies"].get(body, {}).get("reason", "not adapted yet")
        return f"The {uid} plugin does not support the {body} body: {reason}"
    if not ready(uid):
        return f"The {uid} plugin is planned but not available yet"
    return None


def order(uid):
    """The plugin with everything it requires, dependencies first."""
    out, path = [], []

    def visit(name):
        if name in out:
            return
        if name in path:
            raise RuntimeError(f"Plugins require each other: {' > '.join([*path, name])}")
        if name not in DATA["plugins"]:
            raise RuntimeError(f"Unknown plugin {name} required by {path[-1]}")
        path.append(name)
        for other in DATA["plugins"][name]["requires"]:
            visit(other)
        out.append(path.pop())

    visit(uid)
    return out


def options(uid, values=None):
    known = DATA["plugins"][uid].get("options", {})
    values = values or {}
    if set(values) - set(known):
        raise ValueError(f"Unknown option. The {uid} plugin has: {', '.join(known) or 'none'}")
    for name, value in values.items():
        choices = known[name].get("choices")
        if choices:
            if value not in choices:
                raise ValueError(f"{name} must be one of: {', '.join(choices)}")
        elif known[name].get("text"):
            if not isinstance(value, str) or not 0 < len(value) <= 200:
                raise ValueError(f"{name} must be a short text")
        elif value == "none" and known[name].get("optional"):
            continue
        elif not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError(f"{name} must be a color like #3f6fa8")
    return {name: values.get(name, row["default"]) for name, row in known.items()}


def request(uid, values=None):
    """Everything the worker needs. Raises when the plugin cannot be installed on any body."""
    if uid not in DATA["plugins"]:
        raise ValueError(f"Unknown plugin {uid}. Choose from {', '.join(DATA['plugins'])}")
    names = order(uid)
    waiting = [n for n in names if not ready(n)]
    if waiting:
        raise ValueError(f"Not available yet: {', '.join(waiting)}. Tell the user, do not imitate it")
    chosen = options(uid, values)
    picked = {n: chosen if n == uid else options(n) for n in names}
    return dict(
        names=NAMES,
        bodies=sorted(set.intersection(*(bodies(n) for n in names))),
        plugins=[
            dict(
                id=n,
                version=DATA["plugins"][n]["version"],
                asked=n == uid,
                options=picked[n],
                data=BUILD[n](picked[n]),
            )
            for n in names
        ],
    )


def advise(character, lacking, body):
    """Say which plugin a character needs. lacking maps each motion to missing capabilities."""
    lines = []
    for motion, missing in lacking.items():
        for capability in missing:
            uid = next((u for u, caps in provides().items() if capability in caps), None)
            line = f"{motion} needs {capability}, which {character} does not have. "
            stop = next((r for n in order(uid) if (r := refusal(n, body))), None) if uid else None
            if not uid:
                line += "No plugin provides it."
            elif stop:
                line += f"{stop}. Leave out {motion} and tell the user."
            else:
                line += (
                    f"Install it first: install_character_plugin(character={character!r}, "
                    f"plugin={uid!r}, save_as=...), then use the new character."
                )
            lines.append(line)
    return "\n".join([*dict.fromkeys(lines), "Nothing was written."])


def _expression(facts):
    found = []

    def bad(check, detail):
        found.append(dict(check=check, detail=detail))

    if not facts["face"] or facts["missing"]:
        bad("installed", "Missing " + ("the face mesh" if not facts["face"] else "expressions: " + ", ".join(facts["missing"])))
        return found
    for name, row in {"neutral": dict(gap=facts["gap"]), **facts["keys"]}.items():
        if row["gap"][0] < LIMITS["low"]:
            bad("surface", f"{name}: sinks into the head surface in one place")
        if row["gap"][1] > LIMITS["high"]:
            bad("surface", f"{name}: stands {row['gap'][1]:.2f} head heights off the head surface in one place")
    for name, row in facts["keys"].items():
        if row["moved"] < LIMITS["moved"]:
            bad("effect", f"{name}: the face hardly changes")
    for name, sides in (("blink", ("left", "right")), ("blinkLeft", ("left",)), ("blinkRight", ("right",))):
        for side, size in facts["keys"][name]["eyes"].items():
            if side in sides and size > LIMITS["shut"]:
                bad("effect", f"{name}: the {side} eye does not close")
            if side not in sides and size < LIMITS["still"]:
                bad("sides", f"{name}: affects the other eye")
    if facts["drift"] > LIMITS["drift"]:
        bad("follow", "The face does not follow the head")
    return found


def _outfit(facts):
    if facts["missing"] or facts["loose"]:
        gone = "Missing garments: " + ", ".join(facts["missing"]) if facts["missing"] else ""
        free = "Garments not bound to the skeleton: " + ", ".join(facts["loose"]) if facts["loose"] else ""
        return [dict(check="installed", detail="; ".join(x for x in (gone, free) if x))]
    found = []
    for name, poses in facts["pieces"].items():
        for pose, row in poses.items():
            where = "at rest" if pose == "rest" else f"in test pose {pose}"
            if row.get("through", 0) > LIMITS["through" if pose == "rest" else "bent"]:
                found.append(dict(check="cover", detail=f"{name}: {row['through']:.0%} of the skin pokes through {where}"))
            if row.get("far", 0) > LIMITS["far"]:
                found.append(dict(check="follow", detail=f"{name}: does not follow the body {where}"))
        if poses["rest"]["lowest"] < LIMITS["sunk"]:
            found.append(dict(check="floor", detail=f"{name}: below the floor"))
    return found


def _sway(facts):
    if not facts["stored"] or facts["missing"] or facts["loose"]:
        gone = f"Missing {len(facts['missing'])} sway bones" if facts["missing"] else ""
        free = "Not bound to the skeleton: " + ", ".join(facts["loose"]) if facts["loose"] else ""
        return [dict(check="installed", detail="; ".join(x for x in (gone, free) if x) or "No sway data")]
    found = []
    if facts["shift"] > LIMITS["shift"]:
        found.append(dict(check="rest", detail=f"The rest shape moved by {facts['shift']:.2f} head heights"))
    for name, row in facts["motions"].items():
        if row["swing"] < LIMITS["swing"]:
            found.append(dict(check="swing", detail=f"No swing in motion {name}"))
        if row["seam"] > LIMITS["seam"]:
            found.append(dict(check="swing", detail=f"Start and end of motion {name} differ by {row['seam']:.2f} head heights"))
        # An attack, a jump or a fall throws hair and cloth around much faster than a loop does.
        if row["jump"] > LIMITS["burst" if row.get("once") else "jump"]:
            found.append(dict(check="swing", detail=f"In motion {name}, {row['jumps']} jumps by {row['jump']:.0%} of its own length within one frame", fix="Install sway again with amount set to little, or shorten this part"))
    return found


JUDGES = {"expression": _expression, "outfit": _outfit, "sway": _sway}


def judge(measured):
    """Problems per installed plugin, each naming the check from the manifest that failed."""
    found = []
    for uid, facts in measured.items():
        if uid not in JUDGES or facts is None:
            found.append(dict(plugin=uid, check="installed", detail="This version does not know this plugin", fix="Upgrade Studio"))
            continue
        for row in JUDGES[uid](facts):
            found.append(dict(plugin=uid, fix="Install it again with install_character_plugin") | row)
    return found


def overview():
    """What the client reads to decide which plugins a request needs."""
    keep = ("title", "status", "provides", "requires", "useWhen", "skipWhen", "adds", "motions", "options")
    return dict(
        capabilities=DATA["capabilities"],
        bodies=DATA["bodies"],
        plugins=[
            dict(id=uid)
            | {k: row[k] for k in keep if k in row}
            | dict(
                bodies=sorted(bodies(uid)),
                notFor={b: r["reason"] for b, r in row["bodies"].items() if "reason" in r},
                checks=list(row.get("checks", {}).values()),
            )
            for uid, row in DATA["plugins"].items()
        ],
    )
