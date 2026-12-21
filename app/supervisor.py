"""Detached foreground service supervision with durable, scoped ownership receipts."""

import asyncio
import contextlib
import fcntl
import os
import re
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import psutil

from app import management, monitor, registry, safe
from app.management import Denied, Plan, locked, read, save

Record = dict[str, Any]
HEALTH_CODES = {
    "running": "READY",
    "degraded": "DEGRADED",
    "unknown": "UNVERIFIED",
    "starting": "STARTING",
    "stopping": "STOPPING",
    "stopped": "STOPPED",
    "failed": "FAILED",
    "unreachable": "UNREACHABLE",
}
EVENTS = (
    "STARTING",
    "STOPPING",
    "STOPPED",
    "STOP_TIMEOUT",
    "STOP_BLOCKED",
    "FAILED",
    "RESTART",
    "PORT_BUSY",
    "FINISHED",
    "EXITED",
)


class Supervisor(Protocol):
    """Contract for a single explicitly trusted service."""

    service: Record

    def trusted(self) -> Plan:
        """Verify policy and ownership before delegated preflight checks."""
        ...

    def perform(
        self, action: str, *, generation: str = "", active: Callable[[], bool] | None = None
    ) -> None:
        """Serialize a start, graceful stop or restart."""
        ...

    def describe(self, observation: Record) -> Record:
        """Return a minimal public management state."""
        ...


def _ensure_port(service: Record) -> None:
    """Refuse to adopt any listener and check loopback availability before spawn."""
    if "port" not in service:
        return
    try:
        port = service["port"]
        if monitor._listener(port, service["timeout"]) is not None:
            raise Denied("등록 포트가 이미 사용 중입니다.")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
    except (OSError, subprocess.TimeoutExpired, monitor._Unverified):
        raise Denied("등록 포트를 단독으로 사용할 수 없습니다.") from None


def _gate_name(sid: str, generation: str) -> str:
    if not re.fullmatch("[a-f0-9]{24}", generation):
        raise Denied("작업 세대 확인 오류")
    return f"{sid}.{generation}.gate"


def _inode(info: os.stat_result) -> list[int]:
    if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
        raise Denied("작업 접수 잠금 권한 오류")
    return [info.st_dev, info.st_ino]


def _idle(result: Record) -> bool:
    """Require an explicit idle result. Missing, false and zero-like values differ."""
    return (
        result.get("status") == "running"
        and result.get("responding") is True
        and type(result.get("jobs")) is int
        and result["jobs"] == 0
    )


def _validate_pid(root: Path, service: Record) -> None:
    """Never replace even a stale PID file. Only the operator can resolve it."""
    if file := service["identity"].get("pid_file"):
        try:
            safe.file_info(root, file)
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            pass
        raise Denied("기존 PID 파일을 확인하세요. 자동으로 덮어쓰지 않습니다.")


class Detached:
    """Launch only approved foreground commands. Never adopt a process by port."""

    def __init__(self, root: Path, service: Record, local: Path):
        self.root, self.service, self.local = root, service, local
        self.folder = local / "supervision"
        self.sid = service["id"]
        self.receipt = self.sid + ".state.json"
        self.approval = self.sid + ".trust.json"

    def approve(self, expected_digest: str | None = None) -> None:
        """Pin policy, observation, workspace, interpreter and entry files locally."""
        with locked(self.folder, self.sid):
            plan = management.plan(self.root, self.service, self.local)
            if expected_digest is not None and plan.digest != expected_digest:
                raise Denied("검토 이후 제어 설정이 변경됐습니다.")
            state = self._state()
            if state.get("pid") and self._owned(plan, state):
                raise Denied("기존 관리 프로세스를 먼저 정상 종료하세요.")
            save(self.folder, self.approval, {"digest": plan.digest})

    def trusted(self) -> Plan:
        """Re-verify the approval immediately before any control operation."""
        if "jobs" in self.service["capabilities"]:
            policy = read(self.local / "config/management", self.sid + ".json")
            if policy.get("management_enabled") is True:
                management.check_jobs(self.service, policy)
        management.private_dir(self.folder)
        pin = read(self.folder, self.approval)
        current = registry.load(self.local / "config/services")
        if self.service not in current["services"]:
            raise Denied("서비스 등록이 변경됐습니다. 포털을 다시 시작하세요.")
        plan = management.plan(self.root, self.service, self.local)
        if pin.get("digest") != plan.digest:
            raise Denied("설정 또는 진입점이 바뀌어 재신뢰가 필요합니다.")
        return plan

    def _state(self) -> Record:
        try:
            return read(self.folder, self.receipt)
        except FileNotFoundError:
            return {}

    def _event(self, state: Record, event: str) -> None:
        assert event in EVENTS
        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        state["history"] = [*state.get("history", []), {"at": stamp, "event": event}][-40:]
        state["last"] = event
        save(self.folder, self.receipt, state)

    def history(self) -> list[Record]:
        """Return only bounded, recognized event codes with UTC timestamps."""
        data = []
        for item in self._state().get("history", [])[-40:]:
            if item.get("event") in EVENTS:
                stamp = datetime.fromisoformat(item["at"])
                data.append({"at": stamp.isoformat(), "event": item["event"]})
        return data

    def health_log(self) -> list[str]:
        """Read only the supervisor's bounded health transitions, never process output."""
        try:
            entries = read(self.folder, self.sid + ".health.json")["events"]
        except FileNotFoundError:
            return []
        return [
            datetime.fromisoformat(stamp).isoformat() + " " + code
            for stamp, code in entries[-30:]
            if code in HEALTH_CODES.values()
        ]

    def _record_health(self, status: str) -> None:
        """Keep at most 30 health changes for this approved service."""
        code = HEALTH_CODES.get(status, "UNVERIFIED")
        try:
            with locked(self.folder, self.sid + ".health"):
                lines = self.health_log()
                if lines and lines[-1].endswith(" " + code):
                    return
                events = [line.split(" ") for line in lines[-29:]]
                events.append([datetime.now(UTC).isoformat(timespec="seconds"), code])
                save(self.folder, self.sid + ".health.json", {"events": events})
        except (OSError, Denied, ValueError, KeyError, TypeError, RecursionError):
            return

    def _owned(self, plan: Plan, state: Record) -> psutil.Process | None:
        """Refuse PID reuse, exec replacement, changed policy or foreign owners."""
        if not state.get("pid"):
            return None
        try:
            proc = psutil.Process(state["pid"])
            if proc.status() == psutil.STATUS_ZOMBIE:
                return None
            if (
                state["digest"] != plan.digest
                or monitor.process_birth(proc) != state["started"]
                or proc.uids().real != os.getuid()
                or proc.uids().effective != os.getuid()
                or proc.exe() != plan.command[0]
                or proc.cmdline() != plan.command
                or Path(proc.cwd()) != plan.cwd
                or os.getsid(proc.pid) != proc.pid
                or not proc.is_running()
            ):
                raise Denied("프로세스 소유권을 재확인할 수 없습니다.")
            return proc
        except (psutil.NoSuchProcess, ProcessLookupError):
            return None

    def _check_gate(self, state: Record, marker: bytes = b"") -> None:
        """Check a generation's current path without changing work admission."""
        try:
            name = _gate_name(self.sid, state["generation"])
            with safe.opened(self.folder, name) as (fd, info):
                if (
                    _inode(info) != state.get("job_gate")
                    or info.st_size != len(marker)
                    or os.read(fd, len(marker) + 1) != marker
                ):
                    raise Denied("작업 접수 잠금이 교체됐거나 닫혀 있습니다.")
        except (KeyError, OSError, TypeError, ValueError):
            raise Denied("작업 접수 잠금을 확인할 수 없습니다.") from None

    def describe(self, observation: Record) -> Record:
        """Overlay transient and failure states without overriding failed identity checks."""
        try:
            plan = self.trusted()
            state = self._state()
            proc = self._owned(plan, state)
        except (FileNotFoundError, management.Disabled):
            return observation
        except management.UnsafeJobs as error:
            return {**observation, "management": {"blocked": True, "reason": str(error)}}
        except (OSError, ValueError, TypeError, psutil.Error, KeyError, Denied, RecursionError):
            return {**observation, "management": {"blocked": True}}
        result = observation.copy()
        permissions = plan.policy["permissions"]
        observed = observation.get("status")
        managed = {
            "backend": plan.policy["execution_backend"],
            "policy": plan.policy["start_policy"],
            "restart": plan.policy["restart_policy"],
            "owned": proc is not None,
            "generation": state.get("generation", "") if proc else "",
            "actions": [],
        }
        result["management"] = managed
        last = state.get("last")
        if proc:
            if last == "STOPPING":
                result.update(status="stopping")
            elif last == "STOP_BLOCKED":
                result.update(
                    status="degraded",
                    error="종료 확인이 중단됐습니다. 서비스 상태와 접수 잠금을 확인하세요.",
                )
            elif last == "STOP_TIMEOUT":
                result.update(
                    status="degraded", error="종료 유예 시간이 지나 프로세스가 유지됐습니다."
                )
            elif observed == "stopped":
                result.update(
                    status="starting" if time.time() - state["started"] < 30 else "degraded"
                )
            elif observation.get("pid") != proc.pid and observation.get("verified"):
                result.update(
                    status="unknown",
                    verified=False,
                    error="등록 서비스와 관리 프로세스가 다릅니다.",
                )
            if "jobs" in self.service["capabilities"]:
                try:
                    self._check_gate(state)
                except Denied as error:
                    managed["reason"] = str(error)
                else:
                    if (
                        result.get("verified") is not True
                        or result.get("pid") != proc.pid
                        or result.get("started_at") != state["started"]
                        or not _idle(result)
                    ):
                        managed["reason"] = (
                            "작업이 없음을 확인할 수 없어 종료와 재시작을 보류합니다."
                        )
            if last != "STOPPING" and "reason" not in managed:
                managed["actions"] = [a for a in permissions if a in ("stop", "restart")]
        else:
            if observed == "stopped" and last in (
                "STARTING",
                "FAILED",
                "STOP_TIMEOUT",
                "EXITED",
                "RESTART",
            ):
                result.update(
                    status="failed", error="실행을 유지하지 못했습니다. 제어 이력을 확인하세요."
                )
            try:
                _validate_pid(self.root, self.service)
            except Denied as exc:
                managed["reason"] = str(exc)
            else:
                if observed == "stopped":
                    managed["actions"] = ["start"]
        if "checked_at" not in observation:
            self._record_health(result["status"])
        return result

    def _reap(self, child: subprocess.Popen, generation: str, once: bool) -> None:
        code = child.wait()
        # Wait briefly if an explicit stop or restart still holds the service lock.
        for _ in range(20):
            try:
                with locked(self.folder, self.sid):
                    state = self._state()
                    if state.get("generation") == generation and state.get("last") in (
                        "STARTING",
                        "STOP_BLOCKED",
                        "STOP_TIMEOUT",
                    ):
                        state.pop("pid", None)
                        self._event(state, "FINISHED" if once and code == 0 else "EXITED")
                break
            except Denied:
                time.sleep(0.05)
            except (OSError, ValueError):
                break

    @contextlib.contextmanager
    def _admission(self, state: Record, env: dict[str, str]) -> Iterator[None]:
        """Publish an admission gate only after durable process ownership exists."""
        if "jobs" not in self.service["capabilities"]:
            yield
            return
        name = _gate_name(self.sid, state["generation"])
        with safe.directory(self.folder) as parent:
            fd = os.open(
                name, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=parent
            )
        with os.fdopen(fd, "rb+") as gate:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            state["job_gate"] = _inode(os.fstat(fd))
            env.update(
                PORTAL_JOB_GATE=str(self.folder / name), PORTAL_GENERATION=state["generation"]
            )
            gate.write(b"starting")
            gate.flush()
            os.fsync(fd)
            yield
            gate.truncate(0)
            os.fsync(fd)

    def _start(self, plan: Plan, state: Record, active: Callable[[], bool] | None = None) -> None:
        if self._owned(plan, state):
            raise Denied("이미 관리 중인 프로세스입니다.")
        state.pop("pid", None)
        _validate_pid(self.root, self.service)
        try:
            _ensure_port(self.service)
        except Denied:
            self._event(state, "PORT_BUSY")
            raise
        # A port owner check may have blocked. Verify the pin again before spawning.
        if self.trusted().digest != plan.digest:
            raise Denied("기동 준비 중 설정이 변경됐습니다.")
        env = plan.environment()
        state.update(paused=False, digest=plan.digest, generation=os.urandom(12).hex())
        with self._admission(state, env):
            if active and not active():
                raise Denied("제어 요청 취소 또는 인증 만료")
            self._event(state, "STARTING")
            try:
                child = subprocess.Popen(
                    plan.command,
                    cwd=plan.cwd,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    close_fds=True,
                )
            except (OSError, ValueError):
                self._event(state, "FAILED")
                raise Denied("서비스를 시작할 수 없습니다.") from None
            try:
                state.update(
                    pid=child.pid, started=monitor.process_birth(psutil.Process(child.pid))
                )
                save(self.folder, self.receipt, state)
            except (psutil.Error, OSError, ValueError, Denied):
                if "jobs" in self.service["capabilities"]:
                    # Failed receipt: admission stays closed. A conforming worker
                    # exits when it sees the abandoned starting marker.
                    threading.Thread(target=child.wait, daemon=True).start()
                else:
                    # This unreaped child PID cannot have been reassigned.
                    child.terminate()
                    child.wait(timeout=10)
                state.pop("pid", None)
                self._event(state, "FAILED")
                raise Denied("관리 프로세스 기록을 저장할 수 없습니다.") from None
        threading.Thread(
            target=self._reap,
            args=(child, state["generation"], plan.policy["start_policy"] == "run_once"),
            daemon=True,
        ).start()

    @contextlib.contextmanager
    def _drain(self, state: Record) -> Iterator[Callable[[], float | None]]:
        """Exclude queued and running jobs across the final proof and SIGTERM.

        Workers must hold separate shared file descriptions across job admission,
        queueing and execution. Failure before commitment releases the exclusive
        lock, restoring admission even if the portal exits unexpectedly.
        """
        if "jobs" not in self.service["capabilities"]:
            yield lambda: None
            return
        generation = state["generation"]
        name = _gate_name(self.sid, generation)
        self._check_gate(state)
        with safe.directory(self.folder) as parent:
            fd = os.open(name, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb+") as gate:

            def verify() -> None:
                self._check_gate(state)
                if _inode(os.fstat(fd)) != state.get("job_gate"):
                    raise Denied("작업 접수 잠금이 교체됐습니다.")

            verify()
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Denied("대기 또는 실행 중인 작업이 있어 종료할 수 없습니다.") from None
            deadline = time.monotonic() + self.service["timeout"]
            try:
                owner = monitor._identify(self.root, self.service)
                if (
                    not owner
                    or not owner.listening
                    or (owner.pid, owner.created) != (state["pid"], state["started"])
                ):
                    raise Denied("작업 서비스의 포트 소유권을 확인할 수 없습니다.")

                # A well-formed challenge alone cannot repair a broken normal
                # health endpoint. Do not reuse a UI sample or open an app here.
                async def confirm_idle() -> None:
                    health = {**self.service, "capabilities": ["health", "jobs"]}
                    async with asyncio.timeout(deadline - time.monotonic()):
                        if not _idle(await monitor._health(health, owner)):
                            raise Denied("작업 상태가 불완전하거나 진행 중입니다.")

                asyncio.run(confirm_idle())
                monitor._confirm_owner(self.service, owner)
                monitor.confirm_drain(self.service, generation, deadline)
                monitor._confirm_owner(self.service, owner)
            except (
                monitor._Unverified,
                TimeoutError,
                httpx.HTTPError,
                ValueError,
                OverflowError,
                RecursionError,
                subprocess.TimeoutExpired,
            ):
                raise Denied("작업 접수 차단과 실행 상태를 확인할 수 없습니다.") from None

            def commit() -> float:
                verify()
                if time.monotonic() >= deadline:
                    raise Denied("작업 종료 확인 만료")
                # Maintain the fence across supervisor crashes and slow exits.
                gate.write(b"closed")
                gate.flush()
                os.fsync(fd)
                return deadline

            yield commit

    def _stop(
        self, plan: Plan, state: Record, generation: str, active: Callable[[], bool] | None = None
    ) -> None:
        proc = self._owned(plan, state)
        if not proc or not generation or generation != state.get("generation"):
            raise Denied("관리 중인 실행이 변경됐습니다. 상태를 다시 조회하세요.")
        with self._drain(state) as commit:
            if self.trusted().digest != plan.digest or self._owned(plan, state) != proc:
                raise Denied("종료 준비 중 등록 또는 실행이 변경됐습니다.")
            if self._state() != state and state.get("pid"):
                raise Denied("종료 준비 중 실행 기록이 변경됐습니다.")
            if active and not active():
                raise Denied("제어 요청 취소 또는 인증 만료")
            state["paused"] = True
            self._event(state, "STOPPING")
            try:
                expires = commit()
                if (
                    self.trusted().digest != plan.digest
                    or self._state() != state
                    or (active and not active())
                    or self._owned(plan, state) != proc
                    or (expires is not None and time.monotonic() >= expires)
                ):
                    raise Denied("종료 직전 승인 또는 실행 상태가 변경됐습니다.")
                if expires is not None:
                    self._check_gate(state, b"closed")
                proc.terminate()
            except (Denied, OSError, ValueError, management.Disabled, psutil.Error):
                if self._state() == state:
                    self._event(state, "STOP_BLOCKED")
                raise Denied("종료 중단 · 실행 상태와 작업 접수 잠금을 확인하세요.") from None
        deadline = time.monotonic() + plan.policy["shutdown_seconds"]
        while proc.is_running():
            try:
                if proc.status() == psutil.STATUS_ZOMBIE:
                    break
            except psutil.NoSuchProcess:
                break
            if time.monotonic() >= deadline:
                self._event(state, "STOP_TIMEOUT")
                raise Denied("종료 유예 시간 초과 · 강제 종료하지 않았습니다.")
            time.sleep(0.05)
        state.pop("pid", None)
        self._event(state, "STOPPED")

    def perform(
        self, action: str, *, generation: str = "", active: Callable[[], bool] | None = None
    ) -> None:
        """Run a serialized control transaction. Scheduled runs respect manual stops."""
        with locked(self.folder, self.sid):
            plan = self.trusted()
            state = self._state()
            if action == "scheduled":
                if plan.policy["execution_backend"] != "launchd" or generation != plan.digest:
                    raise Denied("예약 실행 권한이 없습니다.")
                if state.get("paused") or self._owned(plan, state):
                    return
                action = "start"
            if action not in plan.policy["permissions"]:
                raise Denied("허용되지 않은 동작입니다.")
            if action in ("stop", "restart"):
                self._stop(plan, state, generation, active)
            if action in ("start", "restart"):
                if action == "restart":
                    self._event(state, "RESTART")
                    if self.trusted().digest != plan.digest:
                        raise Denied("재시작 중 설정 변경 · 새 실행을 보류합니다.")
                # Once a restart commits SIGTERM, complete that accepted command
                # under the same policy even if the requesting browser leaves.
                self._start(plan, state, active if action == "start" else None)
