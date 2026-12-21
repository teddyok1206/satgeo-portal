"""Select a local workspace independently of the installation directory."""

import os
import tempfile
from argparse import Namespace
from pathlib import Path
from typing import Any

import yaml

from app import contract, safe

PORTAL = Path(__file__).resolve().parents[1]
LOCAL = PORTAL / ".local"
CONFIG = LOCAL / "config"
WORKSPACE = CONFIG / "portal.yaml"
DEMO = PORTAL / "demo"
EMPTY = LOCAL / "empty"


def local_root(value: str) -> Path:
    """Accept an existing private local directory without traversing mount aliases."""
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("연구 루트를 확인하세요.")
    path = Path(os.path.abspath(PORTAL / Path(value).expanduser()))
    if path == Path("/") or any(
        part.casefold() in ("volumes", "cloudstorage", "mobile documents") for part in path.parts
    ):
        raise ValueError("외부 볼륨 및 클라우드 경로는 사용할 수 없습니다.")
    with safe.directory(path):
        return path


def select(
    config: dict[str, Any], override: str | None = None
) -> tuple[str, Path, Path | None, bool]:
    """Resolve mode, root, a separately trusted adapter, and private registrations."""
    if (
        config.keys() - {"schema_version", "mode", "root", "local_adapter"}
        or type(config.get("schema_version")) is not int
        or config.get("schema_version") != 1
    ):
        raise ValueError("지원하지 않는 로컬 설정")
    mode = config.get("mode")
    if (
        mode not in {"research", "demo", "empty"}
        or type(config.get("local_adapter", False)) is not bool
    ):
        raise ValueError("지원하지 않는 모드")
    if override:
        return "research", local_root(override), None, False
    if mode == "research":
        root = local_root(config.get("root", ""))
        adapter = LOCAL / "adapter.py" if config.get("local_adapter") else None
        return mode, root, adapter, True
    if "root" in config or config.get("local_adapter"):
        raise ValueError("데모와 빈 모드에는 개인 설정을 연결할 수 없습니다.")
    return mode, DEMO if mode == "demo" else EMPTY, None, False


def read_settings() -> tuple[str, Path, Path | None, bool]:
    """Use synthetic data unless a research workspace is explicitly selected."""
    try:
        profile = contract.read_record(CONFIG, "portal.yaml")
    except FileNotFoundError:
        profile = {"schema_version": 1, "mode": "demo"}
    return select(profile, os.environ.get("SATGEO_ROOT"))


def configure(args: Namespace) -> int:
    """Publish a configuration without overwriting an existing file by default."""
    mode = "research" if args.root else "empty" if args.empty else "demo"
    profile: dict[str, Any] = {"schema_version": 1, "mode": mode}
    try:
        if args.root:
            profile["root"] = str(local_root(args.root))
        select(profile)
        for folder in (LOCAL, CONFIG):
            folder.mkdir(exist_ok=True, mode=0o700)
            with safe.directory(folder):
                pass
        with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG, delete=False) as out:
            yaml.safe_dump(profile, out, sort_keys=False, allow_unicode=True)
        temp = Path(out.name)
        try:
            if args.replace:
                if WORKSPACE.is_symlink():
                    raise ValueError("잘못된 설정 경로")
                os.replace(temp, WORKSPACE)
            else:
                os.link(temp, WORKSPACE)
        finally:
            temp.unlink(missing_ok=True)
        print(f"설정 저장 · {mode} · 실행 중인 포털에는 재시작 후 적용됩니다.")
        return 0
    except FileExistsError:
        print("기존 설정이 있습니다. 변경하려면 --replace를 명시하세요.")
    except (OSError, ValueError, RuntimeError):
        print("로컬 연구 루트와 설정 경로를 확인하세요.")
    return 2


ERROR = False
try:
    MODE, ROOT, ADAPTER, PRIVATE = read_settings()
except (OSError, RuntimeError, ValueError, TypeError):
    ERROR = True
    MODE, ROOT, ADAPTER, PRIVATE = "empty", EMPTY, None, False
SERVICES = CONFIG / "services" if PRIVATE else None
OVERLAYS = CONFIG / "views" if PRIVATE else None
