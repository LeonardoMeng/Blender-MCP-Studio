"""Local GLB measurements and version-bound reviews. No MCP or Blender imports."""

import hashlib
import json
import os
import re
import shlex
import stat
import struct
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class Named(BaseModel):
    name: str = ""


class Mesh(BaseModel):
    primitives: list[dict] = Field(min_length=1)


class Skin(BaseModel):
    joints: list[Annotated[int, Field(ge=0)]] = Field(min_length=1)


class Asset(BaseModel):
    version: Literal["2.0"]


class Model(BaseModel):
    asset: Asset
    meshes: list[Mesh] = []
    nodes: list[Named] = []
    skins: list[Skin] = []
    materials: list[dict] = []
    animations: list[Named] = []


class Review(BaseModel):
    file: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["approve", "reject", "revise"]
    reviewer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    time: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")


def data_root():
    if sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    elif os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "blender-mcp-studio"


LIBRARY_MARK = "studio-library.json"


def command(name):
    """How a person starts a Studio command from any folder. Its place is often not on the PATH."""
    path = Path(sys.executable).parent / (name + (".exe" if os.name == "nt" else ""))
    if not path.is_file():
        return name
    return f'"{path}"' if os.name == "nt" else shlex.quote(str(path))


SETUP = f"A person chooses the folder for their assets once, outside the code: {command('studio-init')} FOLDER"


def config_path():
    return data_root() / "config.json"


def chosen():
    """The folder recorded by studio-init, or None."""
    try:
        folder = json.loads(config_path().read_text(encoding="utf-8"))["library"]
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        folder = None
    if not isinstance(folder, str) or not folder:
        raise ValueError(f"Cannot read {config_path()}. Move it away and set the library again. {SETUP}")
    return folder


def triangle_limit():
    """The most triangles a character may have, set by the user with studio-init. None means no limit."""
    try:
        most = json.loads(config_path().read_text(encoding="utf-8")).get("triangles")
    except (OSError, ValueError, AttributeError):
        return None
    return most if isinstance(most, int) and most > 0 else None


def library_root():
    """The asset library of the user. There is no default, and nothing is created here."""
    folder = os.getenv("STUDIO_LIBRARY") or chosen()
    if not folder:
        raise ValueError(f"No asset library is set. {SETUP}")
    root = Path(folder)
    if not root.is_absolute():
        raise ValueError(f"STUDIO_LIBRARY must be a full path, not {folder}")
    if not root.is_dir():
        raise ValueError(f"The asset library {root} was not found. Connect its drive, or choose another folder. {SETUP}")
    if not (root / LIBRARY_MARK).is_file():
        raise ValueError(f"{root} is not set up as an asset library. {SETUP}")
    return root


def location(variable, name):
    """A place inside the library, unless its own variable points elsewhere."""
    own = os.getenv(variable)
    return Path(own) if own else library_root() / name


def library_path():
    return location("STUDIO_DB", "studio.db")


def asset_path(file):
    return location("STUDIO_ASSETS", "assets") / file


def is_pointer(path):
    """Git LFS leaves a short text in place of a file that it has not downloaded."""
    if path.stat().st_size > 1024:
        return False
    with path.open("rb") as stream:
        return stream.read(40).startswith(b"version https://git-lfs")


def fetched(path):
    if path.is_file() and is_pointer(path):
        raise ValueError(f"{path.name} is only a Git LFS pointer. Run git lfs pull in the asset library")
    return path


def measure(file: str):
    if not 5 <= len(file) <= 240 or not re.fullmatch(
        r"[^/\\:\x00-\x1f]+\.[gG][lL][bB]", file
    ):
        raise ValueError("Invalid asset name")
    path = asset_path(file)
    if os.name == "nt":
        reserved = (
            os.path.isreserved(file)
            if sys.version_info >= (3, 13)
            else path.is_reserved()
        )
        if reserved:
            raise ValueError("Invalid asset name")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Expected a regular file")
    fetched(path)

    def opener(name, flags):
        return os.open(
            name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )

    with open(path, "rb", opener=opener) as stream:
        info = os.fstat(stream.fileno())
        if not os.path.samestat(before, info) or not 20 <= info.st_size <= 256 << 20:
            raise ValueError("Expected a GLB file up to 256 MiB")

        return measure_stream(stream, file)


def measure_stream(stream, file, checkpoint=None):
    info = os.fstat(stream.fileno())
    digest = hashlib.sha256()

    def read(size):
        if checkpoint:
            checkpoint()
        data = stream.read(size)
        if len(data) != size:
            raise ValueError("Truncated GLB")
        digest.update(data)
        return data

    magic, version, total, size, kind = struct.unpack("<4sIII4s", read(20))
    if (
        magic != b"glTF"
        or version != 2
        or total != info.st_size
        or kind != b"JSON"
        or size % 4
        or size > min(total - 20, 8 << 20)
    ):
        raise ValueError("Invalid GLB header or metadata too large")
    try:
        model = Model.model_validate(json.loads(read(size).decode("utf8")), strict=True)
    except (ValueError, RecursionError):
        raise ValueError("Invalid glTF 2.0 metadata") from None
    left = total - 20 - size
    while left:
        if left < 8:
            raise ValueError("Incomplete chunk header")
        length, kind = struct.unpack("<I4s", read(8))
        if length % 4 or length > left - 8 or kind == b"JSON":
            raise ValueError("Invalid GLB chunk")
        for offset in range(0, length, 65536):
            read(min(65536, length - offset))
        left -= length + 8
    after = os.fstat(stream.fileno())
    if after.st_size != total or after.st_mtime_ns != info.st_mtime_ns:
        raise ValueError("Asset changed during inspection")

    joints = {j for skin in model.skins for j in skin.joints}
    if any(j >= len(model.nodes) for j in joints):
        raise ValueError("Invalid joint index")
    return dict(
        file=file,
        sha256=digest.hexdigest(),
        bytes=total,
        meshes=len(model.meshes),
        primitives=sum(len(m.primitives) for m in model.meshes),
        nodes=len(model.nodes),
        materials=len(model.materials),
        skins=len(model.skins),
        uniqueJoints=len(joints),
        animations=len(model.animations),
        animationNames=[
            a.name[:128] if "name" in a.model_fields_set else None
            for a in model.animations[:50]
        ],
    )


def folder(file, digest):
    root = location("STUDIO_REVIEWS", "reviews")
    return root / hashlib.sha256(file.encode()).hexdigest() / digest


def inspect(file: str):
    info = measure(file)
    directory = folder(file, info["sha256"])
    try:
        entries = sorted(
            n
            for n in os.listdir(directory)
            if re.fullmatch(r"[0-9]+-[a-f0-9-]+\.json", n)
        )
    except FileNotFoundError:
        entries = []
    latest = None
    if entries:
        try:
            latest = Review.model_validate_json((directory / entries[-1]).read_bytes())
            datetime.fromisoformat(latest.time)
        except ValueError:
            raise ValueError("Invalid review") from None
        if latest.file != file or latest.sha256 != info["sha256"]:
            raise ValueError("Mismatched review")
    return dict(
        info, reviewCount=len(entries), review=latest.model_dump() if latest else None
    )


def record_review(file, digest, decision, reviewer, reason):
    now = (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    item = Review(
        file=file,
        sha256=digest,
        decision=decision,
        reviewer=reviewer,
        reason=reason,
        time=now,
    )
    if measure(file)["sha256"] != digest:
        raise ValueError("Asset changed. Inspect it again before reviewing.")
    directory = folder(file, digest)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{time.time_ns() // 1000000}-{uuid.uuid4()}.json"
    with open(
        path, "x", encoding="utf8", opener=lambda p, f: os.open(p, f, 0o600)
    ) as stream:
        stream.write(item.model_dump_json(indent=2) + "\n")
    return item.model_dump()
