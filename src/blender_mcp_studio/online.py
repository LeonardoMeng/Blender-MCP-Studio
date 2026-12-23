"""CC0 assets from Poly Haven: search, download, and keep where they came from.

An import only adds new files. Every one carries its source and license, inside the file as well.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import time
from urllib.parse import unquote

import httpx

from . import core, starter

WORKER = Path(__file__).with_name("_blender_online.py").resolve()
API = "https://api.polyhaven.com"
HOSTS = {"api.polyhaven.com", "dl.polyhaven.org", "cdn.polyhaven.com"}
KINDS = {"hdri": (0, "hdris"), "texture": (1, "textures"), "model": (2, "models")}
RESOLUTIONS = ("1k", "2k", "4k")
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
MAX_REPLY, MAX_FILE, MAX_TOTAL = 32 << 20, 128 << 20, 200 << 20
CATALOG_AGE = 3600
FIELDS = ("title", "author", "url", "license", "provider")

_catalogs = {}


def online_root():
    return Path(os.getenv("STUDIO_ONLINE") or core.data_root() / "online")


# Network


def _client():
    # Poly Haven asks every program to name itself. The operator decides under which name.
    agent = os.getenv("STUDIO_USER_AGENT") or "cc0-asset-client/1.0 (MCP asset search for Blender)"
    return httpx.Client(
        headers={"User-Agent": agent}, timeout=30, transport=httpx.HTTPTransport(retries=2)
    )


def _get(client, url, limit, params=None):
    """Bytes from a known host. Redirects are not followed, they could leave it."""
    target = httpx.URL(url)
    if target.scheme != "https" or target.host not in HOSTS:
        raise ValueError("Poly Haven pointed to an unknown server. Nothing was downloaded from it")
    data = bytearray()
    try:
        with client.stream("GET", target, params=params) as reply:
            if reply.status_code == 404:
                raise ValueError("Poly Haven has no such asset")
            if reply.status_code != 200:
                raise ValueError(f"Poly Haven answered with status {reply.status_code}. Try again later")
            for block in reply.iter_bytes():
                data += block
                if len(data) > limit:
                    raise ValueError("The download exceeds the size limit. Choose a lower resolution")
    except httpx.HTTPError:
        raise ValueError("Cannot reach Poly Haven. Check the network and try again") from None
    return bytes(data)


def _json(client, path, params=None):
    try:
        data = json.loads(_get(client, f"{API}/{path}", MAX_REPLY, params))
    except (json.JSONDecodeError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict):
        raise ValueError("Poly Haven sent an unexpected answer")
    return data


def _catalog(client, kind):
    """All entries of one kind. Kept for an hour, so a series of searches loads it once."""
    known = _catalogs.get(kind)
    if not known or time.monotonic() - known[0] > CATALOG_AGE:
        known = _catalogs[kind] = (time.monotonic(), _json(client, "assets", dict(t=KINDS[kind][1])))
    return known[1]


# Searching


def _row(slug, info):
    kind = next(k for k, (number, _) in KINDS.items() if number == info["type"])
    row = dict(
        asset=slug,
        kind=kind,
        name=str(info["name"])[:120],
        description=str(info.get("description") or "")[:300],
        author=", ".join(info["authors"])[:200],
        license="CC0-1.0",
        page=f"https://polyhaven.com/a/{slug}",
    )
    if kind != "hdri" and info.get("dimensions"):
        row["sizeMeters"] = [round(v / 1000, 3) for v in info["dimensions"]]
    if kind == "model" and info.get("polycount"):
        row["faces"] = info["polycount"]
    return row


def search(query, kind="model", limit=6, offset=0):
    query = query.strip()
    if not 1 <= len(query) <= 200:
        raise ValueError("Describe what you are looking for in a few words")
    if kind not in KINDS or not 1 <= limit <= 12 or not 0 <= offset <= 1000:
        raise ValueError("Use kind model, texture or hdri, limit 1 to 12 and offset 0 to 1000")
    with _client() as client:
        params = dict(q=query, type=KINDS[kind][1], limit=offset + limit)
        found = _json(client, "search", params)
        known = _catalog(client, kind)
        hits = found.get("results", [])[offset : offset + limit]
        rows = [_row(h["slug"], known[h["slug"]]) for h in hits if h["slug"] in known]
        with ThreadPoolExecutor(4) as pool:
            pictures = list(pool.map(lambda r: _thumbnail(client, known[r["asset"]]), rows))
    result = dict(
        provider="Poly Haven (https://polyhaven.com)",
        note="Closest matches first. The service always returns something, so check that it really fits",
        results=rows,
    )
    return result, pictures


def _thumbnail(client, info):
    """A small PNG, or None. A missing picture must not break a search."""
    try:
        url = httpx.URL(info["thumbnail_url"]).copy_merge_params(dict(format="png"))
        data = _get(client, str(url), 1 << 20)
        return data if data.startswith(b"\x89PNG") else None
    except (KeyError, ValueError):
        return None


# Downloading


def _fetch(client, entry, path, budget):
    if entry["size"] > min(MAX_FILE, budget):
        raise ValueError("The asset exceeds the size limit. Choose a lower resolution")
    data = _get(client, entry["url"], entry["size"])
    if hashlib.md5(data, usedforsecurity=False).hexdigest() != entry["md5"]:
        raise ValueError("A downloaded file is damaged. Try again")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return dict(url=entry["url"], bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def _files(listing, kind, resolution):
    """The main file and the files it needs, by the relative path it expects."""
    group = listing.get("hdri" if kind == "hdri" else "gltf") or {}
    if resolution not in group:
        able = [r for r in RESOLUTIONS if r in group]
        raise ValueError(f"Not available in {resolution}. Choose from {', '.join(able) or 'another asset'}")
    if kind == "hdri":
        return {"light.hdr": group[resolution]["hdr"]}
    main = group[resolution]["gltf"]
    out = {"main.gltf": main}
    for name, entry in main.get("include", {}).items():
        if not re.fullmatch(r"(?:[\w\-. ()]+/)*[\w\-. ()]+", name) or ".." in name.split("/"):
            raise ValueError("The asset lists an unsafe file name")
        if name.lower() == "main.gltf":
            raise ValueError("The asset lists an unsafe file name")
        out[name] = entry
    return out


def pack(folder, source):
    """One GLB from a glTF and its files. The source is written into it, so copies keep it."""
    data = json.loads((folder / "main.gltf").read_text(encoding="utf-8"))
    if set(data.get("extensionsRequired", [])) & {"EXT_meshopt_compression", "KHR_meshopt_compression"}:
        raise ValueError("The asset uses a compression that is not supported")
    blob, starts = bytearray(), []

    def add(uri):
        path = (folder / unquote(uri)).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise ValueError("The asset refers to a file that is not part of it")
        blob.extend(b"\0" * (-len(blob) % 4))
        start = len(blob)
        blob.extend(path.read_bytes())
        return start, len(blob) - start, path.suffix.lower()

    for item in data.get("buffers", []):
        starts.append(add(item["uri"])[0])
    views = data.setdefault("bufferViews", [])
    for view in views:
        view["byteOffset"] = view.get("byteOffset", 0) + starts[view["buffer"]]
        view["buffer"] = 0
    for image in data.get("images", []):
        if "uri" in image:
            start, size, suffix = add(image.pop("uri"))
            if suffix not in MIME:
                raise ValueError("The asset uses an image format that GLB cannot hold")
            image |= dict(bufferView=len(views), mimeType=MIME[suffix])
            views.append(dict(buffer=0, byteOffset=start, byteLength=size))
    blob.extend(b"\0" * (-len(blob) % 4))
    data["buffers"] = [dict(byteLength=len(blob))]
    asset = data["asset"]
    asset["copyright"] = f"{source['author']}, {source['provider']}, {source['license']}"
    asset["extras"] = {"studioSource": {k: source[k] for k in FIELDS}}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(blob)
    head = struct.pack("<4sIIII", b"glTF", 2, total, len(text), 0x4E4F534A)
    return head + text + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob)


def source_of(file):
    """What a GLB in the asset root says about its origin. Unknown stays unknown."""
    with core.asset_path(file).open("rb") as stream:
        size = struct.unpack("<4sIII4s", stream.read(20))[3]
        asset = json.loads(stream.read(size))["asset"]
    extras = asset.get("extras")
    known = extras.get("studioSource") if isinstance(extras, dict) else None
    known = known if isinstance(known, dict) else {}
    out = {k: known[k][:300] if isinstance(known.get(k), str) else None for k in FIELDS}
    return out | dict(title=out["title"] or file, file=file)


def load(asset, resolution="1k", *, binary=None):
    """Download one asset and turn it into files that Studio and Blender can use."""
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_\-]{1,100}", asset):
        raise ValueError("Give the asset value of a search_online_assets result")
    if resolution not in RESOLUTIONS:
        raise ValueError(f"Choose a resolution from {', '.join(RESOLUTIONS)}")
    with _client() as client:
        info = _json(client, f"info/{asset}")
        row = _row(asset, info)
        if not re.fullmatch(r"[0-9a-f]{8,}", str(info.get("files_hash"))):
            raise ValueError("Poly Haven sent an unexpected answer")
        # The version is part of the name, so a later version never replaces this one.
        key = f"{asset}-{resolution}-{info['files_hash'][:8]}"
        target = online_root().absolute() / key
        if target.exists():
            return _known(target) | dict(downloaded=False)
        files = _files(_json(client, f"files/{asset}"), row["kind"], resolution)
        online_root().mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=online_root(), prefix=".new-") as tmp:
            raw, ready = Path(tmp).resolve() / "raw", Path(tmp).resolve() / key
            ready.mkdir()
            budget, taken = MAX_TOTAL, []
            for name, entry in files.items():
                taken.append(_fetch(client, entry, raw / name, budget))
                budget -= entry["size"]
            source = dict(
                title=row["name"], author=row["author"], url=row["page"],
                license=row["license"], provider="Poly Haven",
            )  # fmt: skip
            record = {k: row[k] for k in ("asset", "kind", "name", "sizeMeters") if k in row} | dict(
                resolution=resolution,
                source=source,
                licenseUrl="https://creativecommons.org/publicdomain/zero/1.0/",
                version=info["files_hash"],
                imported=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                files=taken,
            )
            model = row["kind"] == "model"
            main = raw / ("light.hdr" if row["kind"] == "hdri" else "main.gltf")
            if row["kind"] != "hdri":
                glb = pack(raw, source)
                main = raw / "packed.glb"
                main.write_bytes(glb)
            request = dict(
                file=str(main), kind=row["kind"], name=row["name"], source=source,
                description=row["description"], tags=[str(t)[:60] for t in info.get("tags", [])[:20]],
                size=row.get("sizeMeters"),
            )  # fmt: skip
            blend = ready / f"{key}.blend"
            made = starter._run("make", request, blend, binary=binary, worker=WORKER)
            if model:
                starter._run(
                    "look", {}, ready / "preview.png", blend=blend, binary=binary, worker=WORKER
                )
                record |= dict(glb=f"{key}.glb", glbSha256=hashlib.sha256(glb).hexdigest())
            else:
                picture = _thumbnail(client, info)
                if picture:
                    (ready / "preview.png").write_bytes(picture)
            record |= made
            text = json.dumps(record, ensure_ascii=False, indent=2)
            (ready / "source.json").write_text(text, encoding="utf-8")
            if model:
                _place(raw / "packed.glb", record)
            ready.rename(target)
    return _known(target) | dict(downloaded=True)


def _place(glb, record):
    """Put the GLB in the asset root, where attach_parts and inspect_glb look for it."""
    path = core.asset_path(record["glb"])
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() == record["glbSha256"]:
            return
        raise ValueError(f"{record['glb']} in the asset root was changed. Move it away and try again")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with glb.open("rb") as stream, path.open("xb") as out:
            shutil.copyfileobj(stream, out)
        core.measure(record["glb"])
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        raise


def _known(folder):
    """The record of an import, with the paths of what is really there."""
    try:
        record = json.loads((folder / "source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"{folder} is incomplete. Move it away and import again") from None
    out = {k: v for k, v in record.items() if k not in ("files", "glbSha256", "version")}
    blend, preview = folder / f"{folder.name}.blend", folder / "preview.png"
    out |= dict(blend=str(blend), record=str(folder / "source.json"))
    if not blend.is_file() or (record["kind"] == "model" and not core.asset_path(record["glb"]).is_file()):
        raise ValueError(f"Files of {folder.name} are missing. Move {folder} away and import again")
    if preview.is_file():
        out["preview"] = str(preview)
    return out


def imported():
    """Everything imported so far, with its source. Works offline."""
    folders = sorted(p for p in online_root().glob("*") if (p / "source.json").is_file())
    rows = []
    for folder in folders:
        record = json.loads((folder / "source.json").read_text(encoding="utf-8"))
        rows.append(record["source"] | dict(kind=record["kind"], folder=str(folder), imported=record["imported"]))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("search")
    cmd.add_argument("query")
    cmd.add_argument("--kind", choices=KINDS, default="model")
    cmd.add_argument("--limit", type=int, default=6)
    cmd = sub.add_parser("import")
    cmd.add_argument("asset")
    cmd.add_argument("--resolution", choices=RESOLUTIONS, default="1k")
    sub.add_parser("list", help="Imported assets with source and license")
    args = parser.parse_args()
    try:
        if args.command == "search":
            result = search(args.query, args.kind, args.limit)[0]
        elif args.command == "import":
            result = load(args.asset, args.resolution)
        else:
            result = imported()
    except (OSError, ValueError, RuntimeError, KeyError) as e:
        parser.error(str(e))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
