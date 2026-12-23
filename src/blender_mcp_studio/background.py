"""POSIX subprocess boundary for explicitly trusted, self-contained test projects."""

import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from . import mesh_capture
from . import rig_capture
from . import modifier_capture
from . import material_capture
from . import animation_capture
from .capture import capabilities, summary
from .structure import validate
from .scanner import directory, entry, source, state

MAX_INPUT = 256 << 20
MAX_OUTPUT = 1 << 20
WORKER = Path(__file__).with_name("_blender_summary.py").resolve()


def candidates():
    paths = [os.getenv("BLENDER_BIN")]
    if sys.platform == "darwin":
        paths.extend(
            sorted(Path("/Applications").glob("Blender*.app/Contents/MacOS/Blender"))
        )
    paths.append(shutil.which("blender"))
    return list(
        dict.fromkeys(str(Path(p).resolve()) for p in paths if p and Path(p).is_file())
    )


def selected(binary=None):
    choice = binary or os.getenv("BLENDER_BIN")
    if choice:
        return shutil.which(str(choice))
    return next(iter(candidates()), None)


def _check(allowed, deadline):
    if not allowed():
        raise PermissionError("Capture authorization revoked")
    if time.monotonic() >= deadline:
        raise TimeoutError("Blender deadline exceeded")


def _run(binary, args, work, allowed, deadline):
    _check(allowed, deadline)
    if os.name != "posix":
        raise RuntimeError("Background process isolation unavailable")
    program = selected(binary)
    if not program:
        raise FileNotFoundError("Blender unavailable")
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
    env.update(HOME=str(work), TMPDIR=str(work), XDG_CONFIG_HOME=str(work))
    output = bytearray()
    with selectors.DefaultSelector() as poll:
        proc = subprocess.Popen(
            [str(Path(program).resolve()), *args],
            cwd=work,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            poll.register(proc.stdout, selectors.EVENT_READ)
            while True:
                _check(allowed, deadline)
                if not poll.select(0.05):
                    continue
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > MAX_OUTPUT:
                    raise RuntimeError("Blender output limit exceeded")
            while proc.poll() is None:
                _check(allowed, deadline)
                time.sleep(0.02)
            if proc.returncode:
                raise RuntimeError(f"Blender failed ({proc.returncode})")
            _check(allowed, deadline)
            return output.decode(errors="replace")
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.stdout.close()
            proc.wait()


def probe(binary=None, timeout=15):
    """Check actual background startup, independently of the live bridge."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            output = _run(
                binary,
                [
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--offline-mode",
                    "--python-exit-code",
                    "7",
                    "--python-expr",
                    "import bpy; print('STUDIO_VERSION=' + bpy.app.version_string if bpy.app.background else '')",
                ],
                Path(tmp),
                lambda: True,
                time.monotonic() + timeout,
            )
        match = re.search(r"^STUDIO_VERSION=(\d+\.\d+\.\d+.*)$", output, re.M)
        if not match:
            raise RuntimeError("No background handshake")
        return dict(
            version=match[1],
            background=True,
            capabilities=capabilities(
                True,
                structure=True,
                geometry=True,
                rig=True,
                modifiers=True,
                materials=True,
                animation=True,
            ),
        )
    except (OSError, RuntimeError) as exc:
        return dict(
            version=None,
            background=False,
            capabilities=capabilities(False),
            reason=str(exc),
        )


def _digest(stream, allowed, deadline, copy=None):
    digest = hashlib.sha256()
    while True:
        _check(allowed, deadline)
        block = stream.read(1 << 20)
        if not block:
            return digest.hexdigest()
        if stream.tell() > MAX_INPUT:
            raise ValueError("Input exceeds capture limit")
        digest.update(block)
        if copy:
            copy.write(block)


def offline(
    path,
    target,
    *,
    allowed,
    trusted=False,
    binary=None,
    timeout=30,
    level="summary",
    object_name=None,
    frame=None,
    view_layer=None,
    dependency_allowed=None,
    inventory=False,
):
    """Caller grants one canonical file. Recheck the grant through publication."""
    if level not in (
        "summary",
        "structure",
        "geometry",
        "rig",
        "modifiers",
        "materials",
        "animation",
    ) or (target is not None and (not isinstance(target, str) or not target.strip())):
        raise ValueError("Invalid capture request")
    mesh_capture.request(level, object_name, frame, view_layer)
    if trusted is not True or os.name != "posix":
        raise PermissionError("Requires a trusted self-contained project and POSIX")
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".blend":
        raise ValueError("Expected an absolute .blend path")
    deadline = time.monotonic() + timeout
    _check(allowed, deadline)
    with directory(path.parent) as (parent, _):
        before = entry(parent, path.name)
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_INPUT:
            raise ValueError("Expected a bounded regular file")
        with tempfile.TemporaryDirectory(prefix="studio-capture-") as tmp:
            work = Path(tmp).resolve()
            copy = work / "input.blend"
            with source(parent, path.name, before) as stream, copy.open("xb") as dest:
                digest = _digest(stream, allowed, deadline, dest)
            with copy.open("rb") as stream:
                if _digest(stream, allowed, deadline) != digest:
                    raise RuntimeError("Copy mismatch")
            copy.chmod(0o400)
            output = _run(
                binary,
                [
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--offline-mode",
                    str(copy),
                    "--python-exit-code",
                    "7",
                    "--python",
                    str(WORKER),
                    "--",
                    str(copy),
                    level,
                    target or "",
                    json.dumps(
                        dict(
                            objectName=object_name,
                            frame=frame,
                            viewLayer=view_layer,
                            inventory=inventory,
                        )
                    ),
                ],
                work,
                allowed,
                deadline,
            )
            rows = re.findall(r"^STUDIO_SUMMARY=(.*)$", output, re.M)
            if len(rows) != 1:
                raise RuntimeError("Missing or ambiguous Blender response")
            data = json.loads(rows[0])
            if (
                not isinstance(data, dict)
                or data.get("background") is not True
                or not all(
                    isinstance(data.get(k), str) and data[k]
                    for k in ("scene", "viewLayer", "version")
                )
                or type(data.get("frame")) is not int
                or type(data.get("objectCount")) is not int
                or data["objectCount"] < 0
                or type(data.get("subframe")) not in (float, int)
                or not 0 <= data["subframe"] <= 1
            ):
                raise RuntimeError("Invalid Blender response")
    with directory(path.parent) as (parent, _):
        with source(parent, path.name, before) as stream:
            if _digest(stream, allowed, deadline) != digest:
                raise RuntimeError("Source digest changed")
        if state(entry(parent, path.name)) != state(before):
            raise RuntimeError("Source replaced")
    _check(allowed, deadline)
    result = summary(
        "offline",
        target,
        data.pop("scene"),
        sha256=digest,
        copySha256=digest,
        dependencies="unverified",
        **data,
    )
    if level in ("structure", "geometry", "rig", "modifiers", "materials", "animation"):
        validate(result.get("graph"), result["scene"], result["objectCount"])
        result["level"] = level
    if level == "animation":
        animation_capture.validate(result)
    if level == "materials":
        material_capture.validate(result)
        material_capture.inspect_files(
            result["materials"],
            path,
            dependency_allowed,
            lambda: _check(allowed, deadline),
        )
    if level == "modifiers":
        modifier_capture.validate(result)
    if level == "rig":
        rig_capture.validate(result)
    if level == "geometry":
        mesh_capture.validate(result, object_name, frame, view_layer)
    return result
