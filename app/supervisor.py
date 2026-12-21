"""Detached foreground service supervision with durable, scoped ownership receipts."""

import os
import socket
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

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

    def perform(self, action: str, *, generation: str = "") -> None:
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
                or proc.create_time() != state["started"]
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

    def describe(self, observation: Record) -> Record:
        """Overlay transient and failure states without overriding failed identity checks."""
        try:
            plan = self.trusted()
            state = self._state()
            proc = self._owned(plan, state)
        except (FileNotFoundError, management.Disabled):
            return observation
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
            normal = "jobs" not in self.service["capabilities"] or observation.get("jobs") == 0
            if last != "STOPPING" and normal:
                managed["actions"] = [a for a in permissions if a in ("stop", "restart")]
        elif observed == "stopped":
            managed["actions"] = ["start"]
            if last in ("STARTING", "FAILED", "STOP_TIMEOUT", "EXITED", "RESTART"):
                result.update(
                    status="failed", error="실행을 유지하지 못했습니다. 제어 이력을 확인하세요."
                )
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
                        "STOP_TIMEOUT",
                    ):
                        state.pop("pid", None)
                        self._event(state, "FINISHED" if once and code == 0 else "EXITED")
                break
            except Denied:
                time.sleep(0.05)
            except (OSError, ValueError):
                break

    def _start(self, plan: Plan, state: Record) -> None:
        if self._owned(plan, state):
            raise Denied("이미 관리 중인 프로세스입니다.")
        state.pop("pid", None)
        if file := self.service["identity"].get("pid_file"):
            try:
                safe.file_info(self.root, file)
            except FileNotFoundError:
                pass
            else:
                raise Denied("기존 PID 파일을 확인하세요. 자동으로 덮어쓰지 않습니다.")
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
            state.update(pid=child.pid, started=psutil.Process(child.pid).create_time())
            save(self.folder, self.receipt, state)
        except (psutil.Error, OSError, ValueError, Denied):
            # The child has not been reaped; its PID cannot have been reassigned.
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

    def _stop(self, plan: Plan, state: Record, generation: str) -> None:
        proc = self._owned(plan, state)
        if not proc or not generation or generation != state.get("generation"):
            raise Denied("관리 중인 실행이 변경됐습니다. 상태를 다시 조회하세요.")
        state["paused"] = True
        self._event(state, "STOPPING")
        try:
            proc.terminate()
        except psutil.NoSuchProcess:
            pass
        except psutil.Error:
            self._event(state, "STOP_TIMEOUT")
            raise Denied("정상 종료 권한을 확인하세요.") from None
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

    def perform(self, action: str, *, generation: str = "") -> None:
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
                self._stop(plan, state, generation)
            if action in ("start", "restart"):
                if action == "restart":
                    self._event(state, "RESTART")
                    plan = self.trusted()
                self._start(plan, state)
