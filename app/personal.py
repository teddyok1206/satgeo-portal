"""Portable offline profiles with a closed inventory, integrity checks and trust reset."""

import argparse
import contextlib
import fcntl
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import unicodedata
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from app import (
    contract,
    discovery,
    extensions,
    locations,
    management,
    producer,
    registry,
    safe,
    settings,
    views,
)

Files = dict[str, bytes]
Record = dict[str, Any]
MAX_ARCHIVE = 32 * 1024**2
MAX_ITEMS = 512
PROFILE = "config/portal.yaml"
PINS = "config/modules.json"
FIXED = {PROFILE, PINS, "adapter.py", "config/discovery.yaml", "config/storage.yaml"}
SERVICE = re.compile(r"config/services/[^/.][^/]{0,249}\.yaml")
POLICY = re.compile(r"config/management/([a-z][a-z0-9-]{0,62})\.json")
PART = r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"
VIEW = re.compile(
    rf"config/views/projects/{PART}(?:/series/{PART}|/experiments/{PART}(?:/runs/{PART})?)?/view\.yaml"
)
MODULE = re.compile(r"modules/([0-9a-f]{64})/([a-z][a-z0-9-]{0,63})/(module\.json|index\.tsx)")
# Keep free-form source intact or refuse the entire export. Never rewrite executable text.
PRIVATE = re.compile(
    r"(?i)-----BEGIN [^\n]*PRIVATE KEY|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{12,}|"
    r"\bbearer\s+[a-z0-9._+/=-]{4,}|://[^/\s]+@|"
    r"\beyJ[\w-]+\.[\w-]+\.[\w-]+|"
    r"(?:secret|token|passw(?:or)?d|password|passphrase|credential|authorization|"
    r"api[_-]?key|access[_-]?key|private[_-]?key|pwd|session[_-]?id|cookie)"
    r"[\w-]*[\"']?\s*(?::|=|\s+--?)"
)


class _ProfileIssue(ValueError):
    """A safe, user-facing preflight error without filenames or secret values."""


def _allowed(path: str) -> bool:
    """Accept only known profile files, never generic directory trees."""
    safe.parts(path)
    return path in FIXED or any(p.fullmatch(path) for p in (SERVICE, POLICY, VIEW, MODULE))


def _names(base: Path, relative: str, depth: int) -> list[str]:
    """Enumerate only explicit settings directories, never a research root."""
    paths = []
    try:
        with safe.directory(base / relative) as folder, os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                path = relative + "/" + entry.name
                if _allowed(path):
                    paths.append(path)
                elif (
                    depth and entry.is_dir(follow_symlinks=False) and re.fullmatch(PART, entry.name)
                ):
                    paths.extend(_names(base, path, depth - 1))
                elif (relative == "config/services" and entry.name.endswith(".yaml")) or (
                    depth and entry.is_dir(follow_symlinks=False)
                ):
                    raise ValueError("Unrecognized profile path")
                if len(paths) > MAX_ITEMS:
                    raise ValueError("Profile too large")
    except FileNotFoundError:
        pass
    return paths


def _encoded(value: Record) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def _config(path: str, value: Record) -> Record:
    """Strip local authority even when an archive claims it should be active."""
    value = value.copy()
    if path == PROFILE:
        if value.keys() - {"schema_version", "mode", "local_adapter", "root"}:
            raise ValueError("Unknown workspace fields")
        if "local_adapter" in value:
            if type(value["local_adapter"]) is not bool:
                raise ValueError("Invalid adapter flag")
            value["local_adapter"] = False
    elif path == PINS:
        if (
            type(value.get("schema_version")) is not int
            or value["schema_version"] != 2
            or value.get("pending")
        ):
            raise ValueError("Legacy source paths require explicit review")
        value["modules"] = [dict(row, enabled=False) for row in value["modules"]]
    elif match := POLICY.fullmatch(path):
        if type(value.get("schema_version")) is not int or not management.POLICY.is_valid(value):
            raise ValueError("Invalid policy")
        if value["service_id"] != match[1]:
            raise ValueError("Incorrect policy ID")
        value["management_enabled"] = False
    return value


def _encode_change(path: str, data: Record) -> bytes:
    """Only encode a necessary authority or root change, then verify its type tree."""
    payload = _encoded(data)
    if path == PROFILE:
        # JSON leaves Unicode line breaks literal, while YAML can fold them.
        for code in (0x85, 0x2028, 0x2029):
            payload = payload.replace(chr(code).encode(), f"\\u{code:04x}".encode())
    if not contract.same_values(data, contract.parse_record(payload, path)):
        raise ValueError("Lossy profile conversion")
    return payload


def _portable(base: Path, path: str) -> bytes:
    """Keep originals byte-for-byte unless execution privileges must be revoked."""
    limit = 65536 if POLICY.fullmatch(path) else contract.MAX_BYTES
    raw = safe.read_bytes(base, path, limit)
    if path in (PROFILE, PINS) or POLICY.fullmatch(path):
        data = contract.parse_record(raw, path)
        portable = _config(path, data)
        if not contract.same_values(data, portable):
            return _encode_change(path, portable)
    return raw


def _screen(path: str, raw: bytes) -> None:
    """Reject suspicious credentials without printing private values."""
    text = raw.decode("utf-8-sig")
    if not text.strip() or "\0" in text or PRIVATE.search(text):
        raise ValueError("Review profile for sensitive values")
    if path.endswith((".py", ".tsx")):
        return
    if path.endswith(".yaml") and any(
        "#" in line and safe.SENSITIVE.search(line.partition("#")[2]) for line in text.splitlines()
    ):
        raise _ProfileIssue("설정 주석에 민감한 정보가 있는지 확인하세요.")
    data = contract.parse_record(raw, path)
    if not contract.same_values(_config(path, data), data):
        raise ValueError("Active or invalid authority")
    if POLICY.fullmatch(path):
        # Only names are carried, never their environment values.
        data.pop("environment_variable_references", None)

    def scan(item: Any) -> None:
        if isinstance(item, dict):
            for key, val in item.items():
                if safe.private_key(key):
                    raise ValueError("Credential field")
                scan(val)
        elif isinstance(item, list):
            for val in item:
                scan(val)
        elif isinstance(item, str) and (safe.SENSITIVE.search(item) or PRIVATE.search(item)):
            raise ValueError("Suspicious value")

    scan(data)


def _verify(files: Files) -> None:
    """Check names, contents and bounds before writing any temporary files."""
    if (
        PROFILE not in files
        or len(files) > MAX_ITEMS
        or sum(map(len, files.values())) > MAX_ARCHIVE
    ):
        raise ValueError("Unsupported profile size")
    if len({unicodedata.normalize("NFC", name).casefold() for name in files}) != len(files):
        raise ValueError("Case collision")
    for path, raw in files.items():
        if not _allowed(path) or len(raw) > extensions.FILES.get(
            Path(path).name, contract.MAX_BYTES
        ):
            raise ValueError("Unexpected file")
        _screen(path, raw)


def _consumers(staged: Path, files: Files) -> None:
    """Validate the staged tree without running code, mounting media or probing services."""
    config = staged / "config"
    profile = contract.read_record(config, "portal.yaml")
    if profile.get("mode") == "research":
        # A transferred archive may name a root that no longer exists on this Mac.
        root = profile.get("root")
        if not isinstance(root, str) or not root.strip() or "\0" in root:
            raise ValueError("Invalid study root")
        profile["root"] = str(staged)
    settings.select(profile)
    try:
        discovery._config(config)
        if "config/storage.yaml" in files:
            for device in locations.read_devices(config):
                # Private adapters are not transferred as trusted, active code.
                if device["id"] == "internal":
                    if "volume_name" in device:
                        raise ValueError("Internal device cannot be remapped")
                elif "title" not in device:
                    raise ValueError("Restored devices need independent titles")
    except ValueError as exc:
        raise _ProfileIssue("자동 감지 또는 저장 위치 설정을 확인하세요.") from exc
    services = config / "services"
    try:
        registered = (
            {row["id"] for row in registry.load(services)["services"]}
            if services.exists()
            else set()
        )
        for name in files:
            if POLICY.fullmatch(name):
                policy = management.read(staged, name)
                if policy["service_id"] not in registered:
                    raise ValueError("Unknown managed service")
    except ValueError as exc:
        raise _ProfileIssue("서비스 ID·포트 중복과 의존 관계, 관리 정책을 확인하세요.") from exc
    try:
        _check_views(staged, files)
    except extensions.INVALID as exc:
        raise _ProfileIssue("View 크기와 모듈 등록, 버전 및 입력 설정을 확인하세요.") from exc


def _overlay_panels(layer: Record) -> Iterator[tuple[Record, bool]]:
    """Yield panels and whether all their inputs are knowable without a study."""
    tabs = layer.get("tabs", [])
    if layer.get("reset"):
        default = views._parse(safe.read_bytes(views.PORTAL / "views", "default.yaml", views.LIMIT))
        inherited = views._merge([], default.get("tabs", []), "portal", tabs=True)
        tabs = views._merge(inherited, tabs, "overlay", tabs=True)
    for tab in tabs:
        complete = bool(layer.get("reset") or tab.get("replace"))
        if tab.get("replace"):
            # Tab position depends on unknown siblings, but the new contents stand alone.
            replacement = {k: v for k, v in tab.items() if k not in {"position", "replace"}}
            tab = views._merge([], [replacement], "overlay", tabs=True)[0]
        for panel in tab.get("panels", []):
            yield panel, complete or bool(panel.get("replace"))


def _check_views(staged: Path, files: Files) -> None:
    """Validate overlays against built-in and staged manifests only."""
    config = staged / "config"
    # Approved content is validated as inert data even while the pins are disabled.
    modules = {}
    expected = set()
    for row in extensions.entries(config)["modules"]:
        key = row["id"]
        if row["enabled"] or (views.MODULES / key).exists():
            raise ValueError("Active pin or module ID collision")
        directory = extensions.installed(row, config)
        modules[key] = views._manifest(directory)
        expected.update(
            (directory / name).relative_to(staged).as_posix() for name in extensions.FILES
        )
    if expected != {name for name in files if MODULE.fullmatch(name)}:
        raise ValueError("Unregistered code")
    for name in files:
        if not VIEW.fullmatch(name):
            continue
        layer = views._parse(safe.read_bytes(staged, name, views.LIMIT))
        for panel, complete in _overlay_panels(layer):
            module = panel.get("module")
            if not module:
                if complete:
                    raise ValueError("Missing module")
                continue  # Partial override, resolved with the study after installation.
            if module not in modules:
                if not views.ID.fullmatch(module) or not (views.MODULES / module).is_dir():
                    raise ValueError("Unknown module")
                modules[module] = views._manifest(views.MODULES / module)
            manifest, _ = views._configuration(panel, modules)
            inputs = panel.get("inputs", {})
            if complete and manifest["inputs"].keys() - inputs.keys():
                raise ValueError("Missing module inputs")
            accepted = manifest["inputs"] | manifest["optional_inputs"]
            for key, ref in inputs.items():
                if ref == "metrics" and "metrics" not in accepted[key]:
                    raise ValueError("Unexpected metrics input")
                if ref.startswith("image:") and "image" not in accepted[key]:
                    raise ValueError("Unexpected image input")


@contextlib.contextmanager
def _staged(files: Files, parent: Path | None = None) -> Iterator[Path]:
    """Run the same preflight for inventory, export, read, preview and apply."""
    _verify(files)
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        staged = Path(temp).resolve() / "profile"
        staged.mkdir(mode=0o700)
        for name, data in files.items():
            dest = staged / name
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(data)
            dest.chmod(0o600)
        (staged / "config").chmod(0o700)
        _consumers(staged, files)
        for name, data in files.items():
            if safe.read_bytes(staged, name, len(data)) != data:
                raise ValueError("Staged profile changed")
        yield staged


def inventory() -> Files:
    """Collect reviewable settings and module sources, excluding all derived state."""
    base = settings.LOCAL
    files = {}
    for name in sorted(FIXED - {PINS}):
        try:
            files[name] = _portable(base, name)
        except FileNotFoundError:
            continue
    for folder in ("services", "management", "views"):
        for path in sorted(_names(base, "config/" + folder, 6 if folder == "views" else 0)):
            files[path] = _portable(base, path)
    pins = extensions.entries()
    if pins["pending"]:
        raise ValueError("Unpinned legacy modules")
    if pins["modules"]:
        files[PINS] = _portable(base, PINS)
        for row in pins["modules"]:
            module = extensions.installed(row)
            for name, size in extensions.FILES.items():
                path = (module / name).relative_to(base).as_posix()
                files[path] = safe.read_bytes(base, path, size)
    with _staged(files):
        return files


def _manifest(files: Files) -> Record:
    return {
        "format": "portal-personal",
        "schema_version": 1,
        "files": {
            name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for name, data in files.items()
        },
    }


def _target(path: Path) -> Path:
    target = Path(os.path.abspath(path.expanduser()))
    if target.suffix.lower() != ".zip":
        raise ValueError("Expected a ZIP")
    settings.local_root(str(target.parent))
    return target


def export(path: Path) -> None:
    """Publish only a complete, owner-readable archive at a new local path."""
    target = _target(path)
    files = inventory()
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        archive = Path(temp) / "profile.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_STORED) as stream:
            stream.writestr("manifest.json", _encoded(_manifest(files)))
            for name, data in files.items():
                stream.writestr(name, data)
        archive.chmod(0o600)
        if read(archive) != files:
            raise ValueError("Archive verification failed")
        os.link(archive, target)


def read(path: Path) -> Files:
    """Verify a bounded ZIP without trusting member paths or extracting any files."""
    target = _target(path)
    raw = safe.read_bytes(target.parent, target.name, MAX_ARCHIVE)
    files: Files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ITEMS + 1 or sum(info.file_size for info in entries) > MAX_ARCHIVE:
            raise ValueError("Archive limit exceeded")
        for info in entries:
            name = info.filename
            if (
                info.orig_filename != name
                or info.compress_type != zipfile.ZIP_STORED
                or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                or info.flag_bits & 1
                or info.file_size > 2 * 1024**2
                or name in files
                or (name != "manifest.json" and not _allowed(name))
            ):
                raise ValueError("Invalid ZIP entry")
            files[name] = archive.read(info)
    manifest = json.loads(files.pop("manifest.json"), object_pairs_hook=contract._unique)
    if not contract.same_values(manifest, _manifest(files)):
        raise ValueError("Manifest mismatch")
    with _staged(files):
        return files


def _destination() -> tuple[int, int, int] | None:
    """Allow only the original empty directory created by environment verification."""
    try:
        with safe.directory(settings.LOCAL) as fd:
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or os.listdir(fd):
                raise FileExistsError("Existing local profile")
            return info.st_dev, info.st_ino, info.st_ctime_ns
    except FileNotFoundError:
        return None


def _occupied() -> bool:
    try:
        _destination()
    except FileExistsError:
        return True
    return False


def restore(path: Path, root: str | None, *, apply: bool = False) -> list[str]:
    """Preview a new profile, then atomically install only on a fresh checkout."""
    files = read(path)
    profile = contract.parse_record(files[PROFILE], PROFILE)
    if root is not None:
        profile.update(mode="research", root=str(settings.local_root(root)))
        files[PROFILE] = _encode_change(PROFILE, profile)
    settings.select(profile)
    if not apply:
        with _staged(files):
            return sorted(files)
    target = settings.LOCAL
    with safe.directory(target.parent) as parent:
        fcntl.flock(parent, fcntl.LOCK_EX)
        before = _destination()
        with _staged(files, target.parent) as staged:
            settings.select(profile)
            if _destination() != before:
                raise FileExistsError("Local profile changed")
            source = staged.relative_to(target.parent).as_posix()
            if before is None:
                producer._rename_exclusive(parent, source, target.name)
            else:
                # Directory rename refuses replacement if another writer added files.
                os.rename(source, target.name, src_dir_fd=parent, dst_dir_fd=parent)
    return sorted(files)


def _cli(args: argparse.Namespace) -> int:
    try:
        if args.operation == "personal-import":
            names = restore(args.archive, args.root, apply=args.apply)
            print(
                "복원 완료"
                if args.apply
                else "미리보기 · 기존 .local 충돌"
                if _occupied()
                else "미리보기 · 신규 프로필"
            )
            print("연구 루트 변경" if args.root else "기록된 설정 유지")
            print("모듈, 어댑터와 서비스 제어는 사용 중지됩니다.")
        else:
            if args.operation == "personal-export":
                export(args.archive)
            files = read(args.archive) if args.archive else inventory()
            names = sorted(files)
            print(f"개인 설정 {len(names)}건 · 내용 및 무결성 확인")
        print("\n".join(names))
        return 0
    except _ProfileIssue as exc:
        print(str(exc), file=sys.stderr)
    except FileExistsError:
        print(
            "기존 대상은 유지합니다. 비어 있는 새 설치 또는 새 ZIP 경로를 사용하세요.",
            file=sys.stderr,
        )
    except (
        *extensions.INVALID,
        zipfile.BadZipFile,
        RuntimeError,
        yaml.YAMLError,
        OverflowError,
        AttributeError,
    ):
        print(
            "설정 형식, 비밀값, 검토 대기 모듈, 루트와 파일 무결성을 확인하세요.", file=sys.stderr
        )
    return 2


def add_commands(commands: argparse._SubParsersAction) -> None:
    """Expose offline inventory, exclusive export, preview and explicit restore."""
    for op in ("personal-check", "personal-export", "personal-import"):
        sub = commands.add_parser(op)
        sub.add_argument("archive", type=Path, nargs="?" if op == "personal-check" else None)
        if op == "personal-import":
            sub.add_argument("--root")
            sub.add_argument("--apply", action="store_true")
        sub.set_defaults(func=_cli)
