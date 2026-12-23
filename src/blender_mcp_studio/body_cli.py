"""Local commands to build the standard chibi body and to check characters against it."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from . import background, body, body_check, measures

WORKER = Path(__file__).with_name("_blender_body.py").resolve()


def _blender(mode, request, target, work, *, blend=None, binary=None, timeout=120):
    source = work / "request.json"
    source.write_text(json.dumps(request), encoding="utf-8")
    args = ["--background", "--factory-startup", "--disable-autoexec", "--offline-mode"]
    args += [str(blend)] if blend else []
    args += ["--python-exit-code", "7", "--python", str(WORKER)]
    args += ["--", mode, str(source), str(target)]
    background._run(binary, args, work, lambda: True, time.monotonic() + timeout)


def build(target, values=None, colors=None, *, visible=True, binary=None):
    """Write a new .blend. An existing file is never replaced."""
    target = Path(target).absolute()
    if target.suffix.lower() != ".blend":
        raise ValueError("Expected a .blend output path")
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    data = body.build(values, colors) | dict(visible=visible)
    with tempfile.TemporaryDirectory(prefix="studio-body-") as tmp:
        work = Path(tmp).resolve()
        _blender("build", data, work / "body.blend", work, binary=binary)
        target.parent.mkdir(parents=True, exist_ok=True)
        with (work / "body.blend").open("rb") as made, target.open("xb") as out:
            shutil.copyfileobj(made, out)
    return dict(
        file=str(target),
        standard=data["standard"],
        parameters=data["parameters"],
        vertices=len(data["points"]),
        faces=len(data["faces"]),
        bones=len(data["bones"]),
        colors=data["colors"],
        mounts=sorted(data["mounts"]),
        layout=measures.layout(
            data["points"],
            [max(row, key=row.get) for row in data["weights"]],
            {n: m["location"] for n, m in data["mounts"].items()},
            data["parameters"]["height"] / data["parameters"]["headRatio"],
        ),
        topology=data["topology"],
    )


def check(path, *, name=None, base=True, trusted=False, binary=None):
    """Measure a copy. The source file is only read."""
    if trusted is not True:
        raise PermissionError("Requires a trusted project. Blender is not sandboxed")
    path = Path(path).absolute()
    if path.suffix.lower() != ".blend" or not path.is_file():
        raise ValueError("Expected an existing .blend file")
    if path.stat().st_size > background.MAX_INPUT:
        raise ValueError("Input exceeds the size limit")
    request = dict(
        body=name,
        loops=base,
        maxInfluences=body.STANDARD["limits"]["maxInfluences"],
        poses={n: body.pose(n) for n in body.STANDARD["poses"]},
    )
    with tempfile.TemporaryDirectory(prefix="studio-body-") as tmp:
        work = Path(tmp).resolve()
        copy = work / "input.blend"
        shutil.copyfile(path, copy)
        digest = hashlib.sha256(copy.read_bytes()).hexdigest()
        os.chmod(copy, 0o400)
        _blender("measure", request, work / "out.json", work, blend=copy, binary=binary)
        data = json.loads((work / "out.json").read_text(encoding="utf-8"))
    return dict(file=str(path), sha256=digest) | body_check.evaluate(data, base=base)


def _pair(text):
    key, _, value = text.partition("=")
    try:
        return key, float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Expected NAME=NUMBER, got {text!r}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("standard", help="Print bones, parameters, mounts, limits and poses")
    cmd = sub.add_parser("build")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--set", action="append", default=[], type=_pair, metavar="NAME=NUMBER")
    cmd = sub.add_parser("check", help="Exit code 1 means the character did not pass")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("--trusted", required=True, action="store_true")
    cmd.add_argument("--body", help="Mesh name. Defaults to the mesh marked as body")
    cmd.add_argument(
        "--any-mesh",
        action="store_true",
        help="Skip the topology and mount checks, for bodies not made from the base",
    )
    args = parser.parse_args()
    try:
        if args.command == "standard":
            result = body.STANDARD | dict(bones=body.bones(), mounts=body.mounts())
        elif args.command == "build":
            result = build(args.file, dict(args.set))
        else:
            result = check(
                args.file, name=args.body, base=not args.any_mesh, trusted=args.trusted
            )
    except (OSError, ValueError, RuntimeError) as e:
        parser.error(str(e))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    if args.command == "check" and not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
