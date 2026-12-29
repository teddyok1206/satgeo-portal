"""Loopback research reader and opt-in service controls with no general-purpose filesystem endpoints."""

import asyncio
import csv
import hashlib
import json
import os
import re
import subprocess
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from xml.etree.ElementTree import ParseError

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image

from app import (
    artifacts,
    browse,
    index,
    library,
    management,
    observation,
    operations,
    planning,
    project_links,
    registry,
    safe,
    science,
    supplement,
)
from app import frames as manuscripts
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
        self.bound: dict[str, tuple[Path, dict[str, Any]]] = {}
        self.reviewed: set[str] = set()
        self.incoming: dict[str, Any] = {}
        self.links: project_links.Links | None = None
        self.applications: list[dict[str, Any]] = []
        self.direct: dict[str, Any] = {}
        self.linked_at: str | None = None
        self.frozen = False
        self.require_cache = False
        self.raw = b""
        self.data: dict[str, Any] = {}
        self.summary = b""
        self.baseline: dict[str, Any] | None = None
        self.extra: Catalog | None = None

    def attach(self, collections: dict[str, science.Collection], extra: "Catalog | None") -> None:
        """Add presentation declarations without changing the pinned index."""
        self.baseline = dict(self.data, collections=[c.navigation() for c in collections.values()])
        if self.links and self.links.migrated:
            self.baseline = supplement.retire(self.baseline, set(self.links.migrated))
            self.items = {
                a["id"]: a
                for exp in self.baseline["experiments"]
                for result in [exp, *exp["runs"]]
                for a in result["artifacts"]
                if a["preview"] != "metadata"
            }
        self.reviewed = science.reviewed_artifacts(self.baseline["collections"])
        for c in collections.values():
            # A missing or invalid opt-in registry must not trigger a legacy source scan.
            self.bound.update(c.connect(self.baseline, lazy=True))
        for exp in self.baseline["experiments"]:
            self.items.update({a["id"]: a for a in exp["artifacts"] if a["id"] in self.bound})
        self.extra = extra
        self._combine(self.baseline)

    def _combine(self, data: dict[str, Any]) -> None:
        if self.links:
            data = dict(
                data,
                projects=[
                    dict(
                        p,
                        frame=self.links.frames_enabled
                        and p["id"] not in self.links.migrated
                        and bool(p.get("direct") or p["id"] in self.links.frame_folders),
                    )
                    for p in data["projects"]
                ],
            )
        data = supplement.connect(data, self.applications)
        self.data = data
        self.raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.summary = (
            browse.compact(data)
            if len(self.raw) > browse.SUMMARY_LIMIT or len(data["experiments"]) > 500
            else self.raw
        )

    def refresh(self) -> None:
        """Use one opened revision for both cache identity and the decoded snapshot."""
        if self.frozen:
            if self.extra is not None and self.baseline is not None:
                with self.lock:
                    try:
                        self.extra.refresh()
                    except (OSError, ValueError, KeyError):
                        return
                    direct = self.links.watcher.engine.latest if self.links else None
                    stamp = direct["indexed_at"] if direct else None
                    if self.extra.version != self.version or self.linked_at != stamp:
                        extra = self.extra.data
                        if self.links and self.links.migrated:
                            extra = supplement.retire(extra, set(self.links.migrated))
                        merged = supplement.merge(self.baseline, extra)
                        self.incoming = (
                            {
                                a["id"]: a
                                for exp in extra["experiments"]
                                for result in [exp, *exp["runs"]]
                                for a in result["artifacts"]
                            }
                            if "snapshot_at" in merged
                            else {}
                        )
                        if self.links:
                            merged["project_links"] = True
                        if direct:
                            if self.links and self.links.migrated:
                                direct = supplement.bookmarks(
                                    direct, self.links.migrated, merged["collections"]
                                )
                            merged, self.direct = supplement.direct(merged, direct)
                        self.linked_at = stamp
                        self._combine(merged)
                        self.version = self.extra.version
            return
        with self.lock:
            for attempt in range(2):
                try:
                    with safe.opened(self.cache.parent, self.cache.name) as (fd, info):
                        version = (info.st_ino, info.st_mtime_ns)
                        if self.version == version:
                            return
                        with os.fdopen(fd, "rb", closefd=False) as stream:
                            raw = stream.read()
                    data = json.loads(raw)
                    if (
                        not isinstance(data["indexed_at"], str)
                        or not all(
                            isinstance(data[k], list)
                            for k in (
                                "projects",
                                "experiments",
                                "issues",
                                "storage",
                                "publications",
                            )
                        )
                        or not all(isinstance(data["graph"][k], list) for k in ("nodes", "edges"))
                    ):
                        raise ValueError("Incomplete snapshot")
                    items = {
                        a["id"]: a
                        for exp in data["experiments"]
                        for result in [exp, *exp["runs"]]
                        for a in result["artifacts"]
                    }
                    summary = (
                        browse.compact(data)
                        if len(raw) > browse.SUMMARY_LIMIT or len(data["experiments"]) > 500
                        else raw
                    )
                    break
                except (
                    FileNotFoundError,
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError,
                    RecursionError,
                ):
                    if attempt or self.require_cache:
                        raise
                    index.rebuild(self.root, self.cache)
            self.raw, self.items, self.version, self.data, self.summary = (
                raw,
                items,
                version,
                data,
                summary,
            )


def create_app(
    root: Path = index.ROOT,
    cache: Path | None = None,
    registry_dir: Path | None = registry.DIRECTORY,
) -> FastAPI:
    """Build a loopback-only viewer. Both filesystem paths are operator-controlled."""
    from app import control, discovery

    catalog = Catalog(
        root, cache or (index.CACHE if root == index.ROOT else index.cache_path(root, "isolated"))
    )
    profile_dir = registry_dir.parent if registry_dir else None
    installed = (index.PORTAL / ".local/daily.json").exists()
    readonly = profile_dir is not None and (profile_dir / "observation.json").is_file()
    deployment: dict[str, Any] = {}
    live: operations.Operations | None = None
    if installed:
        from app import daily

        if (
            not readonly
            or registry_dir != registry.DIRECTORY
            or root != index.ROOT
            or catalog.cache != index.CACHE
        ):
            raise ValueError("Daily snapshot and private registry required")
        deployment, _ = daily.verify_installation()
    if readonly:
        catalog.require_cache = True
        catalog.refresh()
        catalog.frozen = True
        catalog.items = {k: v for k, v in catalog.items.items() if v["preview"] != "metadata"}
    watcher = None if readonly else discovery.Watcher(root, catalog.cache)

    if readonly and deployment.get("incoming") == "incoming":
        # Never point discovery at the frozen study root or its deployment files.
        folder = root / "incoming"
        with safe.directory(folder):
            pass
        catalog.extra = Catalog(folder, index.cache_path(folder, "incoming"))
        catalog.extra.require_cache = True
        watcher = discovery.Watcher(folder, catalog.extra.cache)
        if "project_access" in deployment:
            try:
                catalog.links = project_links.Links(
                    deployment["project_access"], index.PORTAL / ".local"
                )
            except (OSError, ValueError, KeyError, TypeError):
                catalog.data["issues"].append("직접 감시 경로 오류 · 기본 색인만 표시합니다.")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if watcher:
            watcher.start()
        if catalog.links:
            catalog.links.watcher.start()
        startup = asyncio.create_task(live.startup()) if live else None
        try:
            yield
        finally:
            if catalog.links:
                catalog.links.watcher.stop()
            if watcher:
                watcher.stop()
            if startup:
                await startup

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    try:
        roster = registry.load(registry_dir)
    except ValueError:
        roster = {
            "applications": [],
            "services": [],
            "error": "서비스 등록 오류 · validate-services로 확인하세요.",
        }
    profile = observation.Profile(profile_dir, roster, URL) if readonly and profile_dir else None
    if profile and (deployment.get("collections") or catalog.extra):
        collections = {
            name: science.Collection(index.PORTAL, profile.root, deployment["files"], name)
            for name in deployment.get("collections", [])
        }
        catalog.applications = roster["applications"]
        catalog.attach(collections, catalog.extra)
        science.mount(app, collections)
    if catalog.links:
        catalog.links.mount(app, URL, catalog)
    observed: list[str] = []
    if deployment.get("operations") and profile and registry_dir:
        live = operations.Operations(
            root, registry_dir.parent.parent, roster, deployment["operations"]
        )
        live.mount(app)
        observed = [
            s["id"] for s in roster["services"] if s["observation"] in ("process", "health")
        ]
        for sid in observed:
            profile.observer._services[sid]["interval"] = 10
    frames = (
        " ".join(
            s["url"].partition("?")[0].rstrip("/")
            for s in roster["services"]
            if "embed" in s["capabilities"]
        )
        or "'none'"
    )
    monitor = profile.observer if profile else Monitor(root, roster["services"])
    if not profile:
        control.mount(app, root, roster, monitor, registry_dir)
    elif profile.managed_service and registry_dir:
        from app.supervisor import Detached

        managed = profile.managed_service
        observer = profile.observer
        observer.managed = Detached(root, managed, registry_dir.parent.parent)
        control.mount(app, root, {"services": [managed]}, observer, registry_dir)
        describe = observer.describe

        def scoped(sid: str, state: dict[str, Any]) -> dict[str, Any]:
            if sid == managed["id"]:
                checked = describe(sid, state)
                if "management" in checked:
                    return checked
            return observer.describe_only(sid, state)

        observer.describe = scoped
    version = (index.PORTAL / "VERSION").read_text().strip()
    try:
        metadata = json.loads(safe.read_bytes(DIST, "build.json", 4096))
    except (OSError, ValueError):
        metadata = {}
    commit = metadata.get("commit", "unversioned")
    if metadata.get("version") != version:
        commit = "unverified"
    label = profile.version if profile else "local"
    build = f"{version} · {commit[:12]} · {label}"
    if profile:
        roster["observation"]["build"] = build
    roster["build"] = build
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
        if (
            profile
            and not (
                catalog.links
                and request.method == "POST"
                and request.url.path == project_links.ENDPOINT
            )
            and not (request.method == "POST" and library.ACTION.fullmatch(request.url.path))
            and not (live and live.permits(request.method, request.url.path))
            and not profile.permits_control(request.method, request.url.path)
            and (
                request.method != "GET"
                or request.url.path.startswith("/api/control")
                or request.url.path.endswith("/log")
            )
        ):
            return JSONResponse({"detail": "Read-only profile"}, status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; "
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
            "build": build,
            "commit": commit,
            "profile": label,
            **({"mode": "observe"} if profile else {}),
            "version": (index.PORTAL / "VERSION").read_text().strip(),
        }

    @app.get("/api/modules")
    def modules() -> dict[str, Any]:
        from app import views

        return views.registry()

    @app.get("/api/summary-image")
    def summary_image() -> Response:
        if not profile:
            raise HTTPException(404)
        try:
            image = safe.read_bytes(profile.source, "summary.png", 1024 * 1024)
            if hashlib.sha256(image).hexdigest() != profile.public.get("image_hash"):
                raise HTTPException(404)
            return Response(image, media_type="image/png")
        except (OSError, ValueError):
            raise HTTPException(404) from None

    @app.get("/api/services")
    async def services(refresh: bool = False) -> dict[str, Any]:
        """No client-provided hosts, ports, paths, commands or process IDs."""
        if live:
            active, *_ = await asyncio.gather(
                live.snapshot(refresh), *(monitor._refresh(sid, refresh) for sid in observed)
            )
            assert active is not None
            return {**roster, "states": {**(await monitor.snapshot()), **active}}
        return {**roster, "states": await monitor.snapshot(refresh=refresh)}

    @app.get("/api/services/{service_id}/verify")
    async def verify_service(service_id: str) -> dict[str, Any]:
        """Recheck only the registered endpoint before a user opens a window."""
        if service_id not in service_ids:
            raise HTTPException(404)
        if live and service_id in live.specs:
            return await live.recheck(service_id)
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
    def research(request: Request) -> Response:
        catalog.refresh()
        raw = catalog.summary if request.headers.get("x-portal-mode") == "summary" else catalog.raw
        return Response(
            raw,
            media_type="application/json",
            headers={
                "X-Portal-Workspace": hashlib.sha256(str(catalog.cache).encode()).hexdigest()[:16]
            },
        )

    @app.get("/api/project-frames/{pid}")
    def manuscript(pid: str, request: Request) -> Response:
        """Resolve by catalog ID. Never include private text in catalog responses."""
        catalog.refresh()
        if request.headers.get("x-portal-frame") != "read" or request.url.query:
            raise HTTPException(403, "잘못된 원고 요청입니다.")
        if not any(p["id"] == pid and p.get("frame") for p in catalog.data["projects"]):
            raise HTTPException(404, "연결되지 않은 원고입니다.")
        try:
            editable = False
            if catalog.links:
                data = manuscripts.read(*catalog.links.manuscript(pid))
                editable = catalog.links.edit_frames
            elif not readonly and not installed and len(safe.parts(pid)) == 1:
                path = root / "projects" / pid
                with safe.directory(path) as fd:
                    info = os.fstat(fd)
                    if info.st_dev != root.stat().st_dev:
                        raise ValueError("Different volume")
                data = manuscripts.read(path, (info.st_dev, info.st_ino))
            else:
                raise ValueError("Unavailable profile")
        except management.Denied as exc:
            raise HTTPException(409, str(exc)) from None
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            raise HTTPException(
                404, "frame.md의 위치, 권한, UTF-8 인코딩과 크기를 확인하세요."
            ) from None
        etag = '"' + data["revision"] + '"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})
        return JSONResponse(dict(data, editable=editable), headers={"ETag": etag})

    def _planning_folder(pid: str) -> Path:
        if not any(p["id"] == pid and p.get("planning") for p in catalog.data["projects"]):
            raise HTTPException(404, "연결된 기획 자료가 없습니다.")
        return _project_folder(pid)

    def _project_folder(pid: str) -> Path:
        if catalog.links:
            try:
                return catalog.links.project_folder(pid)
            except (OSError, ValueError, KeyError, management.Denied):
                raise HTTPException(404, "프로젝트 경로를 확인할 수 없습니다.") from None
        if not readonly and not installed and len(safe.parts(pid)) == 1:
            path = root / "projects" / pid
            try:
                with safe.directory(path) as fd:
                    if os.fstat(fd).st_dev != root.stat().st_dev:
                        raise ValueError("Different volume")
            except (OSError, ValueError):
                raise HTTPException(404, "프로젝트 경로를 확인할 수 없습니다.") from None
            return path
        raise HTTPException(404, "사용할 수 없는 프로필입니다.")

    @app.get("/api/project-planning/{pid}")
    def project_planning(pid: str, request: Request) -> Response:
        """Read full planning details on demand. Never persist private rationale in catalog."""
        catalog.refresh()
        if request.headers.get("x-portal-planning") != "read" or request.url.query:
            raise HTTPException(403, "잘못된 기획 요청입니다.")
        folder = _planning_folder(pid)
        try:
            data = planning.read_detail(folder, catalog.data["experiments"])
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            raise HTTPException(404, "planning.yaml의 위치, 권한 또는 규격을 확인하세요.") from None
        body = json.dumps(
            data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        etag = '"' + hashlib.sha256(body).hexdigest() + '"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})
        return Response(body, media_type="application/json", headers={"ETag": etag})

    @app.get("/api/project-planning/{pid}/documents/{doc_id}")
    def planning_document(pid: str, doc_id: str, request: Request) -> Response:
        """Serve one declared planning document by server-assigned ID only."""
        catalog.refresh()
        if (
            request.headers.get("x-portal-planning") != "read"
            or request.url.query
            or not re.fullmatch(r"[0-9a-f]{16}", doc_id)
        ):
            raise HTTPException(403, "잘못된 문서 요청입니다.")
        folder = _planning_folder(pid)
        try:
            data = planning.read_document(folder, doc_id)
        except FileNotFoundError:
            raise HTTPException(404, "선언된 문서를 찾을 수 없습니다.") from None
        except ValueError as exc:
            raise HTTPException(403, str(exc)) from None
        except (OSError, UnicodeDecodeError):
            raise HTTPException(404, "문서를 읽을 수 없습니다.") from None
        return JSONResponse(data)

    def _library_folder(pid: str) -> Path:
        # Formerly frozen projects are monitored only. Their files are never listed or opened.
        if not any(p["id"] == pid for p in catalog.data["projects"]) or (
            catalog.links and pid in catalog.links.migrated
        ):
            raise HTTPException(404, "자료실을 사용할 수 없는 프로젝트입니다.")
        return _project_folder(pid)

    def _system_folder(pid: str) -> Path | None:
        """Return the approved system folder that implements this project, if there is one."""
        if not catalog.links or pid not in catalog.links.system_folders:
            return None
        try:
            return catalog.links.system_folder(pid)
        except (OSError, ValueError):
            return None

    @app.get("/api/library/projects/{pid}")
    def library_listing(pid: str, request: Request) -> Response:
        """Scan the library folders on demand. File names never enter the catalog."""
        catalog.refresh()
        if request.headers.get("x-portal-library") != "read" or request.url.query:
            raise HTTPException(403, "잘못된 자료실 요청입니다.")
        try:
            folder = _library_folder(pid)
            return JSONResponse(library.project_listing(folder, _system_folder(pid)))
        except (OSError, ValueError):
            raise HTTPException(404, "자료실 폴더를 읽을 수 없습니다.") from None

    @app.post("/api/library/{kind}/{pid}/{action}/{doc_id}")
    def open_document(
        kind: str, pid: str, action: str, doc_id: str, request: Request
    ) -> dict[str, bool]:
        """Open a listed document on this Mac, from a click in this portal only."""
        headers = request.headers
        if (
            not library.ACTION.fullmatch(request.url.path)
            or headers.getlist("origin") != [URL]
            or headers.getlist("host") != [f"{HOST}:{PORT}"]
            or headers.getlist("sec-fetch-site") != ["same-origin"]
            or headers.getlist("x-portal-library") != [action]
            or headers.get("content-length", "0") != "0"
            or "transfer-encoding" in headers
            or request.url.query
        ):
            raise HTTPException(403, "포털 화면에서 다시 시도하세요.")
        catalog.refresh()
        try:
            folder: Path | None = _library_folder(pid)
            if kind == "systems":
                folder = _system_folder(pid)
            if folder is None:
                raise FileNotFoundError("No approved system folder")
            library.launch(folder, doc_id, reveal=action == "reveal")
        except FileNotFoundError:
            raise HTTPException(404, "파일이 없습니다. 목록을 새로고침하세요.") from None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise HTTPException(
                409, "파일을 열 수 없습니다. 기본 앱과 권한을 확인하세요."
            ) from None
        return {"ok": True}

    @app.get("/api/index")
    def index_status() -> dict[str, Any]:
        catalog.refresh()
        if watcher is None:
            return dict(enabled=False, state="frozen", indexed_at=catalog.data["indexed_at"])
        result = dict(watcher.status(), indexed_at=catalog.data["indexed_at"])
        if catalog.links:
            linked = catalog.links.watcher.status()
            if catalog.links.registry_issue:
                linked.update(state="error", error="프로젝트 등록부 확인 필요 · 직접 감시 중지")
            if linked["error"] or result["state"] == "idle":
                result.update(state=linked["state"], error=linked["error"])
        return result

    @app.post("/api/index/refresh", status_code=202)
    def schedule(request: Request) -> dict[str, bool]:
        if request.headers.get("origin") != URL or request.headers.get("x-portal-refresh") != "1":
            raise HTTPException(403)
        if watcher is None:
            raise HTTPException(403)
        watcher.request()
        return {"scheduled": True}

    @app.get("/api/section")
    def read_section(
        page: str = Query(max_length=32), keys: Annotated[list[str] | None, Query()] = None
    ) -> JSONResponse:
        catalog.refresh()
        return JSONResponse(browse.section(catalog.data, page, keys or []))

    @app.get("/api/experiments")
    def experiments(
        q: str = Query("", max_length=256),
        project: str = "",
        offset: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        files: bool = False,
        kind: str = "",
    ) -> JSONResponse:
        catalog.refresh()
        return JSONResponse(
            browse.search(catalog.data, q, project, offset, limit, files=files, kind=kind)
        )

    @app.get("/api/experiments/{project}/{experiment}")
    def detail(project: str, experiment: str) -> JSONResponse:
        catalog.refresh()
        key = project + "/" + experiment
        for exp in catalog.data["experiments"]:
            if exp["key"] == key:
                return JSONResponse(exp)
        raise HTTPException(404)

    def locate(item: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
        if item["id"] in catalog.bound:
            return catalog.bound[item["id"]]
        if catalog.links and catalog.direct.get(item["id"]) is item:
            return catalog.links.resolve(item), item
        if catalog.extra and item["id"] in catalog.incoming:
            return catalog.extra.root, item
        if live and profile:
            return operations.verified_source(profile.root, deployment.get("originals", {}), item)
        return root, item

    def registered(identifier: str) -> dict[str, Any]:
        if identifier in catalog.direct:
            return catalog.direct[identifier]
        if identifier in catalog.incoming:
            return catalog.incoming[identifier]
        return catalog.items[identifier]

    @app.get("/api/science/{identifier}")
    def scientific_input(identifier: str, request: Request) -> Response:
        catalog.refresh()
        try:
            base, item = locate(registered(identifier))
            # Only the same approved revision in a currently active direct project
            # can supply native analysis bytes. locate() rechecks its grant above.
            reviewed = identifier in catalog.reviewed and catalog.direct.get(identifier) is item
            return science.stream(base, item["path"], item["id"], request, reviewed=reviewed)
        except (KeyError, OSError, ValueError, TypeError, OverflowError, RecursionError):
            raise HTTPException(404) from None

    @app.get("/api/artifacts/{identifier}/dimensions")
    def dimensions(identifier: str) -> JSONResponse:
        catalog.refresh()
        try:
            return JSONResponse(artifacts.dimensions(*locate(registered(identifier))))
        except (ValueError, KeyError, OSError, SyntaxError, Image.DecompressionBombError):
            raise HTTPException(404) from None

    @app.get("/api/artifacts/{identifier}")
    def preview(identifier: str) -> Response:
        catalog.refresh()
        try:
            item = registered(identifier)
            result = artifacts.preview(*locate(item))
            if isinstance(result, tuple):
                return Response(result[0], media_type=result[1])
            return JSONResponse(result)
        except (
            ValueError,
            OSError,
            KeyError,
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
