"""Explicit operator approval, loopback-only service control and optional login policy."""

import argparse
import asyncio
import hashlib
import os
import plistlib
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil
from fastapi import FastAPI, HTTPException, Request

from app import management, registry, safe, settings
from app.management import Denied
from app.monitor import Monitor
from app.supervisor import Detached, Supervisor

Record = dict[str, Any]
ERRORS = (
    management.Disabled,
    ValueError,
    TypeError,
    KeyError,
    OSError,
    psutil.Error,
    RecursionError,
    TimeoutError,
)
ORIGIN = "http://127.0.0.1:18787"


def _guard(request: Request, local: Path, root: Path) -> None:
    """Require both a same-origin browser request and a local operator capability."""
    headers = request.headers
    if (
        headers.getlist("origin") != [ORIGIN]
        or headers.getlist("host") != [ORIGIN[7:]]
        or headers.getlist("sec-fetch-site") != ["same-origin"]
        or "transfer-encoding" in headers
        or headers.get("content-length", "0") != "0"
        or request.url.query
        or len(headers.getlist("x-portal-control")) != 1
        or not management.authorized(local / "supervision", root, headers["x-portal-control"])
    ):
        raise HTTPException(403, "로컬 제어 인증 또는 요청 출처를 확인하세요.")


async def _perform(
    manager: Supervisor,
    monitor: Monitor,
    action: str,
    generation: str,
    authorized: Callable[[], bool] | None = None,
) -> None:
    """Check declared dependencies and active work before invoking the supervisor."""
    service = manager.service
    if service["dependencies"] or "jobs" in service["capabilities"]:
        plan = await asyncio.to_thread(manager.trusted)
        management.check_jobs(service, plan.policy)
    if action != "stop":
        for dependency in service["dependencies"]:
            result = await monitor.independent(dependency)
            if result["status"] != "running" or not result["verified"]:
                raise Denied("의존 서비스의 준비 상태를 먼저 확인하세요.")
    cancelled = threading.Event()

    def active() -> bool:
        return not cancelled.is_set() and (authorized is None or authorized())

    try:
        await asyncio.to_thread(manager.perform, action, generation=generation, active=active)
    except asyncio.CancelledError:
        # Cancelling a to_thread await does not terminate its underlying thread.
        cancelled.set()
        raise


def mount(
    app: FastAPI, root: Path, roster: Record, monitor: Monitor, registry_dir: Path | None
) -> None:
    """Attach control only to a local operator profile, independently of study contents."""
    if (
        registry_dir is None
        or registry_dir.name != "services"
        or registry_dir.parent.name != "config"
    ):
        return
    local = registry_dir.parent.parent
    managers = {
        service["id"]: Detached(root, service, local)
        for service in roster["services"]
        if management.SERVICE.fullmatch(service["id"])
    }
    monitor.describe = lambda sid, state: (
        managers[sid].describe(state) if sid in managers else state
    )

    @app.get("/api/control/{service_id}")
    def history(service_id: str) -> Record:
        manager = managers.get(service_id)
        if manager is None:
            raise HTTPException(404)
        try:
            manager.trusted()
            return {"events": manager.history()}
        except (*ERRORS, Denied, AttributeError):
            raise HTTPException(404) from None

    @app.get("/api/control/{service_id}/log")
    def log(service_id: str) -> Record:
        manager = managers.get(service_id)
        if manager is None:
            raise HTTPException(404)
        try:
            manager.trusted()
            return {"lines": manager.health_log()}
        except (*ERRORS, Denied):
            raise HTTPException(404) from None

    @app.post("/api/control/{service_id}/{action}")
    async def execute(request: Request, service_id: str, action: str) -> Record:
        _guard(request, local, root)
        async for chunk in request.stream():
            if chunk:
                raise HTTPException(400)
        manager = managers.get(service_id)
        if manager is None or action not in ("start", "stop", "restart"):
            raise HTTPException(404)
        if action != "start" and len(request.headers.getlist("x-portal-generation")) != 1:
            raise HTTPException(409, "하나의 실행 세대를 지정하세요.")

        def authorized() -> bool:
            return management.authorized(manager.folder, root, request.headers["x-portal-control"])

        try:
            operation = asyncio.create_task(
                _perform(
                    manager,
                    monitor,
                    action,
                    request.headers.get("x-portal-generation", ""),
                    authorized,
                )
            )
            disconnected = asyncio.ensure_future(request.receive())
            try:
                done, _ = await asyncio.wait(
                    (operation, disconnected), return_when=asyncio.FIRST_COMPLETED
                )
                if operation not in done:
                    raise Denied("요청이 취소됐습니다.")
                await operation
            finally:
                disconnected.cancel()
                operation.cancel()
                await asyncio.gather(operation, disconnected, return_exceptions=True)
            return await monitor.independent(service_id)
        except Denied as error:
            raise HTTPException(409, str(error)) from None
        except ERRORS:
            raise HTTPException(409, "승인 정보와 실행 상태를 다시 확인하세요.") from None


def _agent(manager: Detached) -> Path:
    """Write a private user-agent template without installing it or touching launchd."""
    plan = manager.trusted()
    if plan.policy["execution_backend"] != "launchd" or manager.service["dependencies"]:
        raise Denied("독립 실행형 로그인 정책이 필요합니다.")
    suffix = hashlib.sha256(str(manager.folder).encode()).hexdigest()[:12]
    label = f"local.satgeo.{suffix}.{manager.sid}"
    data: Record = {
        "Label": label,
        "ProgramArguments": [
            sys.executable,
            "-I",
            str(settings.PORTAL / "main.py"),
            "_scheduled",
            manager.sid,
            plan.digest,
        ],
        "RunAtLoad": True,
        "AbandonProcessGroup": True,
        "ProcessType": "Background",
    }
    if plan.policy["start_policy"] == "always_on":
        data["StartInterval"] = 60
    target = manager.folder / (label + ".plist")
    with safe.private_output(target, replace=True) as handle:
        handle.write(plistlib.dumps(data).decode())
    return target


def _cli(args: argparse.Namespace) -> int:
    try:
        if not settings.PRIVATE or settings.SERVICES is None or settings.ERROR:
            raise Denied("개인 연구 프로필이 필요합니다.")
        if args.operation == "control-key":
            print(management.issue_key(settings.LOCAL / "supervision", settings.ROOT))
            return 0
        services = registry.load(settings.SERVICES)["services"]
        service = next((s for s in services if s["id"] == args.service_id), None)
        if service is None:
            raise Denied("등록된 서비스 ID를 확인하세요.")
        manager = Detached(settings.ROOT, service, settings.LOCAL)
        if args.operation == "trust-service":
            plan = management.plan(settings.ROOT, service, settings.LOCAL)
            print(
                f"{manager.sid} · {plan.policy['execution_backend']} · {plan.policy['start_policy']} · {plan.digest[:16]}"
            )
            if args.approve:
                manager.approve(plan.digest)
                print("관리 승인 완료 · 포털에서 서비스 상태를 갱신하세요.")
            else:
                print("승인 전입니다. 실행 설정과 코드를 확인한 후 --approve를 지정하세요.")
        elif args.operation == "service-agent":
            print(_agent(manager))
        elif args.operation == "_scheduled":
            if service["dependencies"] or os.environ.get("SATGEO_ROOT"):
                raise Denied("예상하지 못한 로그인 정책입니다.")
            manager.perform("scheduled", generation=args.digest)
        return 0
    except management.Disabled:
        print("서비스 관리가 비활성화되어 있습니다.", file=sys.stderr)
    except Denied as error:
        print(str(error), file=sys.stderr)
    except ERRORS:
        print("관리 설정, 실행 파일과 소유권을 확인하세요.", file=sys.stderr)
    return 2


def add_commands(commands: Any) -> None:
    """Install operator tools. No CLI command accepts an arbitrary shell command."""
    for name in ("trust-service", "control-key", "service-agent", "_scheduled"):
        parser = commands.add_parser(name)
        if name != "control-key":
            parser.add_argument("service_id")
        if name == "_scheduled":
            parser.add_argument("digest")
        if name == "trust-service":
            parser.add_argument("--approve", action="store_true")
        parser.set_defaults(func=_cli)
