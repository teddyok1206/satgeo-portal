"""Rebuildable, read-only research catalog with atomic snapshot publication."""

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import logging
import os
import re
import tempfile
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timezone
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import CodeType, ModuleType
from typing import Any

from app import adapters, lineage, locations, planning, relations, safe, settings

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
    dates: list[str] = []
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


def _collect(
    root: Path,
    adapter: ModuleType | None,
    memo: dict[str, adapters.Entry] | None,
    *,
    selected: tuple[str, ...] | None = None,
) -> Record:
    """Collect valid entries and quarantine ambiguous IDs as a group."""
    stamp = datetime.now(timezone.utc).isoformat()
    issues: list[str] = []
    empty = settings.MODE == "empty" and root == settings.ROOT
    projects = [] if empty else adapters.projects(root, issues, selected=selected)
    experiments: list[Record] = []
    systems: dict[str, str] = {}
    if adapter is not None:
        projects, experiments, systems = adapter.collect(root, projects, issues)
    for entry in projects:
        experiments.extend(adapters.common(root, entry, issues, memo))
    counts = Counter(e["key"].casefold() for e in experiments)
    issues.extend(f"{k} · 중복 실험 ID {v}건 제외" for k, v in counts.items() if v > 1)
    experiments = [e for e in experiments if counts[e["key"].casefold()] == 1]
    owners = lineage.read_owners(root, projects, issues)
    readable = []
    for exp in experiments:
        claims = owners.get(exp["project_id"], {})
        uid = exp.get("experiment_uid", "")
        reserved = (claims or {}).get(exp["experiment_id"].casefold())
        if claims is None or (uid and reserved is None):
            note = "예약 이력 미확인 · 읽기 전용 · 발번 및 확정 인용 금지"
            issues.append(f"{exp['key']} · {note}")
            # Never mutate the memoized declaration. Restoring the exact ledger
            # must clear this warning without touching experiment files.
            exp = dict(exp, reservation_status="unverified", status_note=note)
        elif uid != (reserved or ""):
            issues.append(f"{exp['key']} · 실험 예약 원장과 원본 식별자가 달라 제외")
            continue
        readable.append(exp)
    experiments = sorted(readable, key=_latest, reverse=True)
    # Presentation errors must never revoke a valid research record.
    from app import views

    modules = views.registry()
    by_project = {project["id"]: project for project in projects}
    for project in projects:
        pid = project["id"]
        if project["path"] != "projects/" + pid:
            continue
        try:
            parsed, plan_issues = planning.load(root / project["path"], strict=False)
        except FileNotFoundError:
            continue
        except (ValueError, OSError, TypeError, RecursionError):
            issues.append(f"{pid} · planning.yaml 규격 또는 경로 오류")
            continue
        project["planning"] = True
        project["planning_summary"] = planning.catalog_summary(parsed)
        issues.extend(plan_issues)

    for experiment in experiments:
        project = by_project.get(experiment["project_id"])
        if not project:
            issues.append("프로젝트를 확인할 수 없는 실험")
            continue
        psummary = project.get("planning_summary")
        plans_by_id = (
            {p["id"]: p for p in psummary.get("plans", [])} if isinstance(psummary, dict) else {}
        )
        decs_by_id = (
            {d["id"]: d for d in psummary.get("decisions", [])}
            if isinstance(psummary, dict)
            else {}
        )
        snap = experiment.get("plan_snapshot")
        if isinstance(snap, dict):
            plid = snap.get("plan_id")
            if plid in plans_by_id:
                current_plan = plans_by_id[plid]
                if snap.get("fingerprint_version") == current_plan.get(
                    "fingerprint_version"
                ) and snap.get("plan_sha256") != current_plan.get("plan_sha256"):
                    experiment["plan_changed"] = True
            elif plid:
                issues.append(f"{experiment['key']} · 없는 계획 참조({plid})")
        for rel in experiment.get("relations", []):
            kind = rel.get("target_kind")
            tid = rel.get("target_id")
            if kind == "plan" and tid not in plans_by_id:
                if not (isinstance(snap, dict) and snap.get("plan_id") == tid):
                    issues.append(f"{experiment['key']} · 없는 계획 참조({tid})")
            elif kind == "decision" and tid not in decs_by_id:
                issues.append(f"{experiment['key']} · 없는 결정 참조({tid})")
        for result in [experiment, *experiment["runs"]]:
            try:
                resolved = result.get("view") or views.resolve(
                    root,
                    project,
                    experiment,
                    None if result is experiment else result,
                    modules=modules,
                )
                if "view" not in result:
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
    storage = (
        []
        if selected is not None
        else relations.storage(root, projects, experiments, systems, stamp, empty=empty)
    )
    if adapter is not None:
        storage = adapter.storage(root, projects, storage)
    locations.attach(root, storage, experiments, stamp, issues)
    # A readable orphan is not evidence of identity for a graph edge.
    identified = [e for e in experiments if e.get("reservation_status") != "unverified"]
    graph = relations.graph(projects, identified, systems)
    publications = lineage.attach(root, projects, experiments, graph, issues, owners, memo)
    return dict(
        indexed_at=stamp,
        projects=projects,
        experiments=experiments,
        issues=issues,
        graph=graph,
        publications=publications,
        storage=storage,
    )


def build(
    root: Path,
    *,
    memo: dict[str, adapters.Entry] | None = None,
    selected: tuple[str, ...] | None = None,
) -> Record:
    """Load a private adapter only for its registered research root.

    An extension failure must not hide unrelated contract-native experiments.
    """
    if selected is not None:
        if any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", pid) for pid in selected):
            raise ValueError("Invalid project scope")
        return _collect(root, None, memo, selected=selected)
    if root != settings.ROOT or settings.MODE != "research" or settings.ADAPTER is None:
        return _collect(root, None, memo)
    try:
        catalog = _collect(root, _load_adapter(settings.ADAPTER), memo)
        json.dumps(catalog, ensure_ascii=False, allow_nan=False).encode()
        return catalog
    except Exception as exc:
        logging.warning("event=adapter_failed reason=%s", type(exc).__name__)
        catalog = _collect(root, None, memo)
        catalog["issues"].append("로컬 어댑터 확인 필요 · 공통 규격만 표시합니다.")
        return catalog


@contextlib.contextmanager
def writer(cache: Path) -> Iterator[None]:
    """Serialize manual and automatic publishers across portal processes."""
    cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with safe.private_output(cache.parent / "index.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def publish(cache: Path, catalog: Record) -> None:
    """Replace the disposable snapshot under the writer lock in one operation."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=cache.parent, delete=False
    ) as file:
        try:
            # Encode once in C. Iterating Python JSON chunks dominates large indexes.
            file.write(
                json.dumps(catalog, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            )
            file.flush()
            os.fsync(file.fileno())
            os.replace(file.name, cache)
        finally:
            Path(file.name).unlink(missing_ok=True)


def rebuild(root: Path = ROOT, cache: Path | None = None) -> Record:
    """Recompute the entire index on an explicit operator request."""
    if cache is None:
        cache = CACHE if root == ROOT else cache_path(root, "isolated")
    with writer(cache):
        catalog = build(root)
        publish(cache, catalog)
    return catalog
