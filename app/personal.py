"""Portable offline profiles with a closed inventory, integrity checks and trust reset."""

import argparse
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
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from app import contract, extensions, registry, safe, settings, views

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
            value["local_adapter"] = False
    elif path == PINS:
        if value.get("schema_version") != 2 or value.get("pending"):
            raise ValueError("Legacy source paths require explicit review")
        value["modules"] = [dict(row, enabled=False) for row in value["modules"]]
    elif match := POLICY.fullmatch(path):
        schema = settings.PORTAL / "schemas/management.schema.json"
        if not Draft202012Validator(json.loads(schema.read_text())).is_valid(value):
            raise ValueError("Invalid policy")
        if value["service_id"] != match[1]:
            raise ValueError("Incorrect policy ID")
        value["management_enabled"] = False
    return value


def _screen(path: str, raw: bytes) -> None:
    """Reject suspicious credentials without printing private values."""
    text = raw.decode("utf-8")
    if not text.strip() or "\0" in text or PRIVATE.search(text):
        raise ValueError("Review profile for sensitive values")
    if path.endswith((".py", ".tsx")):
        return
    data = (
        yaml.load(text, Loader=contract.ContractLoader)
        if path.endswith(".yaml")
        else json.loads(text, object_pairs_hook=contract._unique)
    )
    if not isinstance(data, dict):
        raise ValueError("Expected settings object")
    contract._check_values(data)
    if _config(path, data) != data:
        raise ValueError("Active or invalid authority")
    if path == PINS:
        if set(data) != {"schema_version", "pending", "modules"} or data["pending"] != []:
            raise ValueError("Invalid registry")
        for row in data["modules"]:
            if set(row) != {"id", "version", "sha256", "enabled"} or row["enabled"] is not False:
                raise ValueError("Invalid pin")
            if not (
                views.ID.fullmatch(row["id"])
                and views.VERSION.fullmatch(row["version"])
                and re.fullmatch("[0-9a-f]{64}", row["sha256"])
            ):
                raise ValueError("Invalid pin")
    if SERVICE.fullmatch(path) and not registry.SCHEMA.is_valid(data):
        raise ValueError("Service schema")
    if VIEW.fullmatch(path):
        views._parse(raw)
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
    """Check both file-level integrity constraints and cross-file module pins."""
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
    expected = set()
    if PINS in files:
        seen = set()
        for row in json.loads(files[PINS])["modules"]:
            if row["id"] in seen:
                raise ValueError("Module ID collision")
            seen.add(row["id"])
            prefix = "modules/" + row["sha256"] + "/" + row["id"] + "/"
            expected.update(prefix + name for name in extensions.FILES)
            manifest, code = files[prefix + "module.json"], files[prefix + "index.tsx"]
            data = json.loads(manifest)
            if (
                hashlib.sha256(manifest + b"\0" + code).hexdigest() != row["sha256"]
                or row["id"] != data["id"]
                or row["version"] != data["version"]
            ):
                raise ValueError("Invalid module digest")
    if expected != {name for name in files if MODULE.fullmatch(name)}:
        raise ValueError("Unregistered code")


def inventory() -> Files:
    """Collect reviewable settings and module sources, excluding all derived state."""
    base = settings.LOCAL
    files = {}
    for name in sorted(FIXED - {PINS}):
        try:
            if name == "adapter.py":
                files[name] = safe.read_bytes(base, name, contract.MAX_BYTES)
            else:
                files[name] = _encoded(_config(name, contract.read_record(base, name)))
        except FileNotFoundError:
            continue
    for folder in ("services", "management", "views"):
        for path in sorted(_names(base, "config/" + folder, 6 if folder == "views" else 0)):
            files[path] = _encoded(_config(path, contract.read_record(base, path)))
    pins = extensions.entries()
    if pins["pending"]:
        raise ValueError("Unpinned legacy modules")
    if pins["modules"]:
        files[PINS] = _encoded(_config(PINS, pins))
        for row in pins["modules"]:
            module = extensions.installed(row)
            for name, size in extensions.FILES.items():
                path = (module / name).relative_to(base).as_posix()
                files[path] = safe.read_bytes(base, path, size)
    _verify(files)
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
    if manifest != _manifest(files):
        raise ValueError("Manifest mismatch")
    _verify(files)
    return files


def _occupied() -> bool:
    """Environment verification can leave an empty .local directory on a new Mac."""
    try:
        with safe.directory(settings.LOCAL) as fd:
            return os.fstat(fd).st_uid != os.getuid() or bool(os.listdir(fd))
    except FileNotFoundError:
        return False


def restore(path: Path, root: str | None, *, apply: bool = False) -> list[str]:
    """Preview a new profile, then atomically install only on a fresh checkout."""
    files = read(path)
    profile = json.loads(files[PROFILE])
    if root:
        profile.update(mode="research", root=str(settings.local_root(root)))
    settings.select(profile)
    files[PROFILE] = _encoded(profile)
    target = settings.LOCAL
    if apply:
        with safe.directory(target.parent):
            if _occupied():
                raise FileExistsError("Existing local profile")
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            staged = Path(temp) / "profile"
            staged.mkdir(mode=0o700)
            for name, data in files.items():
                dest = staged / name
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with dest.open("xb") as stream:
                    stream.write(data)
                dest.chmod(0o600)
            if (staged / "config/services").exists():
                registry.load(staged / "config/services")
            if (staged / "config").exists():
                (staged / "config").chmod(0o700)
            staged.rename(target)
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
