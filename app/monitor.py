"""Read-only, demand-driven observations of registered local services."""

import asyncio
import json
import logging
import math
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psutil

from app import safe

Record = dict[str, Any]
BODY_LIMIT = 32 * 1024
HISTORY_LIMIT = 30
ERROR_LIMIT = 5
LSOF = "/usr/sbin/lsof" if sys.platform == "darwin" else "/usr/bin/lsof"
PYTHON = re.compile(r"python(?:3(?:\.\d{1,2})?)?", re.I)


class _Unverified(Exception):
    """A safe, fixed description of an identity or observation failure."""


@dataclass(frozen=True)
class _Process:
    pid: int
    created: float
    listening: bool
    resources: Record


def _listener(port: int, timeout: float) -> int | None:
    """Inspect one port only, refusing multiple owners or incomplete information."""
    if type(port) is not int or not 1024 <= port <= 65535:
        raise _Unverified("등록 포트 오류")
    # -b -w: never stat mounted volumes. One stalled external disk would block every check.
    outcome = subprocess.run(
        [LSOF, "-b", "-w", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if outcome.returncode == 1 and not outcome.stdout and not outcome.stderr:
        return None
    # macOS lsof emits descriptor lines (f16, f17, ...) even for -Fp.
    lines = [line for line in outcome.stdout.splitlines() if not re.fullmatch(rb"f[0-9]+", line)]
    if (
        outcome.returncode
        or outcome.stderr
        or not lines
        or not all(re.fullmatch(rb"p[1-9][0-9]{0,8}", line) for line in lines)
    ):
        raise _Unverified("포트 소유자 확인 불가")
    owners = {int(line[1:]) for line in lines}
    if len(owners) != 1:
        raise _Unverified("등록 포트에 여러 프로세스가 있습니다.")
    return owners.pop()


def _matches_entry(command: list[str], identity: Record) -> bool:
    """Match only the interpreter entry, never an application's option values."""
    args = command[1:]
    target = identity["argument"]
    if PYTHON.fullmatch(identity["executable"]):
        # Only flags known to consume no following argument may precede the entry.
        while args and re.fullmatch(r"-[BEIOPsSu]+", args[0]):
            args = args[1:]
        if args[:1] == ["-m"]:
            if identity.get("entry_type") == "script":
                return False
            if ":" in target:
                return args[1:3] == ["uvicorn", target]
            return not target.endswith(".py") and args[1:2] == [target]
        if ":" in target:
            return (
                len(args) >= 2
                and not args[0].startswith("-")
                and Path(args[0]).name == "uvicorn"
                and args[1] == target
            )
        if identity.get("entry_type") == "module":
            return False
    # Node and Python scripts have exactly one possible script entry position.
    return bool(args) and not args[0].startswith("-") and Path(args[0]).name == target


def process_birth(proc: psutil.Process) -> float:
    """Return a stable epoch for comparison with the original on-disk receipt.

    On Darwin, psutil 7.2.2 offsets create_time() by changes in the boot clock
    since this interpreter started. Its own PID reuse check retains the raw
    kernel birth stamp. Use that exact stamp on the pinned Darwin build only.
    All other builds retain the public timestamp and strict identity checks.
    """
    if sys.platform == "darwin" and psutil.__version__ == "7.2.2":
        identity = getattr(proc, "_ident", None)
        if (
            isinstance(identity, tuple)
            and len(identity) == 2
            and identity[0] == proc.pid
            and isinstance(identity[1], float)
            and math.isfinite(identity[1])
            and identity[1] > 0
        ):
            return identity[1]
    return float(proc.create_time())


def _identify(root: Path, service: Record) -> _Process | None:
    """Verify a specific listening or recorded PID, never enumerate processes."""
    identity = service["identity"]
    owner = _listener(service["port"], service["timeout"]) if "port" in service else None
    pid = owner
    modified = None
    if file := identity.get("pid_file"):
        try:
            before = safe.file_info(root, file)
            raw = safe.read_bytes(root, file, 64).strip()
            after = safe.file_info(root, file)
            if before.st_ino != after.st_ino or before.st_mtime_ns != after.st_mtime_ns:
                raise _Unverified("조회 중 PID 기록이 변경됐습니다.")
            modified = after.st_mtime
        except FileNotFoundError:
            if owner is None:
                return None
            raise _Unverified("프로세스 기록이 없습니다.") from None
        if not re.fullmatch(rb"[1-9][0-9]{0,8}", raw):
            raise _Unverified("프로세스 기록 형식 오류")
        pid = int(raw)
        if owner is not None and pid != owner:
            raise _Unverified("등록 PID와 포트 소유자가 다릅니다.")
    if pid is None:
        return None

    proc = psutil.Process(pid)
    created = process_birth(proc)
    if modified is not None and created > modified:
        raise _Unverified("PID 기록보다 늦게 시작된 프로세스입니다.")
    expected = identity["executable"]
    actual = Path(proc.exe()).name
    python = expected == "python" and PYTHON.fullmatch(actual)
    if (actual != expected and not python) or Path(proc.cwd()) != root / service["cwd"]:
        raise _Unverified("등록한 실행 파일 또는 작업 위치와 다릅니다.")
    if not _matches_entry(proc.cmdline(), identity):
        raise _Unverified("실행 인자가 등록 정보와 다릅니다.")
    resources: Record = {"uptime_seconds": max(0, int(time.time() - created))}
    if "resources" in service["capabilities"]:
        try:
            resources["memory_bytes"] = proc.memory_info().rss
            cpu = proc.cpu_percent(interval=0.05)
            if math.isfinite(cpu):
                resources["cpu_percent"] = round(cpu, 1)
        except psutil.AccessDenied:
            pass
    if not proc.is_running():
        raise _Unverified("확인 중 프로세스가 변경됐습니다.")
    return _Process(pid, created, owner is not None, resources)


def _confirm_owner(service: Record, process: _Process) -> None:
    """Do not publish a healthy result after a port handover or PID reuse."""
    if _listener(service["port"], service["timeout"]) != process.pid or (
        process_birth(psutil.Process(process.pid)) != process.created
    ):
        raise _Unverified("응답 확인 중 포트 소유자가 변경됐습니다.")


def _embedding(response: httpx.Response, origin: str = "http://127.0.0.1:18787") -> str:
    """Classify frame restrictions on the actual web entry response."""
    if not response.is_success or response.headers.get("x-frame-options"):
        return "blocked"
    for policy in response.headers.get_list("content-security-policy", split_commas=True):
        for directive in policy.lower().split(";"):
            fields = directive.split()
            if fields and fields[0] == "frame-ancestors":
                allowed = {"*", "http:", origin, "http://127.0.0.1:*"}
                if not allowed.intersection(fields[1:]):
                    return "blocked"
    return "allowed"


def _unique(items: list[tuple[str, Any]]) -> Record:
    """Reject ambiguous health declarations instead of guessing their intent."""
    result = dict(items)
    if len(items) != len(result):
        raise ValueError
    return result


async def _json_status(response: httpx.Response) -> Record:
    """Read uncompressed health JSON up to a strict byte limit."""
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ValueError
    if int(response.headers.get("content-length", "0")) > BODY_LIMIT:
        raise ValueError
    body = bytearray()
    if response.is_stream_consumed:
        if len(response.content) > BODY_LIMIT:
            raise ValueError
        body.extend(response.content)
    else:
        async for chunk in response.aiter_raw():
            if len(body) + len(chunk) > BODY_LIMIT:
                raise ValueError
            body.extend(chunk)
    status = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(status, dict):
        raise ValueError
    return status


async def _request(client: httpx.AsyncClient, service: Record, process: _Process) -> Record:
    """Use only the declared loopback GET and optional same-origin frame check."""
    port, host, health = service["port"], service["host"], service["health"]
    path = health["path"]
    if host not in ("127.0.0.1", "localhost") or path not in {
        "/",
        "/api/health",
        "/health",
        "/healthz",
        "/status",
    }:
        raise _Unverified("허용되지 않은 상태 조회 대상입니다.")
    base = f"http://127.0.0.1:{port}"
    headers = {"Host": f"{host}:{port}", "Accept-Encoding": "identity"}
    result: Record = {"status": "running", "responding": True}
    origin = service.get("_portal_origin", "http://127.0.0.1:18787")
    embed = service["type"] == "web" and "embed" in service["capabilities"]
    async with client.stream("GET", base + path, headers=headers) as response:
        if not response.is_success:
            result.update(status="degraded", error=f"상태 조회 오류 (HTTP {response.status_code})")
            return result
        if expected := health.get("expected_status"):
            try:
                payload = await _json_status(response)
            except (ValueError, RecursionError, OverflowError):
                result.update(status="degraded", error="상태 응답 크기 또는 형식 오류")
                return result
            if payload.get("status") != expected:
                result.update(
                    status="starting" if payload.get("status") == "starting" else "degraded",
                    error="서비스가 아직 준비되지 않았습니다.",
                )
                return result
            if "jobs" in service["capabilities"] and "active_job_id" in payload:
                job = payload["active_job_id"]
                if job is None:
                    result["jobs"] = 0
                elif (isinstance(job, str) and job.strip()) or (type(job) is int and job >= 0):
                    result["jobs"] = 1
        if embed and path == "/":
            result["embed"] = _embedding(response, origin)
    if embed and path != "/":
        await asyncio.to_thread(_confirm_owner, service, process)
        client.cookies.clear()
        async with client.stream("GET", base + "/", headers=headers) as entry:
            result["embed"] = _embedding(entry, origin)
            if not entry.is_success:
                result.update(status="degraded", error=f"웹 진입 오류 (HTTP {entry.status_code})")
    return result


async def _health(service: Record, process: _Process) -> Record:
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(
            timeout=service["timeout"], trust_env=False, follow_redirects=False
        ) as client:
            result = await _request(client, service, process)
    except httpx.HTTPError:
        result = dict(status="unreachable", responding=False, error="상태 요청 실패")
    result["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
    return result


def confirm_drain(service: Record, generation: str, deadline: float) -> None:
    """Request one bounded, uncached worker acknowledgment under a held gate.

    This is a fresh proof of cooperation, not the mechanism excluding new work.
    No probe-cache fields or general observation tasks are shared with it.
    """
    challenge = secrets.token_hex(16)
    port = service["port"]
    headers = {
        "Host": f"{service['host']}:{port}",
        "Accept-Encoding": "identity",
        "Cache-Control": "no-store",
        "X-Portal-Drain": challenge,
    }
    url = f"http://127.0.0.1:{port}" + service["health"]["path"]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _Unverified("작업 확인 시간 초과")

    async def request() -> bytearray:
        # A per-read socket timeout alone does not bound trickling headers.
        async with asyncio.timeout(remaining):
            body = bytearray()
            async with httpx.AsyncClient(
                timeout=remaining, trust_env=False, follow_redirects=False
            ) as client:
                async with client.stream("GET", url, headers=headers) as response:
                    if (
                        response.status_code != 200
                        or response.headers.get("content-encoding", "identity").lower()
                        != "identity"
                        or int(response.headers.get("content-length", "0")) > BODY_LIMIT
                    ):
                        raise _Unverified("작업 응답 오류")
                    async for chunk in response.aiter_raw():
                        if len(body) + len(chunk) > BODY_LIMIT or time.monotonic() >= deadline:
                            raise _Unverified("작업 응답 만료")
                        body.extend(chunk)
            return body

    try:
        body = asyncio.run(request())
    except TimeoutError:
        raise _Unverified("작업 확인 시간 초과") from None
    status = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
    if (
        not isinstance(status, dict)
        or status.get("status") != service["health"]["expected_status"]
        or status.get("drain_generation") != generation
        or status.get("challenge") != challenge
        or status.get("draining") is not True
        or status.get("active_job_id", False) is not None
    ):
        raise _Unverified("작업 접수 차단과 대기·진행 작업 유무 미확인")


class Monitor:
    """Sample on demand with per-service TTL, coalesced polls and bounded history."""

    def __init__(self, root: Path, services: list[Record]):
        """Accept the prevalidated observe-only registry, not browser parameters."""
        self.root = root
        self.describe: Callable[[str, Record], Record] | None = None
        self._services = {s["id"]: deepcopy(s) for s in services}
        self._states: dict[str, Record] = {}
        self._expires: dict[str, float] = {}
        self._sampled_at: dict[str, float] = {}
        self._pending: dict[str, asyncio.Task[None]] = {}
        self._processes: dict[str, tuple[int, float]] = {}

    async def _probe(self, service: Record) -> Record:
        """Check identity before HTTP and make no assumptions about dependent jobs."""
        if service["permissions"] != ["observe"]:
            raise _Unverified("조회 권한이 없습니다.")
        process = await asyncio.to_thread(_identify, self.root, service)
        if process is None:
            return {"status": "stopped", "verified": False}
        sid = service["id"]
        key = (process.pid, process.created)
        previous = self._processes.get(sid)
        if previous and previous[0] == process.pid and previous != key:
            self._processes.pop(sid)
            raise _Unverified("PID가 재사용되어 확인이 필요합니다.")
        result = dict(
            status="running",
            verified=True,
            pid=process.pid,
            started_at=process.created,
            **process.resources,
        )
        if "port" in service and not process.listening:
            result.update(
                status="starting" if result["uptime_seconds"] < 15 else "degraded",
                error="등록 포트가 열리지 않았습니다.",
            )
        elif (
            process.listening
            and service["type"] in {"web", "api"}
            and "health" in service["capabilities"]
        ):
            result.update(await _health(service, process))
            await asyncio.to_thread(_confirm_owner, service, process)
        self._processes[sid] = key
        return result

    async def _sample(self, service: Record) -> None:
        sid = service["id"]
        old = self._states.get(sid, {})
        previous = self._processes.get(sid)
        try:
            async with asyncio.timeout(service["timeout"]):
                result = await self._probe(service)
        except _Unverified as exc:
            result = dict(status="unknown", verified=False, error=str(exc))
        except (TimeoutError, subprocess.TimeoutExpired):
            result = dict(status="unreachable", verified=False, error="상태 조회 시간 초과")
        except psutil.NoSuchProcess:
            result = dict(status="stopped", verified=False, error="등록한 프로세스가 없습니다.")
        except (psutil.Error, OSError, ValueError, KeyError, TypeError):
            result = dict(
                status="unknown", verified=False, error="프로세스 확인 권한 또는 기록을 확인하세요."
            )
        except Exception as exc:
            # Keep failures of a single platform-specific probe local to its row.
            logging.warning("event=monitor_failed service=%s reason=%s", sid, type(exc).__name__)
            result = dict(status="unknown", verified=False, error="상태 조회 실패")
        if self.describe:
            try:
                result = await asyncio.to_thread(self.describe, sid, result)
            except Exception as exc:
                logging.warning("event=management_unavailable reason=%s", type(exc).__name__)
                result["management"] = {"blocked": True}
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        result["checked_at"] = stamp
        if "port" in service:
            result["port"] = service["port"]
        if "embed" in service["capabilities"]:
            result.setdefault("embed", "unknown")
        sample = {
            k: result[k] for k in ("cpu_percent", "memory_bytes", "latency_ms") if k in result
        }
        history = old.get("history", []) if previous == self._processes.get(sid) else []
        result["history"] = [*history, dict(at=stamp, **sample)][-HISTORY_LIMIT:]
        recent = old.get("errors", [])
        if result.get("error"):
            recent = [stamp + " · " + result["error"], *recent]
        result["errors"] = recent[:ERROR_LIMIT]
        self._states[sid] = result
        self._expires[sid] = time.monotonic() + service["interval"]
        self._sampled_at[sid] = time.time()

    def _fresh(self, sid: str) -> bool:
        """Expire on sleep or a clock rollback even when uptime hardly advanced."""
        elapsed = time.time() - self._sampled_at.get(sid, 0)
        interval = self._services[sid]["interval"]
        return 0 <= elapsed < interval and time.monotonic() < self._expires.get(sid, 0)

    async def _refresh(self, sid: str, force: bool) -> None:
        """Join an active check even if the last cached response has not expired."""
        task = self._pending.get(sid)
        if task is None or task.done():
            if not force and self._fresh(sid):
                return
            task = asyncio.create_task(self._sample(self._services[sid]))
            self._pending[sid] = task
        await asyncio.shield(task)

    async def recheck(self, service_id: str) -> Record:
        """Force a check of just one registered service and return its latest state.

        Raises:
            KeyError: The ID does not belong to the fixed registry.
        """
        await self._refresh(service_id, True)
        return deepcopy(self._states[service_id])

    async def independent(self, service_id: str) -> Record:
        """Never join an operator preflight or action result to a pending UI poll."""
        fresh = Monitor(self.root, [self._services[service_id]])
        fresh.describe = self.describe
        return await fresh.recheck(service_id)

    async def cached(self) -> dict[str, Record]:
        """Revoke stale controls on cached responses without probing any service."""
        originals = self._states.copy()
        states = deepcopy(originals)
        for sid, sample in states.items():
            actions = sample.get("management", {})
            if not self.describe or not actions.get("actions"):
                continue
            observation = {k: v for k, v in sample.items() if k != "management"}
            try:
                current = (await asyncio.to_thread(self.describe, sid, observation)).get(
                    "management", {}
                )
            except Exception as exc:
                logging.warning("event=management_unavailable reason=%s", type(exc).__name__)
                current = {}
            if (
                self._states.get(sid) is not originals[sid]
                or current != actions
                or not self._fresh(sid)
            ):
                # A cached sample may lose actions. Only a fresh probe can add them.
                actions["actions"] = []
                actions["reason"] = current.get("reason", "제어 상태를 다시 확인하세요.")
                originals[sid]["management"] = deepcopy(actions)
        return states

    async def snapshot(self, refresh: bool = False) -> dict[str, Record]:
        """Return observations, sharing in-flight work across concurrent callers.

        Args:
            refresh: Bypass cached completion times for this request.

        Returns:
            A detached mapping of service IDs to sanitized observations.
        """
        await asyncio.gather(*(self._refresh(sid, refresh) for sid in self._services))
        return await self.cached()
