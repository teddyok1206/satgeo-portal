"""Serve reviewed scientific inputs without exposing a general file browser."""

import hashlib
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app import artifacts, safe

Record = dict[str, Any]
FORMATS = {
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".csv": "text/csv",
    ".md": "text/plain",
    ".txt": "text/plain",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".mp4": "video/mp4",
    ".svg": "image/svg+xml",
    ".npz": "application/octet-stream",
    ".gz": "application/gzip",
}
MAX_JSON = 8 * 1024 * 1024
CHUNK = 256 * 1024


def interval(value: str, size: int) -> tuple[int, int]:
    """Translate a single browser byte range to a half-open interval."""
    match = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", value)
    if not match or not any(match.groups()):
        raise ValueError("Range required")
    first, last = match.groups()
    start = int(first) if first else max(0, size - int(last))
    end = min(size, int(last) + 1) if first and last else size
    if start >= end:
        raise ValueError("Unavailable interval")
    return start, end


def _revision(path: str, info: os.stat_result, expected: str) -> None:
    if (
        info.st_uid != os.getuid()
        or getattr(info, "st_flags", 0) & 0x40000000
        or artifacts.identifier(path, info) != expected
    ):
        raise ValueError("Stale or offline file")


def _blocks(base: Path, path: str, expected: str, start: int, end: int) -> Iterator[bytes]:
    """Reopen with the same identity, including after a seek or delayed dispatch."""
    with safe.opened(base, path) as (fd, info):
        _revision(path, info, expected)
        while start < end:
            block = os.pread(fd, min(CHUNK, end - start), start)
            if not block:
                raise ValueError("Short asset")
            _revision(path, os.fstat(fd), expected)
            start += len(block)
            yield block


def stream(
    base: Path, path: str, expected: str, request: Request, *, reviewed: bool = False
) -> Response:
    """Only explicitly sealed collections may include raw compressed research files.

    Ordinary experiment JSON is bounded, parsed and checked for private fields.
    Untrusted video and images require a matching binary signature.
    """
    suffix = Path(path).suffix.lower()
    mime = FORMATS[suffix]
    with safe.opened(base, path) as (fd, info):
        _revision(path, info, expected)
        size = info.st_size
        if not reviewed:
            if not safe.allowed(path):
                raise ValueError("Private input")
            if suffix in {".json", ".geojson"}:
                if size > MAX_JSON:
                    raise ValueError("JSON too large")
                raw = os.pread(fd, size, 0)
                _revision(path, os.fstat(fd), expected)
                payload = json.loads(raw)
                if safe.clean(payload) != payload or not isinstance(payload, (list, dict)):
                    raise ValueError("Unsupported JSON")
                return Response(
                    json.dumps(payload, ensure_ascii=False, allow_nan=False), media_type=mime
                )
            header = os.pread(fd, 12, 0)
            if not (
                suffix == ".mp4"
                and header[4:8] == b"ftyp"
                or suffix == ".png"
                and header.startswith(b"\x89PNG\r\n\x1a\n")
                or suffix in {".jpg", ".jpeg"}
                and header.startswith(b"\xff\xd8\xff")
            ):
                raise ValueError("Unsupported input")
    headers = {"Accept-Ranges": "bytes"}
    start, end = 0, size
    status = 200
    if "range" in request.headers:
        try:
            start, end = interval(request.headers["range"], size)
        except ValueError:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        status = 206
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    headers["Content-Length"] = str(end - start)
    return StreamingResponse(
        _blocks(base, path, expected, start, end),
        headers=headers,
        status_code=status,
        media_type=mime,
    )


def reviewed_artifacts(collections: list[Record]) -> set[str]:
    """Collect exact artifact handles declared by the installed analysis modules.

    Only manifests authenticated by the local deployment may opt a revision
    into the same byte stream as a scientific panel. Inputs from user Views
    and research metadata do not participate in this list.
    """
    return {
        handle
        for collection in collections
        for entry in collection["entries"]
        if entry.get("key")
        for view in entry["views"]
        if isinstance(handle := view.get("artifact"), str)
        and re.fullmatch("[a-f0-9]{32}", handle)
        and view.get("src") == "/api/science/" + handle
    }


def _sealed(files: Record, installation: Path, name: str) -> bytes:
    """Load private code only from the operator's separate deployment allowlist."""
    raw = safe.read_bytes(installation / ".local", name.removeprefix(".local/"), 8 * 1024 * 1024)
    if hashlib.sha256(raw).hexdigest() != files[name]:
        raise ValueError("Signature mismatch")
    return raw


class Collection:
    """One offline-built renderer, presentation manifest and revision allowlist."""

    def __init__(self, installation: Path, source: Path, files: Record, name: str):
        if not re.fullmatch("[a-z][a-z0-9-]{0,63}", name):
            raise ValueError("Invalid collection")
        prefix = ".local/collections/" + name
        data = json.loads(_sealed(files, installation, prefix + ".json"))
        if data["schema_version"] != 1 or data["id"] != name:
            raise ValueError("Unknown collection")
        self.code = _sealed(files, installation, prefix + ".mjs")
        self.relative = data["root"]
        self.base = source.joinpath(*safe.parts(self.relative))
        self.notices = data.get("notices", {})
        self.files = data["files"]
        self.entries = data["entries"]
        self.title = data["title"]
        self.name = name
        keys = [e["id"] for e in self.entries]
        if (
            not keys
            or len(set(keys)) != len(keys)
            or any(
                not e["views"] or len({v["id"] for v in e["views"]}) != len(e["views"])
                for e in self.entries
            )
        ):
            raise ValueError("Ambiguous entry or view")

    def connect(self, snapshot: Record, *, lazy: bool = False) -> dict[str, tuple[Path, Record]]:
        """Reconnect only declared common artifacts to pinned, matching originals."""
        bound = {}
        entries = {e["key"]: e for e in self.entries if e.get("key")}
        snapshot["issues"] = [self.notices.get(msg, msg) for msg in snapshot["issues"]]
        for exp in snapshot["experiments"]:
            if exp["key"] not in entries:
                continue
            note = exp.get("snapshot_note")
            if note in self.notices:
                exp["snapshot_note"] = self.notices[note]
                if exp.get("status_note") == note:
                    exp["status_note"] = ""
            sources = {
                v["artifact"]: v["src"] for v in entries[exp["key"]]["views"] if v.get("artifact")
            }
            for item in exp["artifacts"]:
                src = sources.get(item["id"])
                if (
                    not isinstance(src, str)
                    or src not in self.files
                    or not src.startswith("data/")
                    or item["path"] != self.relative + "/" + src
                    or item["preview"] != "metadata"
                ):
                    continue
                if lazy:
                    # The sealed revision is verified by each preview/stream on open.
                    # Do not open any original during startup or an unrelated refresh.
                    if safe.allowed(src):
                        _, mode = artifacts.classify(src, item["size"])
                        item["preview"] = mode
                        bound[item["id"]] = (self.base, dict(item, path=src, id=self.files[src]))
                    continue
                try:
                    live = artifacts.describe(self.base, src)
                except (OSError, ValueError):
                    continue
                if live["id"] != self.files[src] or live["size"] != item["size"]:
                    continue
                item["preview"] = live["preview"]
                bound[item["id"]] = (self.base, live)
        return bound

    def navigation(self) -> Record:
        """Only navigation metadata enters the catalog, never file system paths."""
        return dict(
            id=self.name,
            title=self.title,
            entries=self.entries,
            version=hashlib.sha256(self.code).hexdigest()[:16],
        )

    def read(self, path: str, request: Request) -> Response:
        if not path.startswith("data/") or path not in self.files:
            raise ValueError("Unpublished asset")
        return stream(self.base, path, self.files[path], request, reviewed=True)


def mount(app: FastAPI, collections: dict[str, Collection]) -> None:
    """Use fixed, same-origin routes. A project can never nominate a script URL."""

    @app.get("/api/collections/{name}/renderer.mjs")
    def renderer(name: str) -> Response:
        if name not in collections:
            raise HTTPException(404)
        return Response(collections[name].code, media_type="text/javascript")

    @app.get("/api/collections/{name}/data-root/{path:path}")
    def data(name: str, path: str, request: Request) -> Response:
        try:
            return collections[name].read(path, request)
        except (KeyError, OSError, ValueError):
            raise HTTPException(404) from None
