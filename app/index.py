"""Rebuildable, read-only research catalog with atomic snapshot publication."""

import fcntl
import hashlib
import importlib.util
import json
import logging
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import CodeType, ModuleType
from typing import Any

from app import adapters, relations, safe, settings

Record = dict[str, Any]
PORTAL = settings.PORTAL
ROOT = settings.ROOT


def cache_path(root: Path, mode: str) -> Path:
    """Keep mode, root and opt-in workspace state separate without logging paths."""
    profile = (mode, str(root), settings.ADAPTER is not None, settings.PRIVATE)
    digest = hashlib.sha256(json.dumps(profile).encode()).hexdigest()[:16]
    return PORTAL / ".local" / f"catalog-{mode}-{digest}.json"


CACHE = cache_path(ROOT, settings.MODE)


class _LocalSource(SourceFileLoader):
    """Never load a bytecode cache or follow links for a trusted local adapter."""

    def get_code(self, fullname: str) -> CodeType:
        source = safe.read_bytes(PORTAL / ".local", "adapter.py", 512 * 1024)
        return self.source_to_code(source, self.path)


def _load_adapter(path: Path) -> ModuleType:
    """Only the explicitly selected local file may provide extension hooks."""
    if path != PORTAL / ".local" / "adapter.py":
        raise ValueError("Unexpected adapter")
    loader = _LocalSource("_portal_local_adapter", str(path))
    spec = importlib.util.spec_from_file_location(loader.name, path, loader=loader)
    if spec is None:
        raise ImportError("Invalid adapter")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _latest(exp: Record) -> float:
    dates = []
    for item in [exp, *exp["runs"]]:
        dates.extend(file["modified"] for file in item["artifacts"])
        dates.append(item.get("updated_at") or item.get("created_at", ""))
    values = []
    for text in dates:
        if text:
            try:
                stamp = datetime.fromisoformat(text)
                if not stamp.tzinfo:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                values.append(stamp.timestamp())
            except (OSError, ValueError, OverflowError):
                pass
    return max(values, default=float("-inf"))


def _collect(root: Path, adapter: ModuleType | None) -> Record:
    """Collect valid entries and quarantine ambiguous IDs as a group."""
    stamp = datetime.now(timezone.utc).isoformat()
    issues: list[str] = []
    empty = settings.MODE == "empty" and root == settings.ROOT
    projects = [] if empty else adapters.projects(root)
    experiments: list[Record] = []
    systems: dict[str, str] = {}
    if adapter is not None:
        projects, experiments, systems = adapter.collect(root, projects, issues)
    for project in projects:
        experiments.extend(adapters.common(root, project, issues))
    counts = Counter(e["key"].casefold() for e in experiments)
    issues.extend(f"{k} · 중복 실험 ID {v}건 제외" for k, v in counts.items() if v > 1)
    experiments = [e for e in experiments if counts[e["key"].casefold()] == 1]
    experiments.sort(key=_latest, reverse=True)
    # Presentation errors must never revoke a valid research record.
    from app import views

    modules = views.registry()
    by_project = {project["id"]: project for project in projects}
    for experiment in experiments:
        project = by_project.get(experiment["project_id"])
        if not project:
            issues.append("프로젝트를 확인할 수 없는 실험")
            continue
        for result in [experiment, *experiment["runs"]]:
            try:
                resolved = views.resolve(
                    root,
                    project,
                    experiment,
                    None if result is experiment else result,
                    modules=modules,
                )
                json.dumps(resolved, allow_nan=False, ensure_ascii=False).encode("utf-8")
                result["view"] = resolved
                if resolved["issues"] or any(
                    p.get("error") for t in resolved["tabs"] for p in t["panels"]
                ):
                    issues.append(f"{experiment['key']} · View 설정 확인 필요")
            except Exception as error:
                logging.warning(
                    "event=view_fallback key=%s error=%s", experiment["key"], type(error).__name__
                )
                issues.append(f"{experiment['key']} · View 해석 오류")
    storage = relations.storage(root, projects, experiments, systems, stamp, empty=empty)
    if adapter is not None:
        storage = adapter.storage(root, projects, storage)
    return dict(
        indexed_at=stamp,
        projects=projects,
        experiments=experiments,
        issues=issues,
        graph=relations.graph(projects, experiments, systems),
        storage=storage,
    )


def build(root: Path) -> Record:
    """Load a private adapter only for its registered research root.

    An extension failure must not hide unrelated contract-native experiments.
    """
    if root != settings.ROOT or settings.MODE != "research" or settings.ADAPTER is None:
        return _collect(root, None)
    try:
        catalog = _collect(root, _load_adapter(settings.ADAPTER))
        json.dumps(catalog, ensure_ascii=False, allow_nan=False).encode()
        return catalog
    except Exception as exc:
        logging.warning("event=adapter_failed reason=%s", type(exc).__name__)
        catalog = _collect(root, None)
        catalog["issues"].append("로컬 어댑터 확인 필요 · 공통 규격만 표시합니다.")
        return catalog


def rebuild(root: Path = ROOT, cache: Path | None = None) -> Record:
    """Serialize publishers and replace the disposable snapshot in one operation."""
    if cache is None:
        cache = CACHE if root == ROOT else cache_path(root, "isolated")
    cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with safe.private_output(cache.parent / "index.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        catalog = build(root)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf8", dir=cache.parent, delete=False
        ) as file:
            try:
                json.dump(catalog, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                file.flush()
                os.fsync(file.fileno())
                os.replace(file.name, cache)
            finally:
                Path(file.name).unlink(missing_ok=True)
    return catalog
