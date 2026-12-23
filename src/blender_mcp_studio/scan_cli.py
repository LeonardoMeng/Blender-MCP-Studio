"""Local-only administration and scan commands."""

import argparse
import getpass
import json
import sqlite3
import sys
from pathlib import Path

from .ledger import Ledger, Scope
from .library import library
from .scanner import Scan, add, root_hint, validate


def execute(ledger, args):
    db = ledger.db
    cmd = args.command
    from . import archive

    if cmd == "analyze":
        return archive.analyze_file(ledger, args.root, args.relative)
    if cmd == "history":
        return archive.history(db)
    if cmd == "report":
        return archive.report(db, args.run)
    if cmd == "trace":
        return archive.trace(db, args.record)
    if cmd == "bind":
        return archive.bind(
            db,
            args.run,
            args.asset,
            args.version,
            getpass.getuser(),
            args.reason,
            name=args.name,
            previous=args.previous,
        )
    if cmd == "roots":
        return [
            dict(row)
            for row in db.execute(
                """SELECT r.*,a.id AS authorization,a.scope
            FROM roots r LEFT JOIN root_authorizations a ON a.root_id=r.id AND a.revoked_at IS NULL"""
            )
        ]
    if cmd == "status":
        row = db.execute("SELECT * FROM scan_runs WHERE id=?", (args.run,)).fetchone()
        if not row:
            raise ValueError("Unknown run")
        return dict(
            dict(row),
            counts=json.loads(row["counts"]),
            errors=[
                dict(e)
                for e in db.execute(
                    "SELECT * FROM scan_errors WHERE run_id=?", (args.run,)
                )
            ],
        )
    if cmd == "validate":
        return validate(
            ledger,
            args.root,
            args.relative,
            structure=args.structure,
            geometry=args.geometry,
            rig=args.rig,
            materials=args.materials,
            animations=args.animations,
        )
    if cmd == "scan":
        results = []
        for root in args.ids:
            try:
                result = Scan(ledger, root, verify=args.verify, retry=args.retry).run()
            except (OSError, ValueError, RuntimeError) as exc:
                result = dict(status="failed", reason=str(exc))
            results.append(dict(root=root, **result))
            if result["status"] == "cancelled":
                break
        return results
    if cmd in ("add", "authorize"):
        scope = Scope(recursive=not args.flat, exclude=tuple(args.exclude))
        operator = getpass.getuser()
        if cmd == "add":
            return dict(root=add(ledger, args.path, operator, scope, args.previous))
    row = db.execute(
        "SELECT path,identity_hint FROM roots WHERE id=? AND archived_at IS NULL",
        (args.id,),
    ).fetchone()
    if not row:
        raise ValueError("Unknown or archived root")
    if cmd == "authorize":
        if row[1] != root_hint(Path(row[0])):
            raise PermissionError("Identity changed. Archive and add a new root.")
        return dict(
            authorization=ledger.grant(args.id, operator, "local authorize", scope)
        )
    ledger.revoke(args.id, "local " + cmd, archive=cmd == "archive")
    return dict(root=args.id, action=cmd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("roots")
    sub.add_parser("status").add_argument("run")
    for name in ("revoke", "archive", "authorize", "add"):
        cmd = sub.add_parser(name)
        cmd.add_argument("path" if name == "add" else "id")
        if name == "add":
            cmd.add_argument("--previous")
        if name in ("authorize", "add"):
            cmd.add_argument("--flat", action="store_true")
            cmd.add_argument("--exclude", action="append", default=[])
    sub.add_parser("history")
    sub.add_parser("report").add_argument("run")
    sub.add_parser("trace").add_argument("record")
    cmd = sub.add_parser("bind", help="Confirm one run's source for an asset version")
    for arg in ("run", "asset", "version"):
        cmd.add_argument(arg)
    cmd.add_argument("--reason", required=True)
    cmd.add_argument("--name")
    cmd.add_argument("--previous")
    cmd = sub.add_parser("analyze", help="Persist all GLB analysis modules")
    cmd.add_argument("root")
    cmd.add_argument("relative")
    cmd = sub.add_parser("validate")
    cmd.add_argument("root")
    cmd.add_argument("relative")
    cmd.add_argument(
        "--structure",
        action="store_true",
        help="Include version-local GLB components and references",
    )
    cmd.add_argument(
        "--geometry",
        action="store_true",
        help="Include structure and static geometry measurements",
    )
    cmd.add_argument(
        "--rig",
        action="store_true",
        help="Include skeletons, skin influences and morph targets",
    )
    cmd.add_argument(
        "--materials",
        action="store_true",
        help="Include PBR properties, texture bindings and embedded image metadata",
    )
    cmd.add_argument(
        "--animations",
        action="store_true",
        help="Include animation clips, target channels and keyframes",
    )
    cmd = sub.add_parser("scan")
    cmd.add_argument("ids", nargs="+")
    group = cmd.add_mutually_exclusive_group()
    group.add_argument("--verify", action="store_true")
    group.add_argument("--retry")
    args = parser.parse_args()
    try:
        with library(args.db) as db:
            result = execute(Ledger(db), args)
    except (sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    if args.command == "analyze" and result["status"] not in ("completed", "active"):
        sys.exit(1)
    if args.command == "validate" and result["status"] not in ("valid", "active"):
        sys.exit(1)
    if args.command == "scan" and any(
        r["status"] not in ("completed", "active") or r.get("errors") for r in result
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
