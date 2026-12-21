"""Allowlisted service descriptors. No control commands, redirects or remote hosts."""

import json
import os
import re
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from app import contract, safe, settings

PORTAL = Path(__file__).resolve().parents[1]
DIRECTORY = settings.SERVICES
SCHEMA = Draft202012Validator(json.loads((PORTAL / "schemas/services.schema.json").read_text()))
Record = dict[str, Any]


def _check_entry(item: Record) -> None:
    """Reject aliases, command syntax and URLs outside the registered port."""
    for key in ("documentation", "cwd", "path"):
        if key in item:
            safe.parts(item[key])
    if "identity" not in item:
        return
    pid = item["identity"].get("pid_file")
    if pid:
        safe.parts(pid)
        if not pid.startswith(item["cwd"] + "/") or not pid.endswith(".pid"):
            raise ValueError("PID 파일은 해당 작업 디렉터리 안에 지정하세요.")
    if "port" in item:
        if item["port"] == 18787 or not item.get("health") or not item.get("host"):
            raise ValueError("포털 예약 포트 또는 확인 경로 오류")
        if "url" in item and item["url"] != f"http://{item['host']}:{item['port']}/":
            raise ValueError("등록 URL이 루프백 포트와 일치하지 않습니다.")
    elif not pid or any(key in item for key in ("host", "url", "health")):
        raise ValueError("포트 없는 프로세스에는 PID 파일이 필요합니다.")
    if "port" in item and (type(item["port"]) is not int or "health" not in item["capabilities"]):
        raise ValueError("포트와 상태 조회 설정을 확인하세요.")
    if "health" in item["capabilities"] and (
        "port" not in item or item["type"] not in ("web", "api")
    ):
        raise ValueError("웹 또는 API 상태 경로가 필요합니다.")
    if set(item["capabilities"]) & {"open", "embed"} and (
        not item.get("url") or item["type"] != "web" or "open" not in item["capabilities"]
    ):
        raise ValueError("화면 주소가 필요합니다.")


def load(directory: Path | None = DIRECTORY) -> Record:
    """Validate every file and cross-reference before any monitoring is allowed.

    Args:
        directory: The portal-managed registry or an isolated test directory.

    Returns:
        Declarative applications and read-only services.

    Raises:
        ValueError: Malformed data, unsafe addresses or ambiguous references.
    """
    if directory is None or (directory == DIRECTORY and not directory.exists()):
        return dict(applications=[], services=[])
    apps: dict[str, Record] = {}
    services: dict[str, Record] = {}
    ports = set()
    try:
        with safe.directory(directory) as fd:
            names = sorted(
                x for x in os.listdir(fd) if x.endswith(".yaml") and not x.startswith(".")
            )
        for name in names:
            data = contract.read_record(directory, name)
            if not SCHEMA.is_valid(data) or safe.clean(data) != data:
                raise ValueError(f"{name} · 서비스 규격 또는 공개 정보 확인 필요")
            for key, target in (("applications", apps), ("services", services)):
                for item in data.get(key, []):
                    _check_entry(item)
                    if item["id"] in target:
                        raise ValueError("등록 ID 중복")
                    if "port" in item:
                        if item["port"] in ports:
                            raise ValueError("서비스 포트 중복")
                        ports.add(item["port"])
                    target[item["id"]] = item
    except (OSError, yaml.YAMLError, TypeError) as exc:
        raise ValueError("서비스 등록 폴더를 안전하게 읽을 수 없습니다.") from exc
    for app in apps.values():
        for kind, name in app.get("signals", {}).items():
            signal = services.get(name, {})
            if signal.get("application_id") != app["id"] or signal.get("type") != kind:
                raise ValueError("운영 신호와 서비스 연결을 확인하세요.")
        web = services.get(app["service_id"], {})
        if (
            web.get("application_id") != app["id"]
            or web.get("type") != "web"
            or (
                "open" not in web.get("capabilities", [])
                and (web.get("url") or not (directory.parent / "observation.json").is_file())
            )
        ):
            raise ValueError("앱의 기본 웹 서비스가 잘못 연결됐습니다.")
    for entry in services.values():
        if "application_id" in entry and entry["application_id"] not in apps:
            raise ValueError("앱 ID 누락")
        if set(entry["dependencies"]) - services.keys() or entry["id"] in entry["dependencies"]:
            raise ValueError("의존 서비스 ID 오류")
    return dict(applications=list(apps.values()), services=list(services.values()))


def log_lines(service: Record, root: Path = settings.LOCAL) -> list[str]:
    """Show only a bounded, structured stream of approved portal-local event codes."""
    if "logs" not in service["capabilities"]:
        raise PermissionError("Not approved")
    raw = safe.read_bytes(root, f"service-logs/{service['id']}.txt", 64 * 1024)
    pattern = re.compile(
        r"[0-9T:Z.+-]{19,35} (INFO|WARN|ERROR) (READY|TIMEOUT|UNAVAILABLE|STOPPED|STARTING|BUSY)"
    )
    return [x for x in raw.decode("utf8").splitlines() if pattern.fullmatch(x)][-20:]
