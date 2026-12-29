"""Opt-in project discovery for the daily profile, separate from app control."""

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import adapters, contract, discovery, frames, management, safe, settings, workflow

Record = dict[str, Any]
ENDPOINT = "/api/project-links"
ACTIONS = {
    "create": "새 프로젝트 생성",
    "register": "기존 프로젝트 연결",
    "pause": "직접 감시 중지",
    "resume": "직접 감시 재개",
    "remove": "프로젝트 연결 해제",
    "save-frame": "논문 초안 저장",
}
LIMIT = 200


class Change(BaseModel):
    """Only a single folder name is accepted. No path or command is client-defined."""

    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["create", "register", "pause", "resume", "remove"]
    project_id: str = Field(min_length=1, max_length=96)
    title: str = Field(default="", max_length=128)
    project_type: str = Field(default="", max_length=64)


def _identity(path: Path) -> tuple[int, int]:
    with safe.directory(path) as fd:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError("Unsafe folder permissions")
        return info.st_dev, info.st_ino


def _confirm(action: str, pid: str) -> bool:
    """Ask for one named operation on the local console. No service privileges."""
    if sys.platform != "darwin" or os.stat("/dev/console").st_uid != os.getuid():
        return False
    script = (
        "on run argv\n"
        'display dialog (item 1 of argv) with title "SATGEO · 프로젝트" buttons {"취소","승인"} '
        'default button "취소" cancel button "취소" giving up after 45\n'
        'if gave up of result then return "NO"\nreturn "YES"\nend run'
    )
    result = subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            script,
            (
                f"논문 초안 저장 · projects/{pid}/frame.md\n현재 원고를 편집한 내용으로 교체합니다."
                if action == "save-frame"
                else f"{ACTIONS[action]} · projects/{pid}\n원본 삭제나 실험 실행은 허용되지 않습니다."
            ),
        ],
        timeout=50,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == b"YES"


class Links:
    """Monitor approved children only. A replacement folder needs fresh approval."""

    def __init__(self, config: Record, local: Path):
        if not isinstance(config, dict) or config.keys() - {
            "root",
            "excluded",
            "create",
            "only",
            "frame_folders",
            "edit_frames",
            "migrated_projects",
            "system_folders",
        }:
            raise ValueError("Invalid workspace policy")
        self.root = settings.local_root(config["root"])
        if self.root == settings.ROOT or self.root.is_relative_to(settings.PORTAL):
            raise ValueError("A separate project root is required")
        self.only = config.get("only")
        if self.only is not None and (
            not isinstance(self.only, list) or not all(isinstance(s, str) for s in self.only)
        ):
            raise ValueError("Invalid allowed project list")
        self.parent = self.root / "projects"
        self.identity = _identity(self.parent)
        if self.identity[0] != _identity(self.root)[0] or self.identity[0] != _identity(local)[0]:
            raise ValueError("Local workspace required")
        self.folder = local / "project-links"
        self.denied = config["excluded"]
        if not isinstance(self.denied, list) or not all(
            isinstance(word, str) and re.fullmatch("[a-z0-9]+", word) for word in self.denied
        ):
            raise ValueError("Invalid project exclusions")
        # Exact folder identities for formerly frozen projects. They can be
        # monitored only, never created or edited through this exception.
        self.migrated: dict[str, int] = config.get("migrated_projects", {})
        if not isinstance(self.migrated, dict) or any(
            not isinstance(pid, str)
            or type(ino) is not int
            or ino <= 0
            or not any(word in pid.replace("-", "") for word in self.denied)
            for pid, ino in self.migrated.items()
        ):
            raise ValueError("Invalid migrated project identity")
        for pid in self.migrated:
            self.check_id(pid)
        self.frames_enabled = "frame_folders" in config or config.get("edit_frames") is True
        self.frame_folders = config.get("frame_folders", {})
        if not isinstance(self.frame_folders, dict) or any(
            not isinstance(pid, str) or type(ino) is not int or ino <= 0
            for pid, ino in self.frame_folders.items()
        ):
            raise ValueError("Invalid manuscript policy")
        if self.frame_folders.keys() & self.migrated.keys():
            raise ValueError("Conflicting project and manuscript grants")
        for pid in self.frame_folders:
            self.check_id(pid)
        # Document library of an independent app. This grants listing and opening files only.
        self.system_folders: dict[str, int] = config.get("system_folders", {})
        if not isinstance(self.system_folders, dict) or any(
            not isinstance(sid, str) or type(ino) is not int or ino <= 0
            for sid, ino in self.system_folders.items()
        ):
            raise ValueError("Invalid system folder policy")
        for sid in self.system_folders:
            self._check_name(sid)
        self.edit_frames = config.get("edit_frames") is True
        self.create = config.get("create") is True
        self.watcher = discovery.Watcher(self.root, local / "catalog-project-links.json")
        self.watcher.engine.scope = self.active
        self.unavailable: set[str] = set()
        self.dialog = asyncio.Lock()
        self.registry_issue = False

    def check_id(self, pid: str) -> None:
        """Reject protected names before any filesystem access to their folders."""
        if self.only is not None and pid not in self.only:
            raise management.Denied("보호 범위이거나 사용할 수 없는 프로젝트 ID입니다.")
        self._check_name(pid)

    def _check_name(self, pid: str) -> None:
        if (
            not workflow.PROJECT.fullmatch(pid)
            or len(pid) > 96
            or (
                pid not in self.migrated
                and any(token in pid.replace("-", "") for token in self.denied)
            )
            or not contract.visible(pid)
            or safe.redact(pid) != pid
            or safe.BLOCKED.search(pid)
        ):
            raise management.Denied("보호 범위이거나 사용할 수 없는 프로젝트 ID입니다.")

    def records(self) -> Record:
        try:
            management.private_dir(self.folder)
            data = management.read(self.folder, "registry.json")
        except FileNotFoundError:
            return {}
        rows = data.get("projects")
        if (
            data.get("version") != 1
            or data.get("parent") != list(self.identity)
            or not isinstance(rows, dict)
            or len(rows) > LIMIT
        ):
            raise ValueError("Invalid registry")
        for pid, rec in rows.items():
            self.check_id(pid)
            if (
                not isinstance(rec, dict)
                or type(rec.get("enabled")) is not bool
                or type(rec.get("inode")) is not int
                or type(rec.get("declared")) is not bool
            ):
                raise ValueError("Invalid registration")
        return rows

    def inspect(self, pid: str) -> Record:
        self.check_id(pid)
        if _identity(self.parent) != self.identity:
            raise ValueError("Project root changed")
        path = self.parent / pid
        dev, ino = _identity(path)
        if pid in self.migrated and self.migrated[pid] != ino:
            raise ValueError("Migrated folder changed")
        if dev != self.identity[0]:
            raise ValueError("Volume changed")
        try:
            meta = contract.read_record(path, "project.yaml")
        except FileNotFoundError:
            if pid in self.migrated:
                raise ValueError("Missing migrated project declaration") from None
            return dict(inode=ino, declared=False, enabled=True)
        title = meta.get("title")
        if (
            type(meta.get("schema_version")) is not int
            or meta["schema_version"] != 1
            or meta.get("project_id") != pid
            or not isinstance(title, str)
            or not title.strip()
            or safe.redact(title) != title
            or len(title) > 512
        ):
            raise management.Denied("project.yaml의 ID, 제목, 버전을 확인하세요.")
        return dict(inode=ino, declared=True, enabled=True)

    def matches(self, pid: str, row: Record) -> bool:
        if row.get("enabled") is not True:
            return False
        try:
            now = self.inspect(pid)
            return row["inode"] == now["inode"] and (not row["declared"] or now["declared"])
        except (*adapters.ERRORS, management.Denied):
            return False

    def active(self) -> tuple[str, ...]:
        try:
            rows = self.records()
            self.registry_issue = False
        except (*adapters.ERRORS, management.Denied):
            self.registry_issue = True
            return ()
        names = tuple(pid for pid, row in rows.items() if self.matches(pid, row))
        self.unavailable = {pid for pid, row in rows.items() if row["enabled"] and pid not in names}
        return names

    def resolve(self, item: Record) -> Path:
        """Deny stale handles immediately, also while a new index is settling."""
        parts = safe.parts(item["path"])
        try:
            if (
                len(parts) > 3
                and parts[0] == "projects"
                and parts[2] == "experiments"
                and self.matches(parts[1], self.records()[parts[1]])
            ):
                return self.root
        except (management.Denied, KeyError):
            pass
        raise ValueError("Source unavailable")

    def edit(self, request: Change, known: set[str]) -> None:
        """Publish a new, exclusive project or change portal-local grants only."""
        pid, action = request.project_id, request.action
        self.check_id(pid)
        with management.locked(self.folder, "registry"):
            rows = self.records()
            if action in ("create", "register"):
                if pid in rows or len(rows) >= LIMIT:
                    raise management.Denied("이미 등록됐거나 등록 한도에 도달했습니다.")
                if action == "create":
                    title = request.title.strip()
                    if not self.create or pid in known or pid in self.migrated:
                        raise management.Denied("생성이 허용되지 않거나 이미 등록된 ID입니다.")
                    if (
                        not title
                        or not title.isprintable()
                        or safe.redact(title) != title
                        or (
                            request.project_type
                            and not re.fullmatch("[a-z][a-z0-9_]*", request.project_type)
                        )
                    ):
                        raise management.Denied("프로젝트 이름과 과제 유형을 확인하세요.")
                    workflow.initialize(
                        self.parent / pid,
                        title,
                        False,
                        project_type=request.project_type,
                        parent_identity=self.identity,
                    )
                try:
                    rows[pid] = self.inspect(pid)
                except FileNotFoundError as exc:
                    raise management.Denied(
                        "지정한 폴더가 없습니다. 프로젝트 ID를 확인하세요."
                    ) from exc
            elif pid not in rows:
                raise management.Denied("등록된 프로젝트가 아닙니다.")
            elif action == "remove":
                del rows[pid]
            else:
                rows[pid]["enabled"] = action == "resume"
                if action == "resume" and not self.matches(pid, rows[pid]):
                    raise management.Denied(
                        "원래 경로와 선언을 확인하세요. 교체한 폴더는 다시 등록하세요."
                    )
            try:
                management.save(
                    self.folder,
                    "registry.json",
                    dict(version=1, parent=list(self.identity), projects=rows),
                )
            except OSError as exc:
                if action == "create":
                    raise management.Denied(
                        "폴더는 생성됐습니다. 등록부를 확인한 뒤 기존 폴더 연결을 사용하세요."
                    ) from exc
                raise
        self.watcher.request()

    def project_folder(self, pid: str) -> Path:
        """Resolve an active linked project folder for read-only planning inspection."""
        self.check_id(pid)
        if _identity(self.parent) != self.identity:
            raise ValueError("Changed project root")
        row = self.records().get(pid)
        if row is None or not self.matches(pid, row):
            raise ValueError("Inactive or replaced project")
        return self.parent / pid

    def system_folder(self, sid: str) -> Path:
        """Resolve a system folder that the deployment approved by name and identity."""
        inode = self.system_folders.get(sid)
        path = self.root / "systems" / sid
        if inode is None or _identity(path) != (self.identity[0], inode):
            raise ValueError("Unapproved or replaced system folder")
        return path

    def manuscript(self, pid: str) -> tuple[Path, tuple[int, int]]:
        """Grant access to one filename independently of experiment discovery."""
        self.check_id(pid)
        if (
            pid in self.migrated
            or not self.frames_enabled
            or _identity(self.parent) != self.identity
        ):
            raise ValueError("Missing manuscript policy or changed project root")
        row = self.records().get(pid)
        inode = self.frame_folders.get(pid)
        if row is not None:
            if not self.matches(pid, row) or (inode and inode != row["inode"]):
                raise ValueError("Inactive or replaced project")
            inode = row["inode"]
        if not inode:
            raise ValueError("No manuscript grant")
        return self.parent / pid, (self.identity[0], inode)

    def _save_frame(self, command: frames.Save) -> Record:
        with management.locked(self.folder, "registry"):
            return dict(frames.save(*self.manuscript(command.project_id), command), editable=True)

    def public(self) -> Record:
        """Expose no absolute paths, device numbers or other project locations."""
        status = self.watcher.status()
        return dict(
            create=self.create,
            interval=status["interval"],
            error=status["error"],
            projects=[
                dict(id=pid, enabled=row["enabled"], missing=pid in self.unavailable)
                for pid, row in self.records().items()
            ],
        )

    def mount(self, app: FastAPI, origin: str, catalog: Any) -> None:
        @app.get(ENDPOINT)
        def listing() -> Record:
            try:
                return self.public()
            except (*adapters.ERRORS, management.Denied):
                raise HTTPException(409, "개인 프로젝트 등록 정보를 확인하세요.") from None

        @app.post(ENDPOINT)
        async def apply(request: Request) -> Record:
            headers = request.headers
            writing = headers.getlist("x-portal-project") == ["save-frame"]
            if writing and not self.edit_frames:
                raise HTTPException(403, "읽기 전용 원고입니다.")
            if (
                headers.getlist("origin") != [origin]
                or headers.getlist("host") != [origin[7:]]
                or headers.getlist("sec-fetch-site") != ["same-origin"]
                or (not writing and headers.getlist("x-portal-project") != ["confirm"])
                or headers.getlist("content-type") != ["application/json"]
                or "transfer-encoding" in headers
                or request.url.query
                or self.dialog.locked()
                or not re.fullmatch("[1-9][0-9]{0,6}", headers.get("content-length", ""))
                or int(headers["content-length"]) > (2 * frames.LIMIT if writing else 2048)
            ):
                raise HTTPException(403, "프로젝트 요청 출처를 확인하세요.")
            try:
                body = await request.body()
                command = (
                    frames.Save.model_validate_json(body)
                    if writing
                    else Change.model_validate_json(body)
                )
                self.check_id(command.project_id)
            except (ValidationError, management.Denied, ValueError):
                raise HTTPException(400, "보호된 범위 또는 잘못된 프로젝트 정보입니다.") from None
            async with self.dialog:
                try:
                    if isinstance(command, frames.Save):
                        catalog.refresh()
                        if not any(
                            p["id"] == command.project_id and p.get("frame")
                            for p in catalog.data["projects"]
                        ):
                            raise HTTPException(404, "연결되지 않은 원고입니다.")
                        self.manuscript(command.project_id)
                    keys = headers.getlist("x-project-key")
                    if keys:
                        ok = len(keys) == 1 and management.authorized(
                            self.folder, self.root, keys[0]
                        )
                    else:
                        ok = await asyncio.to_thread(_confirm, command.action, command.project_id)
                    if not ok:
                        raise HTTPException(
                            403,
                            "Mac에서 승인하거나 ./portal project-key로 발급한 코드를 입력하세요.",
                        )
                    catalog.refresh()
                    if isinstance(command, frames.Save):
                        return await asyncio.to_thread(self._save_frame, command)
                    known = {p["id"].casefold() for p in catalog.data["projects"]}
                    await asyncio.to_thread(self.edit, command, known)
                    return self.public()
                except management.Denied as exc:
                    raise HTTPException(409, str(exc)) from None
                except FileExistsError:
                    raise HTTPException(409, "이미 존재하는 프로젝트입니다.") from None
                except (*adapters.ERRORS, subprocess.SubprocessError):
                    raise HTTPException(
                        409, "기존 폴더와 경로 권한, project.yaml 및 등록 상태를 확인하세요."
                    ) from None
