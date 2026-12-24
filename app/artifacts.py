"""Small, on-demand views of indexed artifacts, never a generic file server."""

import csv
import hashlib
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from PIL import Image

from app import safe

TEXT_LIMIT = 192 * 1024
IMAGE_LIMIT = 12 * 1024**2
PIXEL_LIMIT = 24_000_000
ROW_LIMIT = 150
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".svg"}
TEXT_TYPES = {".md", ".txt", ".yaml", ".yml", ".json", ".geojson", ".html", ".htm"}
Record = dict[str, Any]


def identifier(path: str, info: Any) -> str:
    """Bind a handle to the indexed local file revision."""
    data = (
        f"{path}:{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"
    )
    return hashlib.sha256(data.encode()).hexdigest()[:32]


def _verify_after_read(root: Path, item: Record, fd: int) -> None:
    """Reject in-place edits and path replacements during a descriptor read."""
    path = item["path"]
    if any(
        identifier(path, info) != item["id"] for info in (os.fstat(fd), safe.file_info(root, path))
    ):
        raise ValueError("Stale result")


def fingerprint(root: Path, item: Record) -> str:
    """Read only an explicitly pinned, bounded citation, never bulk originals."""
    path = item["path"]
    if not safe.allowed(path):
        raise ValueError("Private file")
    with safe.opened(root, path) as (fd, info):
        if identifier(path, info) != item["id"] or info.st_size > IMAGE_LIMIT:
            raise ValueError("Unverifiable revision")
        with io.open(fd, "rb", closefd=False) as stream:
            digest = hashlib.sha256(stream.read(IMAGE_LIMIT + 1)).hexdigest()
        _verify_after_read(root, item, fd)
        return digest


def describe(root: Path, path: str, title: str = "", kind: str = "") -> Record:
    """Classify without reading the body, including for large scientific files."""
    if not safe.allowed(path):
        raise ValueError("Private file")
    info = safe.file_info(root, path)
    kind, preview = classify(path, info.st_size, kind)
    return dict(
        id=identifier(path, info),
        path=path,
        title=safe.redact(title or Path(path).name),
        kind=kind or "output",
        size=info.st_size,
        preview=preview,
        modified=datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(),
    )


def classify(path: str, size: int, kind: str = "") -> tuple[str, str]:
    """Derive display capabilities from a declared size without probing the file."""
    suffix = Path(path).suffix.lower()
    preview = "metadata"
    if suffix in IMAGE_TYPES:
        kind = kind or "figure"
        if size <= (2**20 if suffix == ".svg" else IMAGE_LIMIT):
            preview = "image"
    elif suffix == ".csv":
        preview = "csv"
        kind = kind or "table"
    elif suffix in TEXT_TYPES:
        preview = "text"
        if suffix in {".md", ".html", ".htm"}:
            kind = kind or "report"
        if suffix in {".json", ".yaml", ".yml", ".geojson"} and size > TEXT_LIMIT:
            preview = "metadata"
    return kind or "output", preview


def _svg(data: bytes) -> bytes:
    """Keep static plotting primitives, local references and presentation attributes."""
    text = data.decode("utf-8-sig")
    if re.search(r"<!ENTITY|\[\s*<!|<\?xml-stylesheet", text, re.I):
        raise ValueError("Dynamic SVG")
    document = ET.fromstring(text)
    ns = "{http://www.w3.org/2000/svg}"
    if document.tag not in ("svg", ns + "svg"):
        raise ValueError("Not an SVG")
    tags = set(
        "svg g path text tspan defs use symbol line polyline polygon circle ellipse rect clipPath title desc linearGradient radialGradient stop".split()
    )
    attrs = set(
        "x y x1 y1 x2 y2 cx cy r rx ry width height viewBox preserveAspectRatio transform id d fill stroke stroke-width opacity fill-opacity stroke-opacity stroke-dasharray stroke-linejoin stroke-linecap fill-rule text-anchor font-size font-family font-weight points offset stop-color clip-path style".split()
    )
    for node in document.iter():
        for child in list(node):
            if child.tag.removeprefix(ns) not in tags:
                node.remove(child)
        for key, val in list(node.attrib.items()):
            if key in ("href", "{http://www.w3.org/1999/xlink}href") and re.fullmatch(
                r"#[\w.-]+", val
            ):
                continue
            clean = re.sub(r"url\(#[\w.-]+\)", "", val)
            if key not in attrs or re.search(
                r"url|javascript|expression|@|\\|/\*|[<>]", clean, re.I
            ):
                del node.attrib[key]
    return ET.tostring(document, encoding="utf-8")


def _image(data: bytes, suffix: str) -> tuple[bytes, str]:
    """Decode raster data only within fixed dimensions and strip embedded metadata."""
    if suffix == ".svg":
        return _svg(data), "image/svg+xml"
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as image:
        if image.width * image.height > PIXEL_LIMIT:
            raise ValueError("Too many pixels")
        image.thumbnail((2800, 2800))
        output = io.BytesIO()
        # Grayscale alpha and palette transparency often mark unobserved pixels.
        mode = "RGBA" if image.has_transparency_data else "RGB"
        image.convert(mode).save(output, format="PNG")
        return output.getvalue(), "image/png"


def preview(root: Path, item: Record) -> Record | tuple[bytes, str]:
    """Read one bounded preview, verifying identity on the live descriptor."""
    path = item["path"]
    mode = item["preview"]
    if not safe.allowed(path) or mode == "metadata":
        raise ValueError("Unavailable")
    limit = IMAGE_LIMIT if mode == "image" else TEXT_LIMIT
    with safe.opened(root, path) as (fd, info):
        if identifier(path, info) != item["id"]:
            raise ValueError("Stale result")
        with io.open(fd, "rb", closefd=False) as handle:
            data = handle.read(limit + 1)
        _verify_after_read(root, item, fd)
    suffix = Path(path).suffix.lower()
    truncated = len(data) > limit
    if mode == "image":
        if truncated:
            raise ValueError("Changed image")
        return _image(data, suffix)
    text = data[:limit].decode("utf-8-sig", errors="replace")
    if mode == "csv":
        if truncated:
            text = text.rpartition("\n")[0]
        rows: list[list[str]] = []
        blocked = set()
        for row in csv.reader(io.StringIO(text)):
            if len(rows) > ROW_LIMIT:
                truncated = True
                break
            if not rows:
                # Blank export prologues must not bypass header-based redaction.
                if not any(cell.strip() for cell in row):
                    continue
                blocked = {
                    i
                    for i, cell in enumerate(row[:120])
                    if safe.private_key(cell) or safe.SENSITIVE.search(cell)
                }
            rows.append(
                [
                    "[비공개]" if i in blocked else safe.redact(value)
                    for i, value in enumerate(row[:120])
                ]
            )
            truncated = truncated or len(row) > 120
        return {"rows": rows, "truncated": truncated}
    if suffix in {".yaml", ".yml", ".json", ".geojson"}:
        from app.contract import ContractLoader

        decoded = (
            yaml.load(text, Loader=ContractLoader)
            if suffix in {".yaml", ".yml"}
            else json.loads(text)
        )
        text = json.dumps(safe.clean(decoded), ensure_ascii=False, indent=2, allow_nan=False)
    else:
        # Block the whole preview for potential multiline secrets.
        text = safe.redact(text)
    return {"text": text, "truncated": truncated}


def dimensions(root: Path, item: Record) -> dict[str, int]:
    """Read raster header dimensions without materializing original pixels."""
    path = item["path"]
    if (
        item["preview"] != "image"
        or not safe.allowed(path)
        or Path(path).suffix.lower() not in {".png", ".jpg", ".jpeg"}
    ):
        raise ValueError("No raster dimensions")
    with safe.opened(root, path) as (fd, info):
        if identifier(path, info) != item["id"] or info.st_size > IMAGE_LIMIT:
            raise ValueError("Stale result")
        with io.open(fd, "rb", closefd=False) as handle:
            # Metadata chunks can be large. Unusually long headers have no inspector.
            header = handle.read(256 * 1024)
        _verify_after_read(root, item, fd)
    with Image.open(io.BytesIO(header), formats=["JPEG", "PNG"]) as image:
        if image.width * image.height > PIXEL_LIMIT:
            raise ValueError("Too many pixels")
        return {"width": image.width, "height": image.height}
