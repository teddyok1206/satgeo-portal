"""Operator-only execution policies and short-lived local authorization."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app import monitor, safe, settings

Record = dict[str, Any]
POLICY = Draft202012Validator(
    json.loads((settings.PORTAL / "schemas/management.schema.json").read_text())
)
SERVICE = re.compile("[a-z][a-z0-9-]{0,62}")


class Disabled(Exception):
    """An explicitly inactive sidecar does not change observation behavior."""


class Denied(Exception):
    """A short, safe reason suitable for a control response."""


def private_dir(directory: Path) -> None:
    """Only operate in a private directory owned by this local account."""
    with safe.directory(directory) as fd:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Denied("제어 폴더 소유권과 권한(700)을 확인하세요.")


@contextlib.contextmanager
def locked(folder: Path, name: str) -> Iterator[None]:
    """Serialize operator approvals, authorization records and process receipts."""
    with safe.directory(folder.parent):
        folder.mkdir(mode=0o700, exist_ok=True)
    private_dir(folder)
    with safe.private_output(folder / (name + ".lock")) as guard:
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Denied("다른 제어 요청을 처리하고 있습니다.") from None
        yield


def read(folder: Path, name: str) -> Record:
    """Read a small regular, local JSON file with unique object keys."""

    def unique(pairs: list[tuple[str, Any]]) -> Record:
        data = dict(pairs)
        if len(pairs) != len(data):
            raise ValueError("duplicate")
        return data

    with safe.opened(folder, name) as (fd, info):
        if info.st_uid != os.getuid() or info.st_mode & 0o022 or info.st_size > 65536:
            raise ValueError("invalid file")
        record = json.loads(os.read(fd, 65537), object_pairs_hook=unique)
    if not isinstance(record, dict):
        raise ValueError("invalid object")
    return record


def save(folder: Path, name: str, data: Record) -> None:
    """Publish an owner-only record without following the old destination."""
    private_dir(folder)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as handle:
        path = Path(handle.name)
        try:
            handle.write(json.dumps(data).encode())
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(path, folder / name)
        finally:
            path.unlink(missing_ok=True)


def issue_key(folder: Path, root: Path) -> str:
    """Return a fresh local capability once. Store only a short-lived verifier."""
    value = secrets.token_urlsafe(32)
    with locked(folder, "session"):
        save(
            folder,
            "session.json",
            {
                "hash": hashlib.sha256(value.encode()).hexdigest(),
                "expires": time.time() + 300,
                "workspace": str(root),
            },
        )
    return value


def authorized(folder: Path, root: Path, value: str) -> bool:
    """Reject absent, expired, rotated and cross-profile credentials."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", value):
        return False
    try:
        private_dir(folder)
        data = read(folder, "session.json")
        return (
            data["workspace"] == str(root)
            and 0 < data["expires"] - time.time() <= 300
            and secrets.compare_digest(hashlib.sha256(value.encode()).hexdigest(), data["hash"])
        )
    except (OSError, ValueError, KeyError, TypeError, RecursionError, Denied):
        return False


def _fingerprint(file: Path, *, executable: bool = False) -> str:
    """Pin a local interpreter or entry script. Conda interpreters may be hardlinked."""
    if not file.is_absolute() or any(
        part.casefold() in {"..", "volumes", "cloudstorage", "mobile documents"}
        for part in file.parts
    ):
        raise Denied("로컬 파일의 정규 경로가 필요합니다.")
    with safe.directory(file.parent) as parent:
        fd = os.open(file.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid not in (os.getuid(), 0)
                or info.st_mode & (0o022 | stat.S_ISUID | stat.S_ISGID)
                or info.st_size > (256 if executable else 4) * 1024**2
                or (executable and not os.access(file, os.X_OK))
                or (not executable and info.st_nlink != 1)
            ):
                raise Denied("실행 파일 또는 진입 파일 권한을 확인하세요.")
            return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Plan:
    """Private launch description. Never serialize this object over HTTP."""

    policy: Record
    command: list[str]
    cwd: Path
    digest: str

    def environment(self) -> dict[str, str]:
        """Construct a minimal environment with operator-selected data references."""
        directory = str(Path(self.command[0]).parent)
        env = {
            "HOME": str(Path.home()),
            "PATH": directory + ":/usr/bin:/bin",
            "PYTHONNOUSERSITE": "1",
            "PYTHONSAFEPATH": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if "module_root" in self.policy:
            env["PYTHONPATH"] = str(self.cwd / self.policy["module_root"])
        for key in self.policy.get("environment_variable_references", []):
            if key not in os.environ:
                raise Denied("필요한 환경 변수 참조를 확인하세요.")
            env[key] = os.environ[key]
        return env


def _entry(cwd: Path, policy: Record, identity: Record) -> list[Path]:
    """Constrain execution to a registered local Python or Node entry point."""
    args = policy["arguments"]
    command = [policy["executable"], *args]
    expected = identity["executable"]
    actual = Path(command[0]).name
    python = bool(monitor.PYTHON.fullmatch(actual))
    if (
        (actual != expected and not (python and expected == "python"))
        or not (python or actual == "node")
        or not monitor._matches_entry(command, identity)
        or any(
            safe.SENSITIVE.search(a) or ".." in a or a.startswith("/") or "://" in a for a in args
        )
    ):
        raise Denied("실행 인자와 서비스 진입점이 일치하지 않습니다.")
    if "module_root" in policy:
        if not python or args[:1] != ["-m"] or identity.get("entry_type") != "module":
            raise Denied("로컬 Python 패키지 진입점이 필요합니다.")
        source = cwd.joinpath(*safe.parts(policy["module_root"]))
        if not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", args[1]):
            raise Denied("등록된 패키지 이름이 필요합니다.")
        return [source / args[1] / file for file in ("__init__.py", "__main__.py")]
    script = args[1] if python and args[0] == "-I" and len(args) > 1 else args[0]
    if script.startswith("-") or not script.endswith(".py" if python else (".js", ".mjs", ".cjs")):
        raise Denied("실행 스크립트가 필요합니다.")
    return [cwd.joinpath(*safe.parts(script))]


class UnsafeJobs(Denied):
    """A registered job runner lacks a compatible atomic shutdown contract."""


def check_jobs(service: Record, policy: Record) -> None:
    """Require operator attestation of the exact worker-side admission protocol."""
    if "jobs" in service["capabilities"]:
        if (
            policy.get("job_drain") != "flock-v1"
            or service["type"] not in ("web", "api")
            or "port" not in service
            or "health" not in service["capabilities"]
            or not service.get("health", {}).get("expected_status")
        ):
            raise UnsafeJobs(
                "jobs 제어에는 상태 응답과 작업 접수 잠금 계약(flock-v1)이 필요합니다."
            )
    elif "job_drain" in policy:
        raise UnsafeJobs("작업 접수 잠금에는 jobs 등록이 필요합니다.")


def plan(root: Path, service: Record, local: Path) -> Plan:
    """Resolve policy against the independent observation record and actual files.

    Raises:
        Denied: A privileged operation is disabled or unsafe.
        OSError: An approved source is no longer available.
        ValueError: A source file or its path is malformed.
    """
    sid = service["id"]
    if not SERVICE.fullmatch(sid):
        raise Denied("등록 ID 오류")
    policy = read(local / "config/management", sid + ".json")
    if (
        not POLICY.is_valid(policy)
        or policy["service_id"] != sid
        or type(policy["schema_version"]) is not int
    ):
        raise Denied("서비스 관리 설정 형식 오류")
    if not policy["management_enabled"]:
        raise Disabled
    check_jobs(service, policy)
    policy.setdefault("execution_backend", "detached")
    policy.setdefault("start_policy", "manual")
    policy.setdefault("restart_policy", "never")
    policy.setdefault("shutdown_seconds", 10)
    scheduled = policy["start_policy"] in ("on_login", "always_on")
    if (
        scheduled != (policy["execution_backend"] == "launchd")
        or (policy["restart_policy"] == "always") != (policy["start_policy"] == "always_on")
        or not {"start", "stop"}.issubset(policy["permissions"])
        or ("restart" in policy["permissions"] and policy["start_policy"] == "run_once")
        or type(policy["shutdown_seconds"]) is not int
        or any(
            not re.fullmatch(r"(?:APP|DATA|MODEL)_[A-Z0-9_]+", k)
            for k in policy.get("environment_variable_references", [])
        )
    ):
        raise Denied("자동 실행 정책, 제어 권한 또는 환경 변수 참조를 확인하세요.")
    args = policy["arguments"]
    for i, arg in enumerate(args):
        flag, eq, value = arg.partition("=")
        if flag in ("--host", "--bind", "--port"):
            expected = str(service.get("port", "")) if flag == "--port" else "127.0.0.1"
            actual = value if eq else args[i + 1] if i + 1 < len(args) else ""
            if not expected or actual != expected:
                raise Denied("등록 포트와 루프백 호스트 인자를 확인하세요.")
    cwd = root.joinpath(*safe.parts(service["cwd"]))
    with safe.directory(cwd) as fd:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise Denied("작업 폴더의 소유권과 쓰기 권한을 확인하세요.")
    scripts = _entry(cwd, policy, service["identity"])
    command = [policy["executable"], *policy["arguments"]]
    evidence = [
        str(cwd),
        info.st_dev,
        info.st_ino,
        policy,
        service,
        _fingerprint(Path(command[0]), executable=True),
        *(_fingerprint(script) for script in scripts),
    ]
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    return Plan(policy, command, cwd, digest)
