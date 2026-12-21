"""Fixed local application launchers for a signed-off daily installation."""

import asyncio
import hashlib
import json
import os
import pwd
import re
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
from fastapi import FastAPI, HTTPException, Request

from app import artifacts, control, management, monitor, safe

Record = dict[str, Any]
ACTIONS = ("start", "stop", "restart")
AUTOMATION = ("enable", "disable")
EVENTS = {"ENABLE", "DISABLE", "STARTING", "STOPPING", "RESTART", "FAILED", "ACCEPTED"}


def cycle_summary(value: object) -> Record | None:
    """Return only public, validated fields of a periodic worker observation."""
    if not isinstance(value, dict):
        return None
    phase = value.get("phase")
    outcome = value.get("outcome")
    interval = value.get("interval_seconds")
    when = value.get("at")
    if (
        phase not in ("idle", "busy")
        or outcome not in ("ok", "failed", "pending", "unknown")
        or type(interval) is not int
        or not 0 < interval <= 86400
        or type(value.get("overdue")) is not bool
        or not isinstance(when, str)
    ):
        return None
    try:
        stamp = datetime.fromisoformat(when)
        if stamp.tzinfo is None:
            return None
        at = stamp.astimezone(UTC).isoformat(timespec="seconds")
    except (ValueError, OverflowError):
        return None
    return dict(
        phase=phase, at=at, interval_seconds=interval, outcome=outcome, overdue=value["overdue"]
    )


def confirmed_actions(sample: Record) -> list[str]:
    """Allow only advertised operations on a verified generation with known work."""
    generation = sample.get("generation")
    if not isinstance(generation, str) or not re.fullmatch(r"[\w.:-]{1,128}", generation):
        return []
    advertised = sample.get("actions")
    if not isinstance(advertised, list):
        return []
    if sample.get("status") == "stopped" and not sample.get("owned"):
        return ["start"] if "start" in advertised else []
    if (
        sample.get("owned") is not True
        or type(sample.get("jobs")) is not int
        or sample["jobs"] != 0
        or sample.get("status") not in ("running", "degraded")
    ):
        return []
    return [item for item in ("stop", "restart") if item in advertised]


def verified_source(source: Path, declarations: Record, item: Record) -> tuple[Path, Record]:
    """Resolve a pinned artifact without accepting a browser-supplied file location."""
    record = declarations.get(item["id"])
    if record is None or item["path"] != record["path"] or not safe.allowed(item["path"]):
        raise ValueError("Unregistered result")
    current = artifacts.describe(source, record["path"])
    if (
        current["id"] != record["revision"]
        or artifacts.fingerprint(source, current) != record["sha256"]
    ):
        raise ValueError("Result revision changed")
    return source, current


def _consent() -> bool:
    """Ask at the active Mac console. No credentials or program names enter the script."""
    if sys.platform != "darwin" or os.stat("/dev/console").st_uid != os.getuid():
        return False
    script = (
        'display dialog "이 Mac의 SATGEO Portal에서 등록한 연구 앱의 실행·종료와 자동 시작 설정을 '
        '5분간 허용할까요?" with title "SATGEO Portal" buttons {"취소", "허용"} '
        'default button "취소" cancel button "취소" giving up after 45\n'
        'if gave up of result then return "NO"\nreturn "YES"'
    )
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", script], capture_output=True, timeout=50, check=False
    )
    return result.returncode == 0 and result.stdout.strip() == b"YES"


class Operations(monitor.Monitor):
    """Execute pre-reviewed operator adapters independently from the research reader."""

    def __init__(self, root: Path, local: Path, roster: Record, specs: Record):
        self.local = local
        self.folder = local / "supervision"
        self.base = local.parent.parent
        self.specs = specs
        self.logs: dict[str, list[str]] = {}
        self.dialog = asyncio.Lock()
        self._draining: dict[tuple[str, bool], subprocess.Popen[bytes]] = {}
        approved = []
        for entry in roster["services"]:
            sid = entry["id"]
            if sid not in specs:
                continue
            if (
                entry["type"] != "web"
                or entry.get("host") != "127.0.0.1"
                or entry["observation"] == "blocked"
                or not management.SERVICE.fullmatch(sid)
                or entry.get("port") != specs[sid]["port"]
            ):
                raise ValueError("Invalid local application")
            query = specs[sid].get("query", "")
            if not re.fullmatch(r"(?:[a-zA-Z0-9_-]{1,32}=[a-zA-Z0-9_-]{1,64})?", query):
                raise ValueError("Invalid entry filter")
            entry.update(
                observation="operational",
                url=f"http://127.0.0.1:{entry['port']}/" + ("?" + query if query else ""),
                interval=10,
                timeout=5,
                operational=True,
                allow_popups=specs[sid].get("allow_popups") is True,
            )
            for cap in ("open", "embed"):
                if cap not in entry["capabilities"]:
                    entry["capabilities"].append(cap)
            approved.append(entry)
        if {item["id"] for item in approved} != set(specs):
            raise ValueError("Unknown operator policy")
        super().__init__(root, approved)

    def _receipt(self, sid: str) -> str:
        return hashlib.sha256(json.dumps(self.specs[sid], sort_keys=True).encode()).hexdigest()

    def enabled(self, sid: str) -> bool:
        """Require an explicit per-service choice tied to the deployed launcher."""
        try:
            choice = management.read(self.folder, sid + ".automatic.json")
            return choice.get("enabled") is True and choice.get("policy") == self._receipt(sid)
        except (OSError, ValueError, RecursionError, management.Denied):
            return False

    def _invoke(self, sid: str, action: str, generation: str = "") -> Record:
        """Run only the installed local driver, never a user-defined script or shell."""
        # A hung launcher must not accumulate a new process and reaper on every poll.
        slot = (sid, action == "status")
        previous = self._draining.get(slot)
        if previous is not None:
            if previous.poll() is None:
                raise management.Denied("이전 실행기 응답 대기 중입니다.")
            self._draining.pop(slot, None)
        spec = self.specs[sid]
        entry = spec["entry"]
        if not re.fullmatch(r"live/[a-z0-9_-]+\.py", entry) or entry not in spec["files"]:
            raise management.Denied("실행기 경로를 확인하세요.")
        for name, digest in spec["files"].items():
            path = self.base.joinpath(*safe.parts(name))
            if management._fingerprint(path) != digest:
                raise management.Denied("승인한 실행기 파일이 변경됐습니다.")
        cmd = [sys.executable, "-IB", str(self.base / entry), action]
        if action in ACTIONS:
            cmd.append(generation)
        elif action != "status":
            raise ValueError("Action")
        env = dict(
            HOME=str(Path.home()),
            USER=pwd.getpwuid(os.getuid()).pw_name,
            LOGNAME=pwd.getpwuid(os.getuid()).pw_name,
            PATH=str(Path(sys.executable).parent) + ":/usr/bin:/bin:/usr/sbin:/sbin",
            PYTHONDONTWRITEBYTECODE="1",
            LANG="en_US.UTF-8",
        )
        if "TMPDIR" in os.environ:
            env["TMPDIR"] = os.environ["TMPDIR"]
        proc = subprocess.Popen(
            cmd,
            cwd=self.base / "live",
            env=env,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            out, _ = proc.communicate(timeout=4 if action == "status" else 110)
        except subprocess.TimeoutExpired as exc:
            # Never send a forced termination signal into a service group.
            self._draining[slot] = proc
            threading.Thread(target=proc.communicate, daemon=True).start()
            raise management.Denied("실행기 응답 지연 · 상태 재확인 필요") from exc
        if len(out) > 65536 or proc.returncode != 0:
            raise management.Denied("실행기가 요청을 거부했습니다. 상태와 진행 작업을 확인하세요.")
        data = json.loads(out)
        if not isinstance(data, dict):
            raise ValueError("Invalid state")
        return data

    def _read(self, service: Record) -> Record:
        sid = service["id"]
        start = time.monotonic()
        state = self._invoke(sid, "status")
        status = state["status"]
        if status not in {
            "running",
            "stopped",
            "unknown",
            "degraded",
            "starting",
            "stopping",
            "failed",
            "unreachable",
        }:
            raise ValueError("State")
        actions = confirmed_actions(state)
        listener = monitor._listener(service["port"], 1)
        result: Record = dict(status=status, verified=False, responding=False, embed="blocked")
        owned = state.get("owned") is True
        ready = state.get("ready") is True
        if listener and (listener != state.get("pid") or not owned):
            raise monitor._Unverified("등록한 앱과 포트 소유자가 달라 연결을 차단했습니다.")
        if not listener and (ready or status == "running"):
            raise monitor._Unverified("등록 리스너를 확인할 수 없습니다.")
        if listener:
            proc = psutil.Process(listener)
            if proc.uids().effective != os.getuid() or not any(
                c.status == psutil.CONN_LISTEN
                and c.laddr.ip == "127.0.0.1"
                and c.laddr.port == service["port"]
                for c in proc.net_connections("tcp")
            ):
                raise monitor._Unverified("루프백 소유권 미확인")
            result.update(
                pid=proc.pid,
                verified=True,
                started_at=monitor.process_birth(proc),
                memory_bytes=proc.memory_info().rss,
                cpu_percent=proc.cpu_percent(interval=0.07),
                uptime_seconds=max(0, int(time.time() - monitor.process_birth(proc))),
                responding=ready,
                embed="allowed" if ready and self.specs[sid].get("embed") else "blocked",
            )
            if not proc.is_running() or monitor._listener(service["port"], 1) != listener:
                raise monitor._Unverified("상태 확인 중 실행 세대가 바뀌었습니다.")

        elif status != "stopped":
            actions = []
        if type(state.get("jobs")) is int and state["jobs"] >= 0:
            result["jobs"] = state["jobs"]
        if state.get("engine") in ("ready", "unavailable", "starting"):
            result["engine"] = state["engine"]
        if isinstance(state.get("updated_at"), str):
            result["updated_at"] = safe.redact(state["updated_at"][:64])
        if state.get("children"):
            result["children"] = [
                {"role": safe.redact(str(child.get("role", ""))[:64]), "pid": child["pid"]}
                for child in state["children"][:12]
                if type(child.get("pid")) is int
            ]
        if cycle := cycle_summary(state.get("cycle")):
            result["cycle"] = cycle
        result["_lines"] = [
            safe.redact(line[:250]) for line in state.get("logs", [])[-25:] if isinstance(line, str)
        ]
        result.update(
            latency_ms=round((time.monotonic() - start) * 1000, 1),
            management=dict(
                owned=owned,
                backend="로컬 실행기",
                policy="on_demand",
                automatic=self.enabled(sid),
                reason=safe.redact(str(state.get("message", ""))[:240]),
                generation=state.get("generation") if owned or status == "stopped" else None,
                actions=actions,
            ),
        )
        return result

    async def _probe(self, service: Record) -> Record:
        try:
            # Only publish completed results on the event loop. A timed-out
            # worker thread may finish after a subsequent successful sample.
            result = await asyncio.to_thread(self._read, service)
            sid = service["id"]
            self.logs[sid] = result.pop("_lines", [])
            if result.get("verified"):
                self._processes[sid] = (result["pid"], result["started_at"])
            elif result["status"] == "stopped":
                self._processes.pop(sid, None)
            return result
        except management.Denied as exc:
            raise monitor._Unverified(str(exc)) from exc

    async def _sample(self, service: Record) -> None:
        sid = service["id"]
        last = self._states.get(sid, {}).get("last_healthy")
        await super()._sample(service)
        current = self._states[sid]
        if "management" not in current:
            self.logs.pop(sid, None)
            current["management"] = dict(
                owned=False,
                backend="로컬 실행기",
                policy="on_demand",
                automatic=self.enabled(sid),
                actions=[],
                reason="상태 미확인 · 실행 제어 보류",
            )
        if current.get("verified") and current.get("responding") and current["status"] == "running":
            last = current["checked_at"]
        if last:
            current["last_healthy"] = last

    async def snapshot(self, refresh: bool = False) -> Record:
        await asyncio.gather(*(self._refresh(sid, refresh) for sid in self.specs))
        return await self.cached()

    def _history(self, sid: str) -> list[Record]:
        try:
            events = management.read(self.folder, sid + ".events.json")["events"]
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return []
        if not isinstance(events, list):
            return []
        return [
            {"at": item["at"], "event": item["event"]}
            for item in events[-40:]
            if isinstance(item, dict)
            and isinstance(item.get("event"), str)
            and item["event"] in EVENTS
            and isinstance(item.get("at"), str)
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", item["at"])
        ]

    def _note(self, sid: str, event: str) -> None:
        rows = self._history(sid)
        rows.append({"event": event, "at": datetime.now(UTC).isoformat(timespec="seconds")})
        management.save(self.folder, sid + ".events.json", dict(events=rows[-40:]))

    async def _control_sample(self, sid: str) -> Record:
        """Do not authorize or acknowledge a command from a poll begun earlier."""
        pending = self._pending.get(sid)
        if pending and not pending.done():
            await asyncio.shield(pending)
        return await self.recheck(sid)

    async def operate(
        self, sid: str, action: str, generation: str, request: Request | None = None
    ) -> Record:
        """Re-read identity and admission immediately before the driver's own check."""
        with management.locked(self.folder, sid + ".operation"):
            # Revocation only affects the local startup preference. Never require
            # a working target, or a current process generation, to opt out.
            auth: Record = {}
            if action != "disable":
                current = await self._control_sample(sid)
                auth = current.get("management", {})
                if not generation or auth.get("generation") != generation:
                    raise management.Denied("실행 세대가 달라졌습니다. 상태를 새로 확인하세요.")
            if request is not None:
                control._guard(request, self.local, self.root)
            elif action != "start" or not self.enabled(sid):
                raise management.Denied("자동 시작이 승인되지 않았습니다.")
            if action in AUTOMATION:
                management.save(
                    self.folder,
                    sid + ".automatic.json",
                    dict(enabled=action == "enable", policy=self._receipt(sid)),
                )
                self._note(sid, action.upper())
            else:
                if action not in auth.get("actions", []):
                    raise management.Denied("접수·실행·저장 상태 또는 소유권을 확인하세요.")
                self._note(sid, dict(start="STARTING", stop="STOPPING", restart="RESTART")[action])
                try:
                    result = await asyncio.to_thread(self._invoke, sid, action, generation)
                    if result.get("status") in ("failed", "unknown"):
                        raise management.Denied("정상 전환을 확인할 수 없습니다.")
                except Exception:
                    self._note(sid, "FAILED")
                    raise
                self._note(sid, "ACCEPTED")
            return await self._control_sample(sid)

    async def startup(self) -> None:
        """Start opted-in apps once at portal startup, never on page refresh."""

        async def one(sid: str) -> None:
            if not self.enabled(sid):
                return
            try:
                sample = await self.recheck(sid)
                auth = sample.get("management", {})
                if "start" in auth.get("actions", []):
                    await self.operate(sid, "start", auth["generation"])
            except (OSError, ValueError, KeyError, management.Denied):
                return

        await asyncio.gather(*(one(sid) for sid in self.specs))

    def permits(self, method: str, path: str) -> bool:
        if method == "POST" and path == "/api/control/authorize":
            return True
        for sid in self.specs:
            prefix = f"/api/control/{sid}"
            if method == "GET" and path in (prefix, prefix + "/log"):
                return True
            if method == "POST" and path in {prefix + "/" + op for op in ACTIONS + AUTOMATION}:
                return True
        return False

    def mount(self, app: FastAPI) -> None:
        @app.post("/api/control/authorize")
        async def approve(request: Request) -> Record:
            if (
                request.headers.getlist("origin") != [control.ORIGIN]
                or request.headers.getlist("sec-fetch-site") != ["same-origin"]
                or request.headers.getlist("x-portal-consent") != ["local"]
                or request.headers.get("content-length", "0") != "0"
                or "transfer-encoding" in request.headers
                or request.url.query
                or self.dialog.locked()
            ):
                raise HTTPException(403)
            async with self.dialog:
                try:
                    if await asyncio.to_thread(_consent):
                        return {"capability": management.issue_key(self.folder, self.root)}
                except (OSError, subprocess.SubprocessError, management.Denied):
                    pass
            raise HTTPException(403)

        @app.get("/api/control/{service_id}")
        def events(service_id: str) -> Record:
            if service_id not in self.specs:
                raise HTTPException(403)
            return {"events": self._history(service_id)}

        @app.get("/api/control/{service_id}/log")
        async def log(service_id: str) -> Record:
            if service_id not in self.specs:
                raise HTTPException(403)
            sample = await self.recheck(service_id)
            return {"lines": self.logs.get(service_id, []) if "management" in sample else []}

        @app.post("/api/control/{service_id}/{action}")
        async def execute(request: Request, service_id: str, action: str) -> Record:
            if service_id not in self.specs or action not in ACTIONS + AUTOMATION:
                raise HTTPException(403)
            control._guard(request, self.local, self.root)
            generations = request.headers.getlist("x-portal-generation")
            if len(generations) != 1 or await request.body():
                raise HTTPException(409)
            try:
                return await self.operate(service_id, action, generations[0], request)
            except management.Denied as exc:
                raise HTTPException(409, str(exc)) from None
            except (ValueError, KeyError, OSError, TypeError):
                raise HTTPException(409, "상태 재검증 실패") from None
