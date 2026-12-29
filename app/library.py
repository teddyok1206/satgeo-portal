"""List and open project documents (papers, datasheets) with the Mac's default applications.

The listing is a live folder scan. Nothing is copied, indexed or written, and clients only
ever send server-assigned document IDs. Names never reach the catalog, search or logs.
"""

import os
import re
import stat
import subprocess
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app import contract, planning, safe

Record = dict[str, Any]
NAME = "library.yaml"
DEFAULTS = {"literature": "논문·문헌", "datasheets": "데이터시트·견적"}
ACTION = re.compile(
    r"/api/library/(?:projects|systems)/[a-z0-9-]{1,96}/(?:open|reveal)/[0-9a-f]{16}"
)
MAX_FILES = 2000
MAX_DEPTH = 6
VALIDATOR = Draft202012Validator(
    {
        "type": "object",
        "required": ["schema_version", "project_id", "folders"],
        "additionalProperties": False,
        "properties": {
            "schema_version": {"const": 1},
            "project_id": {"type": "string"},
            "folders": {
                "type": "array",
                "maxItems": 32,
                "items": {
                    "type": "object",
                    "required": ["path"],
                    "additionalProperties": False,
                    "properties": {
                        "path": {"type": "string", "minLength": 1, "maxLength": 512},
                        "label": {"type": "string", "minLength": 1, "maxLength": 64},
                        "files": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 64,
                            "items": {"type": "string", "minLength": 1, "maxLength": 255},
                        },
                    },
                },
            },
        },
    }
)


def _folders(folder: Path, issues: list[str]) -> dict[str, Record]:
    """Return the two standard folders and any existing folders the project registered."""
    result: dict[str, Record] = {path: {"label": label} for path, label in DEFAULTS.items()}
    try:
        data = contract.parse_record(safe.read_bytes(folder, NAME, contract.MAX_BYTES), NAME)
        if (
            type(data.get("schema_version")) is not int
            or not VALIDATOR.is_valid(data)
            or data["project_id"] != folder.name
        ):
            raise ValueError("Invalid library declaration")
    except FileNotFoundError:
        return result
    except (OSError, ValueError, TypeError, RecursionError):
        issues.append("library.yaml 규격 또는 경로를 확인하세요. 기본 폴더만 표시합니다.")
        return result
    for row in data["folders"]:
        path = row["path"]
        try:
            safe.parts(path)
        except ValueError:
            issues.append("library.yaml에 사용할 수 없는 폴더 경로가 있습니다.")
            continue
        if safe.BLOCKED.search(path):
            issues.append("library.yaml에 보호된 폴더 경로가 있습니다.")
            continue
        result[path] = {"label": row.get("label", path), "files": row.get("files")}
    return result


def _scan(fd: int, relative: str, device: int, depth: int, out: list[Record]) -> int:
    """Collect openable regular files below one directory. Return how many were left out."""
    left_out = 0
    with os.scandir(fd) as found:
        names = sorted(entry.name for entry in found)
    for name in names:
        if name.startswith("."):
            continue
        path = f"{relative}/{name}"
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            left_out += 1
            continue
        if stat.S_ISDIR(info.st_mode) and info.st_dev == device and depth < MAX_DEPTH:
            try:
                child = os.open(name, safe.DIRECTORY, dir_fd=fd)
            except OSError:
                left_out += 1
                continue
            try:
                left_out += _scan(child, path, device, depth + 1, out)
            finally:
                os.close(child)
        elif (
            stat.S_ISREG(info.st_mode)
            and info.st_dev == device
            and info.st_uid == os.getuid()
            and info.st_nlink <= 2
            and planning.openable(path)
            and len(out) < MAX_FILES
        ):
            out.append(
                {
                    "id": planning.document_id(path),
                    "name": unicodedata.normalize("NFC", name),
                    "path": path,
                    "type": Path(name).suffix[1:].lower(),
                    "size": info.st_size,
                    "modified": datetime.fromtimestamp(info.st_mtime, UTC).isoformat(),
                }
            )
        else:
            left_out += 1
    return left_out


def listing(folder: Path) -> Record:
    """Scan the library folders of one approved project or system."""
    issues: list[str] = []
    groups: list[Record] = []
    seen: set[str] = set()
    with safe.directory(folder) as root:
        device = os.fstat(root).st_dev
    for path, row in _folders(folder, issues).items():
        label = row["label"]
        files: list[Record] = []
        left_out = 0
        exists = True
        try:
            with safe.directory(folder / path) as fd:
                if os.fstat(fd).st_dev != device:
                    raise ValueError("Different volume")
                left_out = _scan(fd, path, device, 1, files)
        except FileNotFoundError:
            exists = False
        except (OSError, ValueError):
            exists = False
            issues.append(f"{label} 폴더를 읽을 수 없습니다.")
        if not exists and path not in DEFAULTS:
            issues.append(f"등록한 폴더가 없습니다: {label}")
        if row.get("files"):
            # A mixed folder shows only the names it lists. The rest is not even counted.
            chosen = {unicodedata.normalize("NFC", f"{path}/{name}") for name in row["files"]}
            files = [f for f in files if unicodedata.normalize("NFC", f["path"]) in chosen]
            left_out = len(chosen) - len(files)
        # A registered parent may already contain a registered child.
        files = [f for f in files if f["id"] not in seen]
        seen.update(f["id"] for f in files)
        groups.append(
            {"path": path, "label": label, "exists": exists, "files": files, "left_out": left_out}
        )
    return {"project_id": folder.name, "groups": groups, "issues": list(dict.fromkeys(issues))}


def project_listing(folder: Path, system: Path | None) -> Record:
    """List a project together with the documents kept in its system folder."""
    result = listing(folder)
    parts = [("projects", folder.name, result)]
    if system:
        parts.append(("systems", system.name, listing(system)))
    groups = [
        dict(group, owner=f"{kind}/{name}")
        for kind, name, part in parts
        for group in part["groups"]
        # New files belong to the project, so an absent system folder is not worth a hint.
        if kind == "projects" or group["exists"]
    ]
    issues = list(dict.fromkeys(issue for *_, part in parts for issue in part["issues"]))
    return dict(result, groups=groups, issues=issues)


def resolve(folder: Path, doc_id: str) -> str:
    """Map an ID to a listed file or a document that planning.yaml declares."""
    for group in listing(folder)["groups"]:
        for item in group["files"]:
            if item["id"] == doc_id:
                return str(item["path"])
    try:
        parsed, _ = planning.load(folder, strict=False)
    except FileNotFoundError:
        parsed = {}
    for path in planning.declared_documents(parsed):
        if planning.document_id(path) == doc_id and planning.openable(path):
            return path
    raise FileNotFoundError("Unknown document")


def launch(folder: Path, doc_id: str, *, reveal: bool) -> None:
    """Open one verified document, or show it in Finder. Never accepts a client path."""
    relative = resolve(folder, doc_id)
    safe.file_info(folder, relative)
    if sys.platform != "darwin":
        raise OSError("macOS is required")
    # An absolute path cannot be read as an option, and no shell is involved.
    target = str(folder.absolute() / relative)
    command = ["/usr/bin/open", *(["-R"] if reveal else []), target]
    result = subprocess.run(command, capture_output=True, timeout=15, check=False)
    if result.returncode:
        raise OSError("The default application did not open the document")
