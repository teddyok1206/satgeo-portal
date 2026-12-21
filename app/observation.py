"""Explicit, per-service observations for a frozen, read-only viewer."""

import asyncio
import json
import os
import time
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

import psutil

from app import monitor, safe

Record = dict[str, Any]


class Observer(monitor.Monitor):
    """Only allow selected GETs after identity checks. Never enumerate other services."""

    def __init__(self, root: Path, services: list[Record], rules: Record, origin: str) -> None:
        super().__init__(root, services)
        self.rules = rules
        self.origin = origin
        self.describe: Callable[[str, Record], Record] = self.describe_only

    def describe_only(self, sid: str, result: Record) -> Record:
        """Do not derive any action from discovery, registry or a healthy response."""
        result["management"] = {
            "blocked": True,
            "actions": [],
            "reason": "관측 전용 · 제어 위임 없음",
        }
        return result

    async def snapshot(self, refresh: bool = False) -> dict[str, Record]:
        """Browser fleet requests read memory only, even with refresh=true."""
        results = deepcopy(self._states)
        for sid, state in results.items():
            # Never keep an old successful health sample marked as current.
            if time.monotonic() >= self._expires.get(sid, 0):
                results[sid] = dict(
                    status="unknown",
                    verified=False,
                    checked_at=state["checked_at"],
                    stale=True,
                    error="마지막 확인이 만료됨 · 개별 확인 필요",
                    history=state["history"],
                    errors=state["errors"],
                    management=state["management"],
                )
        return results

    def _check(self, rule: Record, proc: monitor._Process) -> None:
        target = psutil.Process(proc.pid)
        if target.create_time() != proc.created or target.uids().effective != os.getuid():
            raise monitor._Unverified("동일 사용자와 실행 시각 확인 불가")
        if rule.get("executable") and target.exe() != rule["executable"]:
            raise monitor._Unverified("승인된 실행 환경과 다름")
        if rule.get("entry") and rule["entry"] not in target.cmdline()[1:]:
            raise monitor._Unverified("진입 경로가 다름")
        if rule.get("owner"):
            owner = json.loads(safe.read_bytes(self.root, rule["owner"], 2048))
            if (owner.get("pid"), owner.get("birth")) != (proc.pid, proc.created):
                raise monitor._Unverified("표시 전용 실행 세대가 다름")

    @staticmethod
    def _child(rule: Record, proc: monitor._Process) -> int | None:
        """Return the direct worker only when the approved supervisor still owns it."""
        supervisor = psutil.Process(proc.pid)
        if supervisor.create_time() != proc.created:
            raise monitor._Unverified("감독자 세대가 변경됐습니다.")
        spec = rule["child"]
        matches = []
        for child in supervisor.children(recursive=False):
            try:
                if (
                    child.exe() == rule["executable"]
                    and child.cwd() == spec["cwd"]
                    and child.uids().effective == os.getuid()
                    and spec["entry"] in child.cmdline()[1:3]
                    and child.ppid() == proc.pid
                    and child.is_running()
                ):
                    matches.append(child.pid)
            except psutil.NoSuchProcess:
                continue
        return matches[0] if len(matches) == 1 and supervisor.is_running() else None

    async def _probe(self, service: Record) -> Record:
        sid = service["id"]
        rule = self.rules.get(sid, {})
        mode = rule.get("mode")
        if mode not in ("process", "health", "display") or service["permissions"] != ["observe"]:
            raise monitor._Unverified("접근 보류 · 조회하지 않음")
        proc = await asyncio.to_thread(monitor._identify, self.root, service)
        if proc is None:
            if "port" not in service:
                raise monitor._Unverified("감독 PID 기록 없음 · 실행 여부 미확인")
            return dict(status="stopped", verified=False, error="등록 포트에 리스너 없음")
        await asyncio.to_thread(self._check, rule, proc)
        key = (proc.pid, proc.created)
        previous = self._processes.get(sid)
        if previous and previous[0] == proc.pid and previous != key:
            self._processes.pop(sid, None)
            raise monitor._Unverified("PID 재사용 · 다시 확인 필요")
        result = dict(
            status="running", verified=True, pid=proc.pid, started_at=proc.created, **proc.resources
        )
        if mode == "process":
            if "port" in service:
                result.update(status="unknown", error="프로세스만 확인 · 웹 준비 미검사")
            else:
                result["process_only"] = True
                if rule.get("child"):
                    child = await asyncio.to_thread(self._child, rule, proc)
                    if child is None:
                        result.update(status="unknown", error="감독자만 확인 · 수집기 미확인")
                    else:
                        result["child_pid"] = child
        else:
            if not proc.listening or not rule.get("executable"):
                raise monitor._Unverified("검증된 리스너가 없음")
            if mode == "display" and not rule.get("owner"):
                raise monitor._Unverified("표시 프로세스 소유권 미확인")
            checked = dict(service, _portal_origin=self.origin)
            result.update(await monitor._health(checked, proc))
            await asyncio.to_thread(monitor._confirm_owner, service, proc)
            await asyncio.to_thread(self._check, rule, proc)
        self._processes[sid] = key
        return result


class Profile:
    """Keep source files separate from protected local execution metadata."""

    def __init__(self, folder: Path, roster: Record, origin: str):
        data = json.loads(safe.read_bytes(folder, "observation.json", 65536))
        self.root = Path(data["process_root"])
        if not self.root.is_absolute() or data["version"] != 1 or data["origin"] != origin:
            raise ValueError("Observation profile does not match this listener")
        self.source = folder
        self.public = data["public"]
        self.version = data["build"]
        services = roster["services"]
        if set(data["rules"]) != {s["id"] for s in services}:
            raise ValueError("Unexpected registry")
        for service in services:
            rule = data["rules"][service["id"]]
            if rule["mode"] not in {"health", "process", "display", "blocked"}:
                raise ValueError("Unknown observation mode")
            if rule["mode"] != "display":
                service.pop("url", None)
                service["capabilities"] = [
                    c for c in service["capabilities"] if c not in {"open", "embed", "logs"}
                ]
            elif (
                service.get("host") != "127.0.0.1"
                or not all(rule.get(field) for field in ("owner", "executable", "entry"))
                or service["type"] != "web"
                or "open" not in service["capabilities"]
            ):
                raise ValueError("Display process must belong to the integration profile")
            service["observation"] = rule["mode"]
        self.observer = Observer(self.root, services, data["rules"], origin)
        roster["applications"].extend(self.public.get("archives", []))
        roster["observation"] = dict(
            build=self.version, notes=self.public["notes"], roles=self.public["roles"]
        )
