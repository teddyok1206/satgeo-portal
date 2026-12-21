"""GET-only loopback service with no general-purpose filesystem endpoints."""

import csv
import json
import threading
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image

from app import artifacts, index, registry
from app.monitor import Monitor

HOST = "127.0.0.1"
PORT = 18787
URL = f"http://{HOST}:{PORT}"
DIST = index.PORTAL / "web" / "dist"


class Catalog:
    """Keep an immutable snapshot until the local CLI publishes the next one."""

    def __init__(self, root: Path, cache: Path):
        self.root = root
        self.cache = cache
        self.version: tuple[int, int] | None = None
        self.lock = threading.Lock()
        self.items: dict[str, Any] = {}
        self.raw = b""

    def refresh(self) -> None:
        """Reload once after atomic cache replacement or rebuild if deleted."""
        with self.lock:
            if not self.cache.exists():
                index.rebuild(self.root, self.cache)
            info = self.cache.stat()
            version = (info.st_ino, info.st_mtime_ns)
            if self.version == version:
                return
            raw = self.cache.read_bytes()
            try:
                data = json.loads(raw)
                items = {
                    a["id"]: a
                    for exp in data["experiments"]
                    for result in [exp, *exp["runs"]]
                    for a in result["artifacts"]
                }
            except (ValueError, KeyError, TypeError, RecursionError):
                data = index.rebuild(self.root, self.cache)
                raw = json.dumps(data, ensure_ascii=False).encode()
                items = {
                    a["id"]: a
                    for exp in data["experiments"]
                    for result in [exp, *exp["runs"]]
                    for a in result["artifacts"]
                }
            self.raw, self.items, self.version = raw, items, version


def create_app(
    root: Path = index.ROOT,
    cache: Path | None = None,
    registry_dir: Path | None = registry.DIRECTORY,
) -> FastAPI:
    """Build a loopback-only viewer. Both filesystem paths are operator-controlled."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    catalog = Catalog(
        root, cache or (index.CACHE if root == index.ROOT else index.cache_path(root, "isolated"))
    )
    try:
        roster = registry.load(registry_dir)
    except ValueError:
        roster = {
            "applications": [],
            "services": [],
            "error": "서비스 등록 오류 · validate-services로 확인하세요.",
        }
    frames = (
        " ".join(s["url"].rstrip("/") for s in roster["services"] if "embed" in s["capabilities"])
        or "'none'"
    )
    monitor = Monitor(root, roster["services"])
    service_ids = {s["id"] for s in roster["services"]}

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if (
            host != f"{HOST}:{PORT}"
            or (origin is not None and origin != URL)
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                    "connect-src 'self'; font-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                    f"base-uri 'none'; form-action 'none'; frame-src {frames}"
                )
                if not request.url.path.startswith("/api/")
                else "default-src 'none'; style-src 'unsafe-inline'; sandbox; frame-ancestors 'none'",
            }
        )
        return response

    @app.get("/")
    def home() -> FileResponse:
        return FileResponse(DIST / "index.html")

    @app.get("/assets/{name}")
    def assets(name: str) -> FileResponse:
        if name not in ("app.js", "app.css", "mark.svg"):
            raise HTTPException(404)
        return FileResponse(DIST / name)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {
            "service": "satgeo-portal",
            "version": (index.PORTAL / "VERSION").read_text().strip(),
        }

    @app.get("/api/modules")
    def modules() -> dict[str, Any]:
        from app import views

        return views.registry()

    @app.get("/api/services")
    async def services(refresh: bool = False) -> dict[str, Any]:
        """No client-provided hosts, ports, paths, commands or process IDs."""
        return {**roster, "states": await monitor.snapshot(refresh=refresh)}

    @app.get("/api/services/{service_id}/verify")
    async def verify_service(service_id: str) -> dict[str, Any]:
        """Recheck only the registered endpoint before a user opens a window."""
        if service_id not in service_ids:
            raise HTTPException(404)
        return await monitor.recheck(service_id)

    @app.get("/api/services/{service_id}/log")
    def event_log(service_id: str) -> dict[str, list[str]]:
        service = next((s for s in roster["services"] if s["id"] == service_id), None)
        if not service:
            raise HTTPException(404)
        try:
            return {"lines": registry.log_lines(service)}
        except (OSError, ValueError):
            raise HTTPException(404) from None

    @app.get("/api/catalog")
    def research() -> Response:
        catalog.refresh()
        return Response(catalog.raw, media_type="application/json")

    @app.get("/api/artifacts/{identifier}")
    def preview(identifier: str) -> Response:
        catalog.refresh()
        item = catalog.items.get(identifier)
        if item is None:
            raise HTTPException(404)
        try:
            result = artifacts.preview(root, item)
            if isinstance(result, tuple):
                return Response(result[0], media_type=result[1])
            return JSONResponse(result)
        except (
            ValueError,
            OSError,
            ParseError,
            Image.DecompressionBombError,
            SyntaxError,
            RecursionError,
            csv.Error,
            yaml.YAMLError,
            TypeError,
            OverflowError,
        ):
            raise HTTPException(404, "미리보기를 사용할 수 없습니다.") from None

    return app
