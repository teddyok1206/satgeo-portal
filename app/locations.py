"""Combine local volume statistics and explicit offline dataset locations."""

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from app import contract, safe, settings

Record = dict[str, Any]


def mounted(name: str) -> str:
    """Consult the macOS mount table only for opted-in volume names, without stat."""
    if sys.platform != "darwin":
        return "unknown"
    try:
        process = subprocess.run(
            ["/sbin/mount"],
            capture_output=True,
            check=True,
            timeout=2,
            text=True,
            env={"LC_ALL": "C"},
        )
        if not process.stdout.strip():
            return "unknown"
        marker = " on /Volumes/" + name + " ("
        return (
            "connected"
            if any(marker in line for line in process.stdout.splitlines())
            else "disconnected"
        )
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return "unknown"


def read_devices(config: Path) -> list[Record]:
    """Parse the full mapping without looking up any volumes or data files."""
    try:
        data = contract.read_record(config, "storage.yaml")
        if (
            set(data) != {"schema_version", "devices"}
            or type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or not isinstance(data["devices"], list)
            or safe.clean(data) != data
        ):
            raise ValueError
        used = set()
        for item in data["devices"]:
            identifier = item["id"]
            if (
                set(item) - {"id", "title", "volume_name", "locations"}
                or identifier in used
                or not re.fullmatch("[a-z][a-z0-9-]{0,62}", identifier)
            ):
                raise ValueError
            used.add(identifier)
            if "title" in item and not isinstance(item["title"], str):
                raise ValueError
            if "volume_name" in item and not re.fullmatch(
                "[a-zA-Z0-9_-]{1,80}", item["volume_name"]
            ):
                raise ValueError
            if not isinstance(item.get("locations", []), list):
                raise ValueError
            for location in item.get("locations", []):
                if set(location) != {"project_id", "dataset_id", "path"} or not all(
                    isinstance(s, str) for s in location.values()
                ):
                    raise ValueError
                safe.parts(location["path"])
        return data["devices"]
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("잘못된 장치 또는 위치 설정") from exc


def attach(
    root: Path, storage: list[Record], experiments: list[Record], stamp: str, issues: list[str]
) -> None:
    """Join private mappings to known dataset IDs without opening external paths."""
    if not storage:
        return
    dataset_ids = {
        (e["project_id"], name)
        for e in experiments
        for result in [e, *e["runs"]]
        for name in result.get("datasets", [])
    }
    device: Record | None
    for device in storage:
        device["evidence"] = (
            "historical"
            if device.get("external")
            else "planned"
            if device["status"] == "future"
            else "index"
        )
        if device["evidence"] == "index":
            device["checked_at"] = stamp
        for row in device["entries"]:
            if row.get("project_id") and not device.get("external"):
                row["availability"] = "indexed"
    if root != settings.ROOT or not settings.PRIVATE:
        return
    try:
        # Apply a malformed location file as a unit, without half-built device rows.
        updated = [dict(s, entries=list(s["entries"]), missing=list(s["missing"])) for s in storage]
        by_id = {s["id"]: s for s in updated}
        for item in read_devices(settings.CONFIG):
            identifier = item["id"]
            device = by_id.get(identifier)
            if device is None:
                if not isinstance(item["title"], str):
                    raise ValueError
                device = dict(
                    id=identifier,
                    title=item["title"],
                    external=True,
                    entries=[],
                    missing=[],
                    status="unknown",
                    source="개인 등록 위치",
                    evidence="registry",
                )
                updated.append(device)
            if "volume_name" in item:
                volume = item["volume_name"]
                if not device.get("external"):
                    raise ValueError
                device.update(status=mounted(volume), checked_at=stamp)
            for location in item.get("locations", []):
                if (location["project_id"], location["dataset_id"]) not in dataset_ids:
                    device["missing"].append("미등록 입력 · " + location["dataset_id"])
                    continue
                device["entries"].append(
                    dict(
                        location,
                        availability="offline" if device["status"] == "disconnected" else "unknown",
                    )
                )
        storage[:] = updated
    except FileNotFoundError:
        pass
    except (KeyError, ValueError, TypeError, OSError, AttributeError):
        issues.append("storage.yaml 장치 또는 위치 설정 확인 필요")
