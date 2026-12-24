"""Bounded project manuscript access. Never accept paths, HTML or remote resources."""

import ctypes
import fcntl
import hashlib
import os
import stat
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app import management, safe

NAME = "frame.md"
LIMIT = 512 * 1024
CONFLICT = "다른 작성자가 원고를 변경했습니다. 편집 내용을 복사하고 최신 원고를 확인하세요."


class Save(BaseModel):
    """An explicit, versioned edit, never a create or an arbitrary file operation."""

    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["save-frame"]
    project_id: str = Field(min_length=1, max_length=96)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    text: str = Field(max_length=LIMIT)


def _validate(text: str) -> bytes:
    raw = text.encode("utf-8")
    if len(raw) > LIMIT or "\x00" in text:
        raise management.Denied("512 KiB 이하의 UTF-8 Markdown 원고만 지원합니다.")
    if safe.redact(text) != text:
        raise management.Denied("민감 정보 패턴이 감지됐습니다. 로컬 원고를 확인하세요.")
    return raw


def _snapshot(parent: int, name: str = NAME) -> tuple[dict[str, Any], int]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_nlink != 1
            or st.st_dev != os.fstat(parent).st_dev
            or st.st_uid != os.getuid()
            or st.st_mode & 0o7022
            or st.st_size > LIMIT
        ):
            raise ValueError("Unsafe manuscript")
        raw = stream.read(LIMIT + 1)
        if len(raw) != st.st_size or os.fstat(fd).st_mtime_ns != st.st_mtime_ns:
            raise management.Denied(CONFLICT)
        text = raw.decode("utf-8")
        _validate(text)
        mark = f"{st.st_dev}:{st.st_ino}:{st.st_mode}:{st.st_mtime_ns}:".encode()
        return dict(
            text=text,
            modified=datetime.fromtimestamp(st.st_mtime, UTC).isoformat(),
            revision=hashlib.sha256(mark + raw).hexdigest(),
        ), stat.S_IMODE(st.st_mode)


def _check(parent: int, identity: tuple[int, int]) -> None:
    info = os.fstat(parent)
    if (info.st_dev, info.st_ino) != identity or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError("Folder identity changed")


def read(path: Path, identity: tuple[int, int]) -> dict[str, Any]:
    """Read one regular file in the approved folder without indexing its contents."""
    with safe.directory(path) as parent:
        _check(parent, identity)
        return _snapshot(parent)[0]


def _swap(parent: int, temporary: str) -> None:
    """Keep the displaced inode available to detect a concurrent external save."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        exchange = libc.renameatx_np
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        exchange = libc.renameat2
    else:
        raise management.Denied("이 파일 시스템에서는 원고를 로컬에서 편집하세요.")
    if exchange(parent, os.fsencode(temporary), parent, os.fsencode(NAME), 2):
        raise OSError(ctypes.get_errno(), "Atomic exchange unavailable")


def save(path: Path, identity: tuple[int, int], change: Save) -> dict[str, Any]:
    """Replace an existing draft after approval and recheck both sides of the swap."""
    raw = _validate(change.text)
    with safe.directory(path) as parent:
        _check(parent, identity)
        fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current, mode = _snapshot(parent)
        if current["revision"] != change.revision:
            raise management.Denied(CONFLICT)
        if not mode & stat.S_IWUSR:
            raise management.Denied("읽기 전용 원고입니다.")
        if current["text"] == change.text:
            return current
        temp = ".portal-frame-" + uuid.uuid4().hex
        fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=parent)
        staged = os.fstat(fd).st_ino
        discard = staged
        try:
            with os.fdopen(fd, "wb") as out:
                os.fchmod(fd, mode)
                out.write(raw)
                out.flush()
                os.fsync(fd)
            candidate = _snapshot(parent, temp)[0]
            if _snapshot(parent)[0]["revision"] != change.revision:
                raise management.Denied(CONFLICT)
            _swap(parent, temp)
            # If a second writer won the race, never unlink their version.
            discard = None
            displaced = os.stat(temp, dir_fd=parent, follow_symlinks=False).st_ino
            try:
                if _snapshot(parent, temp)[0]["revision"] != change.revision:
                    raise management.Denied(CONFLICT)
                if _snapshot(parent)[0]["revision"] != candidate["revision"]:
                    raise management.Denied(CONFLICT)
            except (OSError, ValueError, management.Denied):
                if os.stat(NAME, dir_fd=parent, follow_symlinks=False).st_ino == staged:
                    _swap(parent, temp)
                    discard = staged
                raise management.Denied(CONFLICT) from None
            discard = displaced
            return candidate
        finally:
            if (
                discard is not None
                and os.stat(temp, dir_fd=parent, follow_symlinks=False).st_ino == discard
            ):
                os.unlink(temp, dir_fd=parent)
