"""Local commands to search stored assets and to mark special parts by hand."""

import argparse
import getpass
import json
import sqlite3

from . import catalog, parts
from .library import library


def _subject(db, args):
    """An exact, unique object name is a shortcut for its ID within one observation."""
    asset = catalog._open(
        db, f"scene:{args.snapshot}" if args.snapshot else f"glb:{args.run}"
    )
    components = asset.components()
    if args.component in components or any(
        p["id"] == args.component
        for items in getattr(asset, "parts", {}).values()
        for p in items
    ):
        return args.component
    found = [uid for uid, c in components.items() if c["name"] == args.component]
    if len(found) != 1:
        raise ValueError(f"{len(found)} components are named {args.component!r}")
    return found[0]


def execute(args):
    if args.command in ("search", "show"):
        with catalog.reading(args.db) as db:
            if args.command == "show":
                return catalog.component(db, args.asset, args.component)
            return catalog.search(
                db, args.query, asset=args.asset, limit=args.limit, offset=args.offset
            )
    with library(args.db) as db:
        if args.command == "marks":
            return parts.history(db)
        if args.command == "revoke":
            return parts.revoke(db, args.mark, getpass.getuser(), args.reason)
        return parts.mark(
            db,
            _subject(db, args),
            snapshot=args.snapshot,
            run=args.run,
            part=args.part,
            origins=args.origin,
            forms=args.form,
            materials=args.material,
            author=getpass.getuser(),
            reason=args.reason,
        )


def main():
    parser = argparse.ArgumentParser(
        description="Search stored assets and mark parts such as ears or tails"
    )
    parser.add_argument("--db")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("search")
    cmd.add_argument("query", nargs="?", default="")
    cmd.add_argument("--asset")
    cmd.add_argument("--limit", type=int, default=20)
    cmd.add_argument("--offset", type=int, default=0)
    cmd = sub.add_parser("show")
    cmd.add_argument("asset")
    cmd.add_argument("component")
    sub.add_parser("marks")
    cmd = sub.add_parser("revoke")
    cmd.add_argument("mark")
    cmd.add_argument("--reason", required=True)
    cmd = sub.add_parser("mark")
    source = cmd.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot")
    source.add_argument("--run")
    cmd.add_argument("component", help="Component ID, or a unique object name")
    cmd.add_argument("--part", required=True)
    cmd.add_argument("--origin", action="append", default=[])
    cmd.add_argument("--form", action="append", default=[])
    cmd.add_argument(
        "--material",
        action="append",
        default=[],
        help="Only the faces using this material. Needs a geometry snapshot",
    )
    cmd.add_argument("--reason", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args), ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, sqlite3.Error) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
