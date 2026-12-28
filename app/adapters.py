"""Read contract manifests from registered project folders without executing them."""

import os
import re
from dataclasses import dataclass, field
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
                if contract.visible(entry.name) and entry.is_dir(follow_symlinks=False)
            )
    except (ValueError, OSError):
        return []


def _label(root: Path, filename: str, project: str, issues: list[str], series: str = "") -> str:
    """A malformed optional label cannot remove a project or its experiments."""
    try:
        data = contract.read_record(root, filename)
        title = data["title"]
        if (
            type(data["schema_version"]) is not int
            or data["schema_version"] != 1
            or data["project_id"] != project
            or (series and data["series_id"] != series)
            or not isinstance(title, str)
            or not title.strip()
            or len(title) > 512
            or safe.redact(title) != title
        ):
            raise ValueError
        return title
    except FileNotFoundError:
        pass
    except ERRORS:
        issues.append(f"{project} · {filename} 제목 또는 ID 오류")
    return series or project


def projects(
    root: Path, issues: list[str] | None = None, *, selected: tuple[str, ...] | None = None
) -> list[Record]:
    """Recognize explicit project folders with optional display declarations."""
    issues = [] if issues is None else issues
    results: list[Record] = [
        dict(id=name, title=name, description="", path=f"projects/{name}")
        for name in (folders(root / "projects") if selected is None else selected)
        if safe.redact(name) == name and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
    ]
    for item in results:
        folder = root / item["path"]
        item["title"] = _label(folder, "project.yaml", item["id"], issues)
        if selected is None:
            try:
                safe.file_info(folder, "frame.md")
                item["frame"] = True
            except (OSError, ValueError):
                pass
        if selected is not None:
            item["direct"] = True
            try:
                record = contract.read_record(folder, "project.yaml")
                for key in ("status", "project_type", "description"):
                    value = record.get(key)
                    if isinstance(value, str) and len(value) <= 512 and safe.redact(value) == value:
                        item[key] = value
            except FileNotFoundError:
                pass
            except ERRORS:
                continue
        item["series"] = [
            dict(
                id=name,
                title=_label(folder / "series" / name, "series.yaml", item["id"], issues, name),
            )
            for name in folders(folder / "series")
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", name) and safe.redact(name) == name
        ]
    return results


def _result(root: Path, folder: str, data: Record) -> Record:
    """Expose selected fields only. Never trust URLs, IDs or server paths from extensions."""
    output: Record = {
        k: data[k]
        for k in (
            "status",
            "run_id",
            "missing_artifact_ids",
            "missing_artifact_paths",
            "interpretation",
            "code_version",
            "git_commit",
            "working_tree_dirty",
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
    if any(
        Path(p).suffix.lower() in artifacts.IMAGE_TYPES
        for p in data.get("missing_artifact_paths", [])
    ):
        output["missing_images"] = True
    return output


@dataclass
class Entry:
    """Immutable after publication. Dependencies stay private to the poller."""

    record: Record | None
    issues: list[str]
    references: contract.References
    fingerprints: dict[str, str] = field(default_factory=dict)


def _record(
    root: Path, project: Record, folder: str, issues: list[str], references: contract.References
) -> Record:
    """Parse and constrain exactly one contract-native experiment."""
    unavailable: list[str] = []
    invalid_runs: list[str] = []
    data = contract.load_experiment(
        root / folder, unavailable=unavailable, references=references, invalid_runs=invalid_runs
    )
    if invalid_runs:
        issues.append(
            f"{data['experiment_id']} · 실행 선언 또는 결과 오류 {len(invalid_runs)}건 제외"
        )
    if unavailable:
        issues.append(f"{data['experiment_id']} · 선언된 결과 {len(unavailable)}건 없음")
    record = _result(root, folder, data)
    record.update(
        {
            k: data[k]
            for k in (
                "project_id",
                "series_id",
                "experiment_id",
                "experiment_uid",
                "title",
                "objective",
                "hypothesis",
                "method",
                "limitations",
                "next_steps",
                "plan_snapshot",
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
    return {**public, "key": record["key"]}


def common(
    root: Path, project: Record, issues: list[str], memo: dict[str, Entry] | None = None
) -> list[Record]:
    """Visit only the contract convention, reusing unchanged parsed declarations."""
    experiments = []
    if not project["path"].startswith("projects/"):
        return []
    path = project["path"] + "/experiments"
    for name in folders(root / path):
        folder = path + "/" + name
        entry = memo.get(folder) if memo is not None else None
        if entry is None:
            errors: list[str] = []
            references: contract.References = {}
            record = None
            try:
                safe.file_info(root, folder + "/experiment.yaml")
            except FileNotFoundError:
                pass
            except ERRORS:
                errors.append(f"{project['id']} · 안전하지 않은 선언 경로")
            else:
                try:
                    record = _record(root, project, folder, errors, references)
                except ERRORS:
                    errors.append(f"{safe.redact(folder)} · 규격 또는 경로 오류 (validate로 확인)")
            entry = Entry(record, errors, references)
            if memo is not None:
                memo[folder] = entry
        issues.extend(entry.issues)
        if entry.record is not None:
            experiments.append(entry.record)
    return experiments
