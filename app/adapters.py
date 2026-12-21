"""Read contract manifests from registered project folders without executing them."""

import os
import re
from pathlib import Path
from typing import Any

import yaml

from app import artifacts, contract, safe

Record = dict[str, Any]
ERRORS = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    AttributeError,
    StopIteration,
    OverflowError,
    RecursionError,
    yaml.YAMLError,
)


def folders(root: Path) -> list[str]:
    """List one directory level. Exclude symlinks before entry lookup."""
    try:
        with safe.directory(root) as fd, os.scandir(fd) as entries:
            return sorted(
                entry.name
                for entry in entries
                if not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False)
            )
    except (ValueError, OSError):
        return []


def projects(root: Path) -> list[Record]:
    """Recognize valid project directory names at a single level only."""
    return [
        dict(id=name, title=name, description="", path=f"projects/{name}")
        for name in folders(root / "projects")
        if safe.redact(name) == name and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
    ]


def _result(root: Path, folder: str, data: Record) -> Record:
    """Expose selected fields only. Never trust URLs, IDs or server paths from extensions."""
    output = {
        k: data[k]
        for k in (
            "status",
            "run_id",
            "interpretation",
            "code_version",
            "git_commit",
            "environment",
            "updated_at",
            "created_at",
            "datasets",
            "parent_experiments",
            "related_funded_projects",
            "related_publications",
        )
        if k in data
    }
    for key in ("configuration", "parameters"):
        output[key] = data.get(key, {})
    output["metrics"] = {
        name: {k: v for k, v in metric.items() if k in ("unit", "value", "condition", "direction")}
        for name, metric in data.get("metrics", {}).items()
    }
    output["relations"] = [
        {k: rel[k] for k in ("type", "target_id", "target_kind")}
        for rel in data.get("relations", [])
    ]
    output["artifacts"] = [
        {
            **artifacts.describe(
                root, folder + "/" + a["path"], a.get("title", ""), a.get("kind", "")
            ),
            "relative_path": a["path"],
            **({"artifact_id": a["artifact_id"]} if "artifact_id" in a else {}),
        }
        for a in data.get("artifacts", [])
    ]
    return output


def common(root: Path, project: Record, issues: list[str]) -> list[Record]:
    """Visit the contract convention only, never recursively walk a study."""
    experiments = []
    if not project["path"].startswith("projects/"):
        return []
    path = project["path"] + "/experiments"
    for name in folders(root / path):
        folder = path + "/" + name
        try:
            safe.file_info(root, folder + "/experiment.yaml")
        except FileNotFoundError:
            continue
        except ERRORS:
            issues.append(f"{project['id']} · 안전하지 않은 선언 경로")
            continue
        try:
            unavailable: list[str] = []
            data = contract.load_experiment(root / folder, unavailable=unavailable)
            if unavailable:
                issues.append(f"{data['experiment_id']} · 선언된 결과 {len(unavailable)}건 없음")
            record = _result(root, folder, data)
            if any(Path(path).suffix.lower() in artifacts.IMAGE_TYPES for path in unavailable):
                record["missing_images"] = True
            record.update(
                {
                    k: data[k]
                    for k in (
                        "project_id",
                        "series_id",
                        "experiment_id",
                        "title",
                        "objective",
                        "hypothesis",
                        "method",
                        "limitations",
                        "next_steps",
                    )
                    if k in data
                }
            )
            record.update(
                key=project["id"] + "/" + data["experiment_id"],
                path=folder,
                runs=[_result(root, folder + "/runs/" + r["run_id"], r) for r in data["runs"]],
            )
            record.setdefault("datasets", [])
            record.setdefault("parent_experiments", [])
            public = safe.clean(record)
            if any(
                public[k] != record[k] for k in ("project_id", "experiment_id", "series_id", "path")
            ) or any(safe.redact(r["run_id"]) != r["run_id"] for r in record["runs"]):
                raise ValueError("Private identifier")
            experiments.append({**public, "key": record["key"]})
        except ERRORS:
            issues.append(f"{safe.redact(folder)} · 규격 또는 경로 오류 (validate로 확인)")
    return experiments
