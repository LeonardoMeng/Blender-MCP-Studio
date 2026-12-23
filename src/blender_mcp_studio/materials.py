"""GLB material evidence. No filesystem, network or pixel decoding."""

import base64
import binascii
import hashlib
import struct

from .glb_reader import Invalid, obj, require, uint
from .scene_graph import vector

SUPPORTED_EXTENSIONS = frozenset(
    {"KHR_texture_transform", "KHR_materials_unlit", "KHR_materials_emissive_strength"}
)
HEADER_LIMIT = 1 << 20
PNG = b"\x89PNG\r\n\x1a\n"
JPEG_SOF = {
    0xC0,
    0xC1,
    0xC2,
    0xC3,
    0xC5,
    0xC6,
    0xC7,
    0xC9,
    0xCA,
    0xCB,
    0xCD,
    0xCE,
    0xCF,
}


class Unsupported(Exception):
    pass


def dimensions(data, total):
    if data.startswith(PNG):
        require(len(data) >= 33 and data[8:16] == b"\0\0\0\rIHDR", "Invalid PNG header")
        require(
            binascii.crc32(data[12:29]) == int.from_bytes(data[29:33], "big"),
            "PNG header CRC mismatch",
        )
        width, height = struct.unpack_from(">II", data, 16)
        require(0 < width < 2**31 and 0 < height < 2**31, "Invalid PNG dimensions")
        return "image/png", width, height
    if not data.startswith(b"\xff\xd8"):
        raise Unsupported("Unrecognized image signature")
    i = 2
    while i < len(data):
        require(data[i] == 255, "Invalid JPEG marker")
        while i < len(data) and data[i] == 255:
            i += 1
        if i + 3 > len(data):
            break
        marker = data[i]
        require(marker not in (0, 0xD8, 0xD9, 0xDA), "Missing JPEG frame")
        i += 1
        if marker == 1 or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(data[i : i + 2], "big")
        require(length >= 2 and i + length <= total, "Invalid JPEG segment length")
        if i + length > len(data):
            break
        if marker in JPEG_SOF:
            require(length >= 8 and length == 8 + 3 * data[i + 7], "Invalid JPEG frame")
            height, width = struct.unpack_from(">HH", data, i + 3)
            require(height and width and data[i + 7], "Invalid JPEG dimensions")
            return "image/jpeg", width, height
        i += length
    if len(data) < total:
        raise Unsupported("JPEG frame beyond header budget")
    raise Invalid("Truncated JPEG header")


def scalar(value, lo=0, hi=1):
    require(
        type(value) in (int, float) and lo <= value <= hi,
        "Material scalar out of range",
    )
    return value


def color(value, n):
    return [scalar(x) for x in vector(value, n)]


def material(m, ids):
    pbr = obj(m.get("pbrMetallicRoughness", {}))
    alpha = m.get("alphaMode", "OPAQUE")
    require(alpha in ("OPAQUE", "MASK", "BLEND"), "Invalid alphaMode")
    double = m.get("doubleSided", False)
    require(type(double) is bool, "Invalid doubleSided")
    slots = []
    for block, keys in (
        (pbr, ("baseColorTexture", "metallicRoughnessTexture")),
        (m, ("normalTexture", "occlusionTexture", "emissiveTexture")),
    ):
        for key in keys:
            if key not in block:
                continue
            item = block[key]
            uv = uint(item.get("texCoord", 0))
            extensions = obj(item.get("extensions", {}))
            transform = obj(extensions.get("KHR_texture_transform", {}))
            slot = dict(
                slot=key,
                texture=ids[f"/textures/{item['index']}"],
                uv=uv,
                effective_uv=uint(transform.get("texCoord", uv)),
                extensions=list(extensions),
            )
            if transform:
                slot["transform"] = dict(
                    offset=vector(transform.get("offset", [0, 0]), 2),
                    scale=vector(transform.get("scale", [1, 1]), 2),
                    rotation=scalar(transform.get("rotation", 0), -1e308, 1e308),
                )
            if key == "normalTexture":
                slot["scale"] = scalar(item.get("scale", 1), -1e308, 1e308)
            if key == "occlusionTexture":
                slot["strength"] = scalar(item.get("strength", 1))
            slots.append(slot)
    extensions = obj(m.get("extensions", {}))
    strength = obj(extensions.get("KHR_materials_emissive_strength", {}))
    if "KHR_materials_unlit" in extensions:
        obj(extensions["KHR_materials_unlit"])
    return dict(
        unlit="KHR_materials_unlit" in extensions,
        emissive_strength=scalar(strength.get("emissiveStrength", 1), 0, 1e308),
        base_color=color(pbr.get("baseColorFactor", [1] * 4), 4),
        metallic=scalar(pbr.get("metallicFactor", 1)),
        roughness=scalar(pbr.get("roughnessFactor", 1)),
        emissive=color(m.get("emissiveFactor", [0] * 3), 3),
        alpha_mode=alpha,
        alpha_cutoff=scalar(m.get("alphaCutoff", 0.5), 0, 1e308),
        double_sided=double,
        slots=slots,
        extensions=list(extensions),
        declared=dict(material=list(m), pbr=list(pbr)),
    )


class Images:
    def __init__(self, reader):
        self.reader = reader
        self.remaining = reader.limits.image_bytes
        self.contents = {}
        self.views = {}

    def digest(self, size, inline=None):
        if size > self.remaining:
            return None
        self.remaining -= size
        sha = hashlib.sha256()
        header = bytearray()
        while size:
            n = min(1 << 16, size)
            block = self.reader.read(n) if inline is None else inline[:n]
            if inline is not None:
                inline = inline[n:]
            sha.update(block)
            if len(header) < HEADER_LIMIT:
                header.extend(block)
            size -= n
        return sha.hexdigest(), header

    def inspect(self, image, entry):
        mime = image.get("mimeType")
        if mime is not None:
            require(isinstance(mime, str), "Invalid image MIME type")
        uri = image.get("uri")
        if uri is not None:
            if uri[:5].lower() != "data:":
                entry.update(
                    source="external",
                    uri=uri,
                    status="unknown",
                    reason="URI not resolved",
                )
                return
            entry["source"] = "data"
            prefix, sep, payload = uri.partition(",")
            require(sep and payload, "Malformed image data URI")
            if not prefix.lower().endswith(";base64"):
                raise Unsupported("Only base64 image data URIs supported")
            embedded = prefix[5:].split(";")[0].lower()
            require(mime is None or mime == embedded, "Conflicting image MIME types")
            mime = embedded
            entry["data_mime"] = mime
            if len(payload) > 4 * ((self.remaining + 2) // 3):
                return self.skip(entry)
            try:
                raw = base64.b64decode(payload, validate=True)
            except (ValueError, binascii.Error):
                raise Invalid("Invalid base64 image") from None
            size = len(raw)
            result = self.digest(size, memoryview(raw))
        else:
            index = image["bufferView"]
            entry.update(source="bufferView", view=index)
            require(mime, "Missing bufferView image MIME type")
            address, _, size, stride = self.reader.views[index]
            require(stride is None, "Invalid image stride")
            if address is None:
                entry.update(status="unknown", reason="Image buffer unavailable")
                self.reader.report.issue(
                    "unknown", self.reader.location, entry["reason"]
                )
                return
            if (address, size) in self.views:
                result = (self.views[address, size], None)
            else:
                self.reader.stream.seek(address)
                result = self.digest(size)
                if result:
                    self.views[address, size] = result[0]
        if result is None:
            return self.skip(entry)
        digest, header = result
        entry["sha256"] = digest
        if digest not in self.contents:
            content = dict(bytes=size)
            self.contents[digest] = content
            try:
                fmt, width, height = dimensions(header, size)
                content.update(
                    format=fmt, width=width, height=height, status="measured"
                )
            except (Invalid, Unsupported) as exc:
                content.update(
                    status="invalid" if isinstance(exc, Invalid) else "unsupported",
                    reason=str(exc),
                )
        content = self.contents[digest]
        if content["status"] != "measured":
            if (
                content["status"] == "invalid"
                or mime in ("image/png", "image/jpeg")
                and content["reason"] == "Unrecognized image signature"
            ):
                raise Invalid(content["reason"])
            raise Unsupported(content["reason"])
        require(mime == content["format"], "Image MIME disagrees with signature")
        entry["status"] = "measured"

    def skip(self, entry):
        entry.update(status="skipped", reason="Image byte budget exceeded")
        self.reader.report.issue("skipped", self.reader.location, entry["reason"])


def measure_materials(reader, graph):
    ids = {c["locator"]: c["id"] for c in graph["components"]}
    store = Images(reader)
    used = reader.doc.get("extensionsUsed", [])
    require(
        isinstance(used, list) and all(isinstance(k, str) for k in used),
        "Invalid extensionsUsed",
    )
    result = dict(
        materials=[],
        textures=[],
        images=[],
        contents=store.contents,
        extensions_used=used,
        extensions_required=reader.doc.get("extensionsRequired", []),
    )
    for group in ("materials", "textures", "images"):
        for i, item in enumerate(reader.doc[group]):
            reader.tick()
            path = f"/{group}/{i}"
            reader.location = path
            entry = dict(id=ids[path], locator=path)
            result[group].append(entry)
            try:
                if group == "materials":
                    entry.update(status="measured", **material(item, ids))
                elif group == "textures":
                    source = item.get("source")
                    sampler = item.get("sampler")
                    entry.update(
                        image=ids[f"/images/{source}"] if source is not None else None,
                        sampler=(
                            ids[f"/samplers/{sampler}"] if sampler is not None else None
                        ),
                        extensions=list(obj(item.get("extensions", {}))),
                    )
                    if source is None:
                        raise Unsupported("No core texture source")
                    entry["status"] = "measured"
                else:
                    entry["declared_mime"] = item.get("mimeType")
                    store.inspect(item, entry)
            except (Invalid, Unsupported) as exc:
                status = "invalid" if isinstance(exc, Invalid) else "unsupported"
                entry.update(status=status, reason=str(exc))
                reader.report.issue(status, path, str(exc))
    reader.tick()
    return result
