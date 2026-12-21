"""Explicit, content-pinned installation of optional local visualization modules."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from jsonschema import SchemaError

from app import contract, safe, settings, views

Record = dict[str, Any]
FILES = {"module.json": 128 * 1024, "index.tsx": 2 * 1024**2}
INVALID = (OSError, ValueError, TypeError, KeyError, SchemaError, RecursionError)


def inspect(directory: Path) -> tuple[Record, dict[str, bytes]]:
    """Validate exact inputs and calculate a portable, two-file identity."""
    folder = settings.local_root(str(directory.absolute()))
    if not views.ID.fullmatch(folder.name):
        raise ValueError("Invalid module directory")
    files = {name: safe.read_bytes(folder, name, size) for name, size in FILES.items()}
    for data in files.values():
        if not data.decode("utf-8").strip() or b"\x00" in data:
            raise ValueError("Invalid module source")
    manifest = views._manifest(folder)
    if not views._config_validator(json.dumps(manifest["config_schema"])).is_valid(
        manifest["defaults"]
    ):
        raise ValueError("Invalid default configuration")
    digest = hashlib.sha256(files["module.json"] + b"\0" + files["index.tsx"]).hexdigest()
    return dict(id=manifest["id"], version=manifest["version"], sha256=digest), files


def entries(config: Path | None = None) -> Record:
    """Preserve legacy path declarations without trusting unpinned source."""
    try:
        data = contract.read_record(config or settings.CONFIG, "modules.json")
    except FileNotFoundError:
        return {"schema_version": 2, "modules": [], "pending": []}
    if set(data) == {"modules"} and isinstance(data["modules"], list):
        data = {"schema_version": 2, "modules": [], "pending": data["modules"]}
    if (
        set(data) != {"schema_version", "modules", "pending"}
        or data["schema_version"] != 2
        or not isinstance(data["modules"], list)
        or not isinstance(data["pending"], list)
        or not all(isinstance(path, str) for path in data["pending"])
    ):
        raise ValueError("Unsupported registry")
    seen = set()
    for row in data["modules"]:
        if (
            set(row) != {"id", "version", "sha256", "enabled"}
            or not views.ID.fullmatch(row["id"])
            or not views.VERSION.fullmatch(row["version"])
            or not re.fullmatch("[0-9a-f]{64}", row["sha256"])
            or type(row["enabled"]) is not bool
            or row["id"] in seen
        ):
            raise ValueError("Invalid registration")
        seen.add(row["id"])
    return data


def installed(row: Record, config: Path | None = None) -> Path:
    """Resolve and verify a local immutable copy without running it."""
    path = (config or settings.CONFIG).parent / "modules" / row["sha256"] / row["id"]
    if inspect(path)[0] != {key: row[key] for key in ("id", "version", "sha256")}:
        raise ValueError("Module pin mismatch")
    return path


def active() -> dict[str, Record]:
    """Hide missing or altered extensions without affecting the remaining views."""
    modules = {}
    try:
        rows = entries()["modules"]
    except INVALID:
        return {}
    for row in rows:
        if row["enabled"]:
            try:
                modules[row["id"]] = {**views._manifest(installed(row)), "digest": row["sha256"]}
            except INVALID:
                continue
    return modules


def _ensure(folder: Path) -> None:
    folder.mkdir(mode=0o700, exist_ok=True)
    with safe.directory(folder):
        pass


def _stage(pin: Record, source: dict[str, bytes]) -> None:
    """Never overwrite a previously reviewed version."""
    parent = settings.CONFIG.parent / "modules" / pin["sha256"]
    _ensure(parent.parent)
    _ensure(parent)
    target = parent / pin["id"]
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            tmp = Path(temp) / pin["id"]
            tmp.mkdir(mode=0o700)
            for name, raw in source.items():
                (tmp / name).write_bytes(raw)
            if inspect(tmp)[0] != pin:
                raise ValueError("Module changed during staging")
            tmp.rename(target)
    installed(pin)


def change(action: str, name: str, trust: str | None = None) -> Record:
    """Serialize changes to the local trust registry and publish atomically."""
    folder = settings.CONFIG
    _ensure(folder.parent)
    _ensure(folder)
    with safe.private_output(folder / "modules.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = entries()
        entries_by_id = {row["id"]: row for row in data["modules"]}
        if action == "module-register":
            path = Path(name).expanduser().absolute()
            pin, source = inspect(path)
            key = pin["id"]
            if trust != pin["sha256"] or (views.MODULES / key).exists():
                raise ValueError("Invalid trust or duplicate identifier")
            old = entries_by_id.get(key)
            if old and old["version"] == pin["version"] and old["sha256"] != trust:
                raise ValueError("Version collision")
            _stage(pin, source)
            row = entries_by_id[key] = {**pin, "enabled": True}
            data["pending"] = [p for p in data["pending"] if p != str(path)]
        else:
            row = entries_by_id[name]
            if action == "module-enable":
                if trust != row["sha256"] or (views.MODULES / name).exists():
                    raise ValueError("Invalid trust")
                installed(row)
            elif action != "module-disable":
                raise ValueError("Unknown operation")
            row["enabled"] = action == "module-enable"
        data["modules"] = list(entries_by_id.values())
        payload = json.dumps(data, indent=2).encode()
        if len(payload) > 128 * 1024:
            raise ValueError("Registry too large")
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "modules.json"
            path.write_bytes(payload)
            path.chmod(0o600)
            os.replace(path, folder / "modules.json")
        return row


def _cli(args: argparse.Namespace) -> int:
    """Display only review metadata, never personal source paths or code."""
    try:
        if args.operation == "module-list":
            data = entries()
            print(f"이전 등록 검토 필요 {len(data['pending'])}건")
            for row in data["modules"]:
                try:
                    installed(row)
                    status = "enabled" if row["enabled"] else "disabled"
                except INVALID:
                    status = "invalid"
                print(row["id"], row["version"], status, row["sha256"])
            return 0
        if args.operation == "module-check":
            row, _ = inspect(Path(args.name).expanduser())
        else:
            row = change(args.operation, args.name, getattr(args, "trust", None))
            print("웹 빌드와 재색인 후 새로고침하세요.")
        print(row["id"], row["version"], row["sha256"])
        return 0
    except INVALID:
        print("모듈 경로와 선언, 버전 중복, 검토한 SHA-256을 확인하세요.", file=sys.stderr)
        return 2


def add_commands(commands: argparse._SubParsersAction) -> None:
    """Register offline extension management commands."""
    for op in ("module-list", "module-check", "module-register", "module-disable", "module-enable"):
        sub = commands.add_parser(op)
        if op != "module-list":
            sub.add_argument(
                "name", metavar="PATH" if op in {"module-check", "module-register"} else "ID"
            )
        if op in {"module-register", "module-enable"}:
            sub.add_argument("--trust", required=True, metavar="SHA256")
        sub.set_defaults(func=_cli)
