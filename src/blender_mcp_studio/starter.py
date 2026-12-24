"""Starter characters: choose a base body, then apply motions. Packs are installed by a person.

Every result is a new .blend in the characters folder. Nothing is overwritten or downloaded.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import time
import zipfile

from . import adjust as adjusting
from . import background, body, body_cli, core, face, plugins, quadruped

DATA = json.loads(Path(__file__).with_name("starter.json").read_text(encoding="utf-8"))
WORKER = Path(__file__).with_name("_blender_motion.py").resolve()
PLUGIN_WORKER = Path(__file__).with_name("_blender_plugins.py").resolve()
# Set from the starter set itself, to catch obvious faults. Not a rating of the animation.
BODIES = {k: v["note"] for k, v in DATA["bodies"].items()} | quadruped.STANDARD["notes"]
MOTIONS = tuple(dict.fromkeys([*DATA["motions"], *quadruped.MOTIONS, *DATA["faceMotions"]]))
LIMITS = dict(lowest=-0.01, loopGap=0.02, travel=0.005, crossingFaces=0.005, opened=40)


def packs_root():
    return core.location("STUDIO_PACKS", "packs")


def characters_root():
    return core.location("STUDIO_CHARACTERS", "characters")


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def installed():
    return {
        name: all((packs_root() / name / f).is_file() for f in (*pack["files"], "LICENSE.txt"))
        for name, pack in DATA["packs"].items()
    }


def install(archive):
    """Unpack the listed files of one known archive. Its SHA-256 must match the catalog."""
    archive = Path(archive)
    digest = _digest(archive)
    name = next((n for n, p in DATA["packs"].items() if p["sha256"] == digest), None)
    if not name:
        raise ValueError(f"Unknown or changed archive, SHA-256 {digest}")
    pack, target = DATA["packs"][name], packs_root() / name
    if target.exists():
        if installed()[name]:
            return dict(pack=name, folder=str(target), installed=False)
        raise ValueError(f"{target} is incomplete. Move it away and install again")
    packs_root().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=packs_root(), prefix=".new-") as tmp:
        work = Path(tmp) / name
        work.mkdir()
        with zipfile.ZipFile(archive) as source:
            rows = {pack["folder"] + f: f for f in pack["files"]}
            for member, file in (rows | {pack["notice"]: "LICENSE.txt"}).items():
                with source.open(member) as data, (work / file).open("xb") as out:
                    shutil.copyfileobj(data, out)
        for path in work.glob("*.gltf"):
            _repair(path)
        work.rename(target)
    return dict(pack=name, folder=str(target), installed=True)


def _repair(path):
    """The free pack refers to some textures as X_png.png but ships them as X.png."""
    data = json.loads(path.read_text(encoding="utf-8"))
    for image in data.get("images", []):
        uri = image.get("uri", "")
        fixed = uri.replace("_png.png", ".png")
        if not (path.parent / uri).is_file() and (path.parent / fixed).is_file():
            image["uri"] = fixed
    path.write_text(json.dumps(data), encoding="utf-8")


def _source(pack, file):
    if not installed()[pack]:
        info = DATA["packs"][pack]
        raise ValueError(
            f"Pack not installed: {info['title']}. A person can download the free version from "
            f"{info['url']} and run: {core.command('studio-starter')} install ARCHIVE.zip"
        )
    return _whole(pack) / file


def _whole(pack):
    folder = packs_root() / pack
    for name in DATA["packs"][pack]["files"]:
        core.fetched(folder / name)
    return folder


def _character(name, *, new):
    if not isinstance(name, str) or not re.fullmatch(r"\w[\w \-]{0,79}", name):
        raise ValueError("Use a plain character name: letters, digits, spaces, _ or -")
    path = characters_root().absolute() / f"{name}.blend"
    if new and path.exists():
        raise ValueError(f"Character {name} already exists. Choose another name")
    if not new and (path.is_symlink() or not path.is_file()):
        raise ValueError(f"No character named {name}. Create it with choose_body")
    return path if new else core.fetched(path)


def bones(rig):
    """Pack bone names to standard names. The catalog lists the left side only."""
    out = {}
    for old, new in DATA["rigs"][rig].items():
        out[old] = new
        if new.startswith("left"):
            out[old[:-1] + "r"] = body.flip(new)
    return out


def mounts(rig):
    """The catalog lists the left side only. Mirroring turns X around."""
    out = []
    for row in body.mirrored(DATA["mounts"][rig], "name", "bone", "from"):
        if row["name"].startswith("right"):
            row = row | {k: [-row[k][0], *row[k][1:]] for k in ("offset", "direction")}
        out.append(row)
    return out


def _run(mode, request, target, *, blend=None, binary=None, timeout=300, worker=WORKER, replace=False, accept=None, extra=None):
    """Run one fixed worker on a copy, then publish the file it made, unless accept raises.

    Without a target the worker only reads. extra names a second file of the worker and takes its data.
    """
    with tempfile.TemporaryDirectory(prefix="studio-starter-") as tmp:
        work = Path(tmp).resolve()
        source, made, report = (work / n for n in ("request.json", "made.blend", "out.json"))
        source.write_text(json.dumps(request), encoding="utf-8")
        args = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode"]
        if blend:
            if blend.stat().st_size > background.MAX_INPUT:
                raise ValueError("Character file exceeds the size limit")
            shutil.copyfile(blend, work / "input.blend")
            args.append(str(work / "input.blend"))
        args += ["--python-exit-code", "7", "--python", str(worker)]
        args += ["--", mode, str(source), str(made), str(report)]
        background._run(binary, args, work, lambda: True, time.monotonic() + timeout)
        result = json.loads(report.read_text(encoding="utf-8"))
        if extra and (work / extra[0]).is_file():
            extra[1]["data"] = (work / extra[0]).read_bytes()
        if "missing" in result or not target:
            return result
        if accept:
            accept(result)
        target.parent.mkdir(parents=True, exist_ok=True)
        with made.open("rb") as stream, target.open("wb" if replace else "xb") as out:
            shutil.copyfileobj(stream, out)
        return result


def choose_body(kind, name, parameters=None, colors=None, visible=True, *, binary=None):
    if kind not in BODIES:
        raise ValueError(f"Unknown body {kind}. Choose from {', '.join(BODIES)}")
    info, target = DATA["bodies"].get(kind), _character(name, new=True)
    if kind in quadruped.KINDS:
        result = quadruped.build(target, kind, parameters, colors, visible=visible, binary=binary)
    elif kind == "chibi":
        made = body_cli.build(target, parameters, colors, visible=visible, binary=binary)
        result = dict(height=made["parameters"]["height"], standard=made["standard"])
        result |= {k: made[k] for k in ("parameters", "vertices", "faces", "bones", "mounts", "colors", "layout")}
    else:
        if parameters or colors:
            raise ValueError("Only the chibi body has parameters and colors")
        pack = DATA["packs"][info["pack"]]
        standard = f"{info['pack']}/{kind}@{pack['sha256'][:12]}"
        request = dict(
            file=str(_source(info["pack"], info["file"])),
            bones=bones(info["rig"]),
            mounts=mounts(info["rig"]),
            standard=standard,
            visible=visible,
        )
        result = _run("body", request, target, binary=binary) | dict(
            standard=standard,
            source={k: pack[k] for k in ("title", "author", "url", "license")},
        )
    able = dict(
        capabilities=plugins.DATA["bodies"][kind],
        plugins=[p for p in plugins.DATA["plugins"] if not plugins.refusal(p, kind)],
    )
    return dict(character=name, file=str(target), body=kind, visible=visible, note=BODIES[kind]) | able | result


def list_plugins(character=None, *, binary=None):
    """All plugins, and for one character what it has and what can still be added."""
    result = plugins.overview()
    if character is None:
        return result
    path = _character(character, new=False)
    state = _run("read", dict(names=plugins.NAMES), None, blend=path, binary=binary, worker=PLUGIN_WORKER)
    able = plugins.DATA["bodies"][state["body"]] + [
        c for uid in state["installed"] for c in plugins.provides()[uid]
    ]
    return result | dict(
        character=dict(name=character, **state, capabilities=able)
        | dict(
            canInstall=[
                uid for uid in plugins.DATA["plugins"]
                if uid not in state["installed"] and not plugins.refusal(uid, state["body"])
            ]
        )
    )  # fmt: skip


def install_plugin(character, plugin, save_as, options=None, *, binary=None):
    """Install a plugin with its dependencies on a copy. A failed check leaves nothing behind."""
    request = plugins.request(plugin, options)
    path, target = _character(character, new=False), _character(save_as, new=True)

    def accept(made):
        if "problem" in made:
            raise ValueError(f"{made['problem']}. Nothing was written")
        faults = plugins.judge(made["checks"])
        if faults:
            detail = "; ".join(f"{f['plugin']}: {f['detail']} ({f['fix']})" for f in faults)
            raise ValueError(f"The plugin did not pass its checks, nothing was written. {detail}")

    result = _run(
        "install", request, target, blend=path, binary=binary, worker=PLUGIN_WORKER, accept=accept
    )
    if "missing" in result:
        kind = result["missing"]["body"]
        why = next(r for n in plugins.order(plugin) if (r := plugins.refusal(n, kind)))
        raise ValueError(f"{why}. Continue without it and tell the user. Nothing was written")
    near = result.pop("faceParts")
    if not result["sway"]:
        result.pop("sway")
    warnings = []
    if near and "expression" in result["added"]:
        warnings.append(f"The face already has parts: {', '.join(near)}. If they are facial features they overlap with the plugin, so check the preview")
    result.pop("checks")
    checked = [c for uid in result["added"] for c in plugins.DATA["plugins"][uid]["checks"].values()]
    return dict(character=save_as, file=str(target)) | result | dict(checked=checked, warnings=warnings)


def list_motions():
    """Every ready motion with what it is for, and whether its packs are installed on this computer."""
    ready, rows = installed(), []
    for name, clips in DATA["motions"].items():
        info, packs = DATA["motionInfo"][name], sorted({c[0] for c in clips.values()})
        row = dict(motion=name, plays="body", loop=info["loop"], use=info["use"], needs=DATA["needs"][name], bodies=bodies(name))
        if "holds" in info:
            row["holds"] = info["holds"]
        lacking = [DATA["packs"][p]["url"] for p in packs if not ready[p]]
        rows.append(row | dict(installed=not lacking) | (dict(missingPacks=lacking) if lacking else {}))
    for name, spec in DATA["faceMotions"].items():
        use = f"Holds the expression {spec['hold']}" if spec["hold"] else "Blinks now and then"
        rows.append(dict(motion=name, plays="face", loop=True, use=use, needs=DATA["needs"][name], bodies=bodies(name), installed=True))
    for name, info in quadruped.MOTIONS.items():
        rows.append(dict(motion=name, plays="body", loop=info["loop"], use=info["use"], needs=["bodyMotion"], bodies=list(quadruped.KINDS), installed=True))
    return dict(bodies=list(BODIES), motions=rows)


def bodies(motion):
    """The bodies that have a clip for this motion. Arms of the chibi body are too short for some."""
    return [b for b, info in DATA["bodies"].items() if motion in DATA["faceMotions"] or info["rig"] in DATA["motions"][motion]]


def able(kind):
    """Every motion that a body can play."""
    if kind in quadruped.KINDS:
        return list(quadruped.MOTIONS)
    return [m for m in (*DATA["motions"], *DATA["faceMotions"]) if kind in bodies(m)]


def _clips(rig, motions):
    rows = []
    for name in motions:
        if rig not in DATA["motions"][name]:  # The worker knows the body and refuses it there
            continue
        pack, file, clip = DATA["motions"][name][rig]
        info = DATA["packs"][pack]
        rows.append(
            dict(
                name=name,
                clip=clip,
                bones=bones(DATA["sources"][pack]),
                loop=DATA["motionInfo"][name]["loop"],
                crossing=DATA["motionInfo"][name].get("crossing"),
                relaxed=DATA["motionInfo"][name].get("relaxed", False),
                holds="holds" in DATA["motionInfo"][name],
                pack=pack,
                file=str(_whole(pack) / file) if installed()[pack] else None,
                source={k: info[k] for k in ("title", "author", "url", "license")}
                | dict(clip=clip),
            )
        )
    return rows


def handled(rows, most=3):
    """Words for hands that pass through visible parts, worst first: row, detail and fix."""
    out = []
    for row in rows[:most]:
        side = "left" if row["hand"].startswith("left") else "right"
        if row["sleeve"]:
            detail = f"The {side} hand comes out through the side of {row['part']}, worst in frame {row['frame']}"
            fix = "Make the opening of the sleeve wider or end it earlier, so that it does not cover the hand"
        else:
            detail = f"The {side} hand passes through {row['part']}, worst in frame {row['frame']}"
            fix = f"Look at it with preview_motion and focus {row['hand']}. If it is noticeable, move the arm with adjust of apply_motion, such as armsOut, or make {row['part']} slimmer and apply the motion again"
        out.append((row, detail, fix))
    return out


def judge(row, info={}):
    """Name what a person or the client should look at. info is what the catalog expects of the motion."""
    found = []
    if row["travel"] < LIMITS["travel"]:
        found.append("The clip barely moves the body")
    if row["lowest"] < LIMITS["lowest"]:
        found.append("Feet sink into the floor")
    if row.get("unreached", 0) > 0.01:
        found.append("The legs are too short for this motion, so paws do not reach their place. See preview_motion")
    if row.get("loop", True) and row["loopGap"] > LIMITS["loopGap"]:
        found.append("First and last frame differ, so the loop will jump")
    if info and info.get("air", False) not in (None, bool(row["airborne"])):
        found.append(
            f"The body leaves the floor in frames {row['airborne']}, which this motion should not"
            if row["airborne"] else "The body never leaves the floor, which this motion should"
        )
    if any(v > LIMITS["opened"] for k, v in row.get("opened", {}).items() if k.endswith("Arm")):
        found.append(
            "An arm was opened far to keep clear of the hair, which can weaken or hide the gesture. See "
            "preview_motion. Shorter or slimmer side hair, then apply_motion again, brings it back"
        )
    found += [f"{detail}. {fix}" for _, detail, fix in handled(row.get("hands", []))]
    if row["crossingFaces"] > (info.get("crossing") or LIMITS["crossingFaces"]):
        where = ", ".join(row["crossingBones"][:3])
        found.append(f"Body parts pass through each other near frame {row['crossingFrame']}: {where}")
    return found


def _face(name):
    spec = DATA["faceMotions"][name]
    return spec | dict(close=face.EXPRESSIONS[spec["hold"]]["close"][0] if spec["hold"] else 0)


def apply_motion(character, motions, save_as, adjust=None, *, binary=None):
    motions = [motions] if isinstance(motions, str) else list(motions)
    known = MOTIONS
    if not motions or len(set(motions)) != len(motions) or set(motions) - set(known):
        raise ValueError(f"Choose one or more different motions from {', '.join(known)}")
    adjust = {m: adjusting.filled(w) for m, w in (adjust or {}).items()}
    if odd := [m for m in adjust if m not in motions or m not in DATA["motions"]]:
        raise ValueError(f"Only body motions in this call can be adjusted, not {', '.join(odd)}")
    path, target = _character(character, new=False), _character(save_as, new=True)
    moves = [m for m in motions if m in DATA["motions"]]
    # The worker reads from the file which body and plugins it holds, then takes the matching clips.
    request = dict(
        rigs={rig: _clips(rig, moves) for rig in ("quaternius", "studio")},
        face={m: _face(m) for m in motions if m in DATA["faceMotions"]},
        faces={m: _face(m) for m in DATA["faceMotions"]},
        needs={m: DATA["needs"].get(m, ["bodyMotion"]) for m in motions},
        adjust={m: w for m, w in adjust.items() if w},
        animal=quadruped.MOTIONS,
        people=[*DATA["motions"], *DATA["faceMotions"]],
        names=plugins.NAMES,
        bodies=plugins.DATA["bodies"],
        provides=plugins.provides(),
    )
    result = _run("motion", request, target, blend=path, binary=binary)
    lacks = result.get("missing", {})
    if "motions" in lacks:
        raise ValueError(f"The {lacks['body']} body cannot play {', '.join(lacks['motions'])}. It has {', '.join(able(lacks['body']))}. Nothing was written")
    if "adjust" in lacks:
        raise ValueError(f"Motions of the {lacks['body']} body are calculated and cannot be adjusted yet. Nothing was written")
    if "capabilities" in lacks:
        raise ValueError(plugins.advise(character, lacks["capabilities"], lacks["body"]))
    if lacks:
        _source(lacks["pack"], "")
    rows = []
    for name in motions:
        row = result["motions"][name]
        if row.pop("face", False):
            rows.append(dict(motion=name, plays="face", **row, warnings=[]))
        elif "pack" not in row:
            rows.append(dict(motion=name, plays="body", source="Made by Studio for this skeleton", **row, warnings=judge(row, quadruped.MOTIONS[name])))
        else:
            title = DATA["packs"][row.pop("pack")]["title"]
            rows.append(dict(motion=name, plays="body", source=title, **row, warnings=judge(row, DATA["motionInfo"][name])))
    return dict(character=save_as, file=str(target), active=result["active"], motions=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Show packs, bodies and motions")
    cmd = sub.add_parser("install", help="Unpack a downloaded free archive")
    cmd.add_argument("archive", type=Path)
    cmd = sub.add_parser("body")
    cmd.add_argument("body", choices=BODIES)
    cmd.add_argument("name")
    cmd = sub.add_parser("plugins", help="Show character plugins, and what one character has")
    cmd.add_argument("character", nargs="?")
    cmd = sub.add_parser("plugin", help="Install a character plugin on a copy")
    cmd.add_argument("character")
    cmd.add_argument("plugin", choices=plugins.DATA["plugins"])
    cmd.add_argument("save_as")
    cmd = sub.add_parser("motion")
    cmd.add_argument("character")
    cmd.add_argument("save_as")
    cmd.add_argument("motions", nargs="+", metavar="MOTION", help=", ".join(MOTIONS))
    args = parser.parse_args()
    try:
        if args.command == "list":
            result = dict(
                packs={
                    n: {k: p[k] for k in ("title", "author", "url", "license")} | dict(installed=ok)
                    for (n, p), ok in zip(DATA["packs"].items(), installed().values())
                },
                bodies=BODIES,
                motions=list(MOTIONS),
                characters=str(characters_root()),
            )
        elif args.command == "install":
            result = install(args.archive)
        elif args.command == "body":
            result = choose_body(args.body, args.name)
        elif args.command == "plugins":
            result = list_plugins(args.character)
        elif args.command == "plugin":
            result = install_plugin(args.character, args.plugin, args.save_as)
        else:
            result = apply_motion(args.character, args.motions, args.save_as)
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile) as e:
        parser.error(str(e))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
