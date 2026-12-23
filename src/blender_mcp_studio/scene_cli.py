"""Local scene archive commands. No implicit scan or MCP write operations."""

import argparse
import asyncio
import getpass
import json
from pathlib import Path
import sqlite3

from . import snapshots
from .library import library


def execute(db, args):
    cmd = args.command
    if cmd == "history":
        return snapshots.history(db)
    if cmd == "report":
        return snapshots.report(db, args.snapshot)
    if cmd == "sources":
        return snapshots.links(db, run=args.run)
    if cmd == "compare":
        return snapshots.comparison(db, args.snapshot, args.run)
    if cmd == "confirm-export":
        return snapshots.confirm_export(
            db,
            args.snapshot,
            args.run,
            getpass.getuser(),
            args.reason,
            json.loads(args.settings),
        )
    if cmd == "active":
        from . import bridge

        data = asyncio.run(
            bridge.scene(args.scene, level=args.level, object_name=args.object)
        )
        return snapshots.save_active(
            db,
            data,
            allowed=lambda: True,
            baseline=args.baseline,
            baseline_allowed=lambda path: args.allow_baseline is not None
            and path == args.allow_baseline,
        )
    permitted = set(args.allow_file)
    return snapshots.capture_file(
        db,
        args.file,
        args.scene,
        allowed=lambda: args.trusted,
        trusted=args.trusted,
        level=args.level,
        object_name=args.object,
        frame=args.frame,
        view_layer=args.layer,
        dependency_allowed=permitted.__contains__,
        reuse=args.reuse,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Capture trusted Blender scenes and inspect local evidence"
    )
    parser.add_argument("--db")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("history")
    sub.add_parser("report").add_argument("snapshot")
    sub.add_parser("sources").add_argument("run")
    for name in ("compare", "confirm-export"):
        cmd = sub.add_parser(name)
        cmd.add_argument("snapshot")
        cmd.add_argument("run")
        if name == "confirm-export":
            cmd.add_argument("--reason", required=True)
            cmd.add_argument(
                "--settings",
                default="null",
                help="Known export settings as a JSON object",
            )
    for name in ("capture", "active"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--scene")
        cmd.add_argument(
            "--level",
            default="structure",
            choices=(
                "summary",
                "structure",
                "geometry",
                "rig",
                "modifiers",
                "materials",
                "animation",
            ),
        )
        cmd.add_argument("--object")
        if name == "active":
            cmd.add_argument("--baseline")
            cmd.add_argument("--allow-baseline", type=Path)
        else:
            cmd.add_argument("file", type=Path)
            cmd.add_argument(
                "--trusted",
                required=True,
                action="store_true",
                help="Authorize this trusted project. Blender is not sandboxed.",
            )
            cmd.add_argument(
                "--allow-file",
                action="append",
                default=[],
                type=Path,
                help="Absolute dependency path for digest checks",
            )
            cmd.add_argument("--frame", type=int)
            cmd.add_argument("--layer")
            cmd.add_argument("--reuse", action="store_true")
    args = parser.parse_args()
    try:
        with library(args.db) as db:
            print(json.dumps(execute(db, args), ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
