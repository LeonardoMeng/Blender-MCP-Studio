"""Choose the asset library: the folder that holds models, packs and characters, apart from the code.

A person runs this once. It only adds what is missing and never changes files that exist.
"""

import argparse
import json
import os
from pathlib import Path
import uuid

from . import core

FOLDERS = ("assets", "characters", "online", "packs")
# A new library may already hold these, for example a fresh clone of an empty repository.
HARMLESS = {".git", ".gitattributes", ".gitignore", ".github", ".DS_Store"}
LARGE = "glb bin blend fbx vrm vrma usdc usdz abc bvh exr hdr png jpg jpeg webp gif mp4 wav zip".split()
FILES = {
    core.LIBRARY_MARK: json.dumps(dict(format=1)) + "\n",
    ".gitattributes": "# Large files go to Git LFS. Run git lfs install once before cloning.\n"
    + "".join(f"*.{kind} filter=lfs diff=lfs merge=lfs -text\n" for kind in LARGE)
    + "*.gltf -text\n",
    ".gitignore": """# Belongs to this computer: database, requests, reviews and generated files
/studio.db*
/requests/
/reviews/
/exports/
/characters/previews/
/config.json
.new-*
*.blend[0-9]*
.DS_Store
""",
}


def _checkout():
    """The source folder when Studio runs from a clone, or None for an installed copy."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").is_file() and (root / "src").is_dir() else None


def _check(root):
    if root.exists() and not root.is_dir():
        raise ValueError(f"{root} is a file. Choose a folder")
    code = _checkout()
    if code and (root.is_relative_to(code) or code.is_relative_to(root)):
        raise ValueError(f"Keep assets apart from the code. Choose a folder outside {code}")
    if not root.is_dir() or (root / core.LIBRARY_MARK).is_file() or any((root / n).is_dir() for n in ("packs", "characters")):
        return
    other = [p.name for p in root.iterdir() if p.name not in HARMLESS and p.stem.upper() not in ("README", "LICENSE")]
    if other:
        raise ValueError(f"{root} already holds other files, such as {sorted(other)[0]}. Choose an empty or new folder")


def pointers(root):
    """Files that Git LFS has not downloaded yet."""
    files = (p for name in FOLDERS for p in (root / name).rglob("*"))
    return [str(p.relative_to(root)) for p in files if p.is_file() and core.is_pointer(p)]


def _record(**values):
    """Change the settings of this computer and keep the others."""
    config = core.config_path()
    try:
        old = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    config.parent.mkdir(parents=True, exist_ok=True)
    draft = config.with_name(f".config.{uuid.uuid4().hex}")
    new = {k: v for k, v in ((old if isinstance(old, dict) else {}) | values).items() if v is not None}
    draft.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    draft.replace(config)


def set_triangles(most):
    """The most triangles for every character, or None for no limit. Needs a library first."""
    core.library_root()
    _record(triangles=most)


def _count(text):
    if text.lower() == "none":
        return None
    try:
        most = int(text.replace(",", "").replace("_", ""))
    except ValueError:
        most = 0
    if most < 1:
        raise argparse.ArgumentTypeError("Give a number above 0, or none for no limit")
    return most


def show():
    return dict(library=str(core.library_root()), triangles=core.triangle_limit() or "no limit, as fine as possible")


def init(folder):
    root = Path(folder).expanduser().resolve()
    _check(root)
    before = core.chosen()
    root.mkdir(parents=True, exist_ok=True)
    for name in FOLDERS:
        (root / name).mkdir(exist_ok=True)
    for name, text in FILES.items():
        if not (root / name).exists():
            (root / name).write_text(text, encoding="utf-8")
    _record(library=str(root))
    notes, absent = [], pointers(root)
    if absent:
        notes.append(f"{len(absent)} files are not downloaded yet, such as {absent[0]}. Run git lfs pull in the library")
    if before and Path(before) != root:
        notes.append(f"The former library {before} was left as it is")
    old = core.data_root()
    if not before and old != root and any((old / n).is_dir() for n in FOLDERS):
        notes.append(f"Files of an earlier version are in {old}. Copy them over, or choose that folder to keep using it")
    if os.getenv("STUDIO_LIBRARY"):
        notes.append("STUDIO_LIBRARY is set and takes precedence over this choice")
    return dict(library=str(root), notes=notes)


def main():
    parser = argparse.ArgumentParser(prog="studio-init", description=__doc__)
    parser.add_argument("folder", nargs="?", help="Folder of the asset library, new or existing. Without it, show the current one")
    parser.add_argument(
        "--triangles", type=_count, default=False, metavar="NUMBER",
        help="Most triangles for a character, such as 50000, or none. Without a limit characters get as fine as possible",
    )
    args = parser.parse_args()
    try:
        made = init(args.folder) if args.folder else {}
        if args.triangles is not False:
            set_triangles(args.triangles)
        result = show() | made
    except (OSError, ValueError) as e:
        parser.error(str(e))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
