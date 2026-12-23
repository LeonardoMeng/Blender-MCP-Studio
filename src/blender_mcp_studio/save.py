"""Save finished characters to the library. Clients may ask, only a person at a terminal decides."""

import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import uuid

from . import core, outer, snapshots
from .library import library

OPEN = "waiting"
MAX_PARTS = 32


def requests_root():
    return Path(os.getenv("STUDIO_REQUESTS") or core.data_root() / "requests")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(item):
    folder = requests_root()
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / f".{item['id']}.{uuid.uuid4().hex}"
    draft.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    draft.replace(folder / f"{item['id']}.json")


def load(uid):
    if not re.fullmatch(r"[0-9a-f]{12}", uid):
        raise ValueError("Unknown request")
    path = requests_root() / f"{uid}.json"
    if not path.is_file():
        raise ValueError("Unknown request")
    return json.loads(path.read_text(encoding="utf-8"))


def waiting():
    folder = requests_root()
    items = [load(p.stem) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []
    return sorted((i for i in items if i["status"] == OPEN), key=lambda i: i["asked"])


def request(character, note="", *, binary=None):
    """Check a character and leave a request. Nothing enters the library here."""
    report = outer.check_character(character, binary=binary)
    keep = ("character", "file", "sha256", "passed", "problems", "warnings", "parts", "motions", "preview", "sources")
    same = [i for i in waiting() if (i["file"], i["sha256"]) == (report["file"], report["sha256"])]
    item = {k: report[k] for k in keep} | dict(
        id=same[0]["id"] if same else uuid.uuid4().hex[:12], note=note, status=OPEN, asked=_now()
    )
    _write(item)
    return item | dict(
        inLibrary=False,
        next=f"Only a person can save it. Ask them to look at the preview and run: studio-save confirm {item['id']}",
    )


def _current(item):
    path = Path(item["file"])
    if path.is_symlink() or not path.is_file():
        raise ValueError("The character file is gone")
    if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
        raise ValueError("The character changed after the request. Ask for a new request")
    return path.resolve()


def confirm(uid, answer, *, db=None, binary=None):
    """answer(item) must return the character name, typed by a person who saw the summary."""
    item = load(uid)
    if item["status"] != OPEN:
        raise ValueError(f"Request is already {item['status']}")
    _current(item)
    if answer(item) != item["character"]:
        raise PermissionError("Not confirmed. Nothing was saved")
    path = _current(item)  # The person may have taken a while
    # Part sizes are kept as a reference for making similar parts later.
    targets = [p["object"] for p in item["parts"][:MAX_PARTS]]
    with library(db) as store:
        saved = []
        for name in [None, *targets]:
            level = dict(level="geometry", object_name=name) if name else {}
            made = snapshots.capture_file(
                store, path, allowed=lambda: True, trusted=True, binary=binary, **level
            )
            saved.append(made["snapshotId"])
            if snapshots.report(store, saved[-1])["source_sha256"] != item["sha256"]:
                raise ValueError("The character changed while it was saved")
    item |= dict(status="saved", decided=_now(), by=getpass.getuser(), snapshots=saved)
    _write(item)
    return item


def decline(uid, reason):
    item = load(uid)
    if item["status"] != OPEN:
        raise ValueError(f"Request is already {item['status']}")
    item |= dict(status="declined", decided=_now(), by=getpass.getuser(), reason=reason)
    _write(item)
    return item


def _ask(item):
    """Show what will be saved, then wait for the typed name."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise PermissionError("Confirm in your own terminal. A client cannot confirm for you")
    print(f"Character: {item['character']}\nFile: {item['file']}\nPreview: {item['preview']}")
    print("Parts: " + (", ".join(p["object"] for p in item["parts"]) or "none"))
    print("Motions: " + (", ".join(item["motions"]) or "none"))
    for row in item.get("sources", []):
        licence = row["license"] or "license unknown"
        print(f"Source: {row['used']}, {row['title']}, {row['author'] or 'author unknown'}, {licence}")
    if item["note"]:
        print(f"Note (from the client): {item['note']}")
    print("Automatic checks: " + ("passed" if item["passed"] else "failed"))
    for row in [*item["problems"], *item["warnings"]]:
        print(f"  - {row['part'] or row.get('plugin') or 'body'}: {row['detail']}")
    return input("Type the character name to save it to the asset library, or press Enter to cancel: ").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="Requests that wait for a decision")
    sub.add_parser("confirm").add_argument("request")
    cmd = sub.add_parser("decline")
    cmd.add_argument("request")
    cmd.add_argument("--reason", required=True)
    args = parser.parse_args()
    try:
        if args.command == "list":
            result = waiting()
        elif args.command == "confirm":
            result = confirm(args.request, _ask, db=args.db)
        else:
            result = decline(args.request, args.reason)
    except (OSError, ValueError, RuntimeError, EOFError, sqlite3.Error) as e:
        parser.error(str(e))
    keys = ("id", "character", "status", "asked", "passed", "preview", "note")
    rows = [{k: r[k] for k in keys} for r in (result if isinstance(result, list) else [result])]
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
