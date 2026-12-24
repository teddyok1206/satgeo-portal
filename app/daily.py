"""Run a pinned research snapshot and its separately approved local display."""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import psutil

from app import api, control, index, management, observation, registry, safe, service, settings
from app.supervisor import Detached

LOCK = settings.LOCAL / "daily.json"
ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    management.Denied,
    management.Disabled,
    psutil.Error,
)


def installed() -> bool:
    """Preserve the read-only mode even if a single installation file goes missing."""
    return LOCK.exists() or (settings.CONFIG / "observation.json").exists()


def verify_installation() -> tuple[dict[str, Any], Detached | None]:
    """Check profile, sources and static files before starting the local viewer.

    Raises:
        ValueError: A path, policy or build is inconsistent with the installation.
    """
    config = json.loads(safe.read_bytes(LOCK.parent, LOCK.name, 65536))
    if (
        settings.ERROR
        or not settings.PRIVATE
        or settings.ADAPTER
        or settings.ROOT != Path(config["root"])
    ):
        raise ValueError("Invalid snapshot root")
    for name, digest in config["files"].items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError("Local installation files only")
        path = settings.PORTAL.joinpath(*Path(name).parts)
        if (
            not path.is_relative_to(settings.PORTAL)
            or path.resolve() != path
            or path.stat().st_size > 16 * 1024 * 1024
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError("Unverified local snapshot")
    if set((settings.CONFIG / "services").iterdir()) != {settings.CONFIG / "services/observe.yaml"}:
        raise ValueError("Unexpected registry entry")
    if index.CACHE.name != config["catalog"] or not index.CACHE.is_file():
        raise ValueError("Missing snapshot")
    port = config["port"]
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("Invalid port")
    api.PORT = port
    control.ORIGIN = api.URL = f"http://127.0.0.1:{port}"
    roster = registry.load(settings.SERVICES)
    profile = observation.Profile(settings.CONFIG, roster, api.URL)
    if config.get("operations") or config.get("collections") or config.get("project_access"):
        if profile.managed_service or config.get("display"):
            raise ValueError("Conflicting application profiles")
        return config, None
    if not profile.managed_service or profile.managed_service["id"] != config["display"]:
        raise ValueError("Invalid display designation")
    return config, Detached(settings.ROOT, profile.managed_service, settings.LOCAL)


def _display(manager: Detached, operation: str) -> int:
    """Operate only on a display whose policy and execution generation are verified."""
    try:
        plan = manager.trusted()
        state = manager._state()
        current = manager._owned(plan, state)
        if operation == "prepare":
            if current is None:
                manager.perform("start")
            return 0
        if operation == "display-stop" and current is not None:
            manager.perform("stop", generation=state["generation"])
            print("표시 서버 정상 종료")
        elif operation == "display-status":
            print("표시 서버", f"PID {current.pid}" if current else "중지")
        return 0
    except (*ERRORS, TimeoutError, AttributeError):
        print(
            "표시 서버는 연결하지 않았습니다. 소유권·실행 정책·포트를 확인하세요.", file=sys.stderr
        )
        return 1


def dispatch(operation: str, args: list[str]) -> int | None:
    """Block producer commands and unrelated service policies at the daily CLI boundary."""
    try:
        if operation == "--help":
            print("일상용 · start / status / stop / restart / doctor / validate-services")
            print("프로젝트 관리 · project-key (직접 연결 설치 전용)")
            print("제어 인증 · control-key (등록된 앱의 제어는 포털에서 실행)")
            return 0
        if operation == "stop":
            return service.control("stop")
        config, manager = verify_installation()
        if operation == "project-key" and config.get("project_access") and not args:
            from app.project_links import Links

            linked = Links(config["project_access"], settings.LOCAL)
            print(management.issue_key(linked.folder, linked.root))
            return 0
        if operation in {"display-stop", "display-status"}:
            if manager is None:
                print("독립 표시 서버를 사용하지 않는 설치입니다.")
                return 0
            return _display(manager, operation)
        if operation == "doctor":
            api.create_app()
            print("고정 색인 · 빌드 · 개인 설정 확인", api.URL)
            return _display(manager, "display-status") if manager else 0
        if operation in {"start", "restart", "status"}:
            if operation == "restart" and service.control("stop"):
                return 1
            if operation == "status":
                if manager:
                    _display(manager, "display-status")
                return service.control("status")
            result = service.control("start")
            if not result and manager:
                _display(manager, "prepare")
            return result
        if (
            manager
            and operation == "trust-service"
            and args
            in (
                [config["display"]],
                [config["display"], "--approve"],
            )
        ):
            return None
        if operation in {
            "control-key",
            "modules",
            "validate-services",
            "audit",
            "--help",
            "_serve",
        }:
            return None
        print(
            "일상 프로필은 연구 읽기 전용입니다. 발번·변경·재색인·미등록 제어가 차단됐습니다.",
            file=sys.stderr,
        )
    except (*ERRORS, AttributeError, RuntimeError):
        print(
            "연동 설정이나 파일 지문이 다릅니다. 기존 연구 폴더는 읽지 않았습니다.", file=sys.stderr
        )
    return 2
