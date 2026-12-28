"""Confine reads to public regular files on the local volume."""

import contextlib
import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO

BLOCKED = re.compile(
    r"secret|password|passphrase|passwd|token|credential|api[_-]?key|private[_-]?key|"
    r"access[_-]?key|authorization|bearer|session[_-]?id|cookie|"
    r"(?:^|[./_-])(?:auth|config(?:uration)?|settings|key|id_rsa|id_ed25519|env|"
    r"secrets?|login|passwords?|shadow|vault|ssh|aws|netrc|local|credentials?)"
    r"(?:[./_-]|$)",
    re.I,
)
# Scan a dotted email candidate once, not again after every decimal separator.
SENSITIVE = re.compile(
    r"(?i)password|passwd|secret|token|api[_-]?key|private[_-]?key|credential|"
    r"authorization|bearer\s|cookie|passphrase|access[_-]?key|(?:^|\W)auth\b|"
    r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]+|"
    r"github_pat_[\w-]{12,}|xox[baprs]-[\w-]{12,}|"
    r"://[^/\s]+@|-----BEGIN .*PRIVATE|(?<![\w.+-])[\w.+-]+@[\w.-]+\.\w+|"
    r"(?:^|\W)(?:key|pwd|jwt|dsn|session_id)\W*[:=]"
)
SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".pdf",
    ".html",
    ".htm",
    ".tif",
    ".tiff",
    ".nc",
    ".nc4",
    ".netcdf",
    ".h5",
    ".hdf",
    ".hdf5",
    ".npy",
    ".npz",
    ".geojson",
    ".mat",
    ".mp4",
}
DIRECTORY = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY


def parts(relative: str) -> list[str]:
    """Reject ambiguous, hidden or escaping components before any disk access."""
    names = relative.split("/")
    if any(
        not name or name.startswith(".") or any(ord(c) < 32 or c in "\\:%" for c in name)
        for name in names
    ):
        raise ValueError("Unsafe relative path")
    return names


def allowed(path: str) -> bool:
    """Return whether a producer may publish a path as an artifact."""
    try:
        parts(path)
    except ValueError:
        return False
    # Policy applies below the declaring experiment or run, not to a project slug.
    components = path.split("/")
    if len(components) > 4 and components[0] == "projects" and components[2] == "experiments":
        below = components[4:]
        if len(below) > 2 and below[0] == "runs":
            below = below[2:]
        path = "/".join(below)
    return (
        not re.search(r"(^|/)logs?(/|$)", path, re.I)
        and not BLOCKED.search(path)
        and Path(path).suffix.lower() in SUFFIXES
    )


@contextlib.contextmanager
def directory(root: Path) -> Iterator[int]:
    """Open each directory without following links, including the root itself."""
    base = Path.cwd() / root
    fd = os.open("/", DIRECTORY)
    try:
        for name in base.parts[1:]:
            if name == ".." or name.casefold() == "volumes":
                raise ValueError("Non-local directory")
            previous = fd
            fd = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(previous)
        yield fd
    finally:
        os.close(fd)


@contextlib.contextmanager
def opened(root: Path, relative: str) -> Iterator[tuple[int, os.stat_result]]:
    """Open a single regular file using directory file descriptors.

    Raises:
        ValueError: A link, device or cross-volume path was requested.
        OSError: A path is not available.
    """
    *parents, name = parts(relative)
    with directory(root) as parent, contextlib.ExitStack() as stack:
        device = os.fstat(parent).st_dev
        for component in parents:
            parent = os.open(component, DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
            if os.fstat(parent).st_dev != device:
                raise ValueError("Different volume")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_dev != device
            or info.st_uid != os.getuid()
            or info.st_nlink > 2
        ):
            raise ValueError("Not a private regular file")
        yield fd, info


def file_info(root: Path, relative: str) -> os.stat_result:
    """Return metadata with the same checks used for content reads."""
    with opened(root, relative) as (_, info):
        return info


def read_bytes(root: Path, relative: str, limit: int) -> bytes:
    """Read a bounded document, even if it grows after inspection."""
    with opened(root, relative) as (fd, info):
        if info.st_size > limit:
            raise ValueError("File too large")
        with os.fdopen(fd, "rb", closefd=False) as file:
            data = file.read(limit + 1)
        if len(data) > limit:
            raise ValueError("File grew")
        return data


def redact(text: str) -> str:
    """Suppress credential-like content, private home paths and email addresses."""
    if SENSITIVE.search(text):
        return "[비공개]"
    return re.sub(r"/(?:Users|home)/[^/\s]+", "~", text)


def private_key(name: str) -> bool:
    """Use the same private key rules for structured files, metadata and CSV."""
    name = re.sub(r"[^a-z0-9]", "", name.lower())
    return bool(
        SENSITIVE.search(name)
        or re.search(
            r"passcode|clientid|clientsecret|accesskey|sessionid|authheader|apikey|"
            r"authorization|privatekey|signingkey|sshkey|bearer|jwt|connectionstring|"
            r"credential|password|executioncommand|authkey|proxyauth|^auth$",
            name,
        )
        or name in {"pwd", "key", "dsn", "pin", "passwd", "secret", "pass", "session", "cookie"}
    )


def clean(value: Any) -> Any:
    """Recursively remove secrets from public metadata."""
    if isinstance(value, dict):
        return {
            redact(str(k)): clean(v)
            for k, v in value.items()
            if not private_key(str(k)) and not SENSITIVE.search(str(k))
        }
    if isinstance(value, list):
        return [clean(v) for v in value]
    return redact(value) if isinstance(value, str) else value


@contextlib.contextmanager
def private_output(path: Path, *, replace: bool = False) -> Iterator[TextIO]:
    """Open a portal-owned regular file, checking the descriptor before writing."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_APPEND
    with directory(path.parent) as parent:
        fd = os.open(path.name, flags, 0o600, dir_fd=parent)
    with os.fdopen(fd, "a", encoding="utf-8") as out:
        info = os.fstat(out.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 2 or info.st_uid != os.getuid():
            raise ValueError("Not a private output")
        if replace:
            os.ftruncate(fd, 0)
        yield out
