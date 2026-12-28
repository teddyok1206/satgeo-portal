"""Evidence-based research links and independent physical storage records."""

import shutil
from pathlib import Path
from typing import Any

from app import adapters, safe

Record = dict[str, Any]


def graph(projects: list[Record], experiments: list[Record], systems: dict[str, str]) -> Record:
    """Build navigable references from declarations, never from folder proximity."""
    nodes: dict[str, Record] = {}
    links: dict[tuple[str, str, str], str] = {}

    def node(kind: str, identifier: str, label: str, **attrs: str) -> str:
        key = f"{kind}:{identifier}"
        entry = nodes.setdefault(key, dict(id=key, label=label, kind=kind, **attrs))
        for prop in ("project_id", "experiment_key"):
            if entry.get(prop) != attrs.get(prop):
                entry.pop(prop, None)
        return key

    def link(source: str, target: str, relation: str, *, evidence: str = "catalog") -> None:
        if source != target:
            pair = (source, target, relation)
            if pair not in links or links[pair] == "planning":
                links[pair] = evidence

    for system in systems:
        key = node("system", system, system, path="systems/" + system)
        if systems[system]:
            nodes[key]["viewer"] = systems[system]

    for project in projects:
        pid = project["id"]
        node(
            "project",
            pid,
            project["title"],
            project_id=pid,
            path=project["path"],
        )
        for series_record in project.get("series", []):
            key = node(
                "series",
                pid + "/" + series_record["id"],
                series_record["title"],
                project_id=pid,
            )
            link(key, "project:" + pid, "included_in")
        summary = project.get("planning_summary")
        if isinstance(summary, dict):
            item_datasets = {
                it["id"]: it["dataset_id"]
                for it in summary.get("items", [])
                if it.get("dataset_id")
            }
            for dec in summary.get("decisions", []):
                dkey = node(
                    "decision",
                    pid + "/" + dec["id"],
                    dec["title"],
                    project_id=pid,
                    status=dec["status"],
                )
                link(dkey, "project:" + pid, "included_in", evidence="planning")
            for dec in summary.get("decisions", []):
                dkey = "decision:" + pid + "/" + dec["id"]
                for prev in dec.get("supersedes", []):
                    prev_key = "decision:" + pid + "/" + prev
                    if prev_key in nodes:
                        link(dkey, prev_key, "extends", evidence="planning")
                for iid in dec.get("items", []):
                    if ds := item_datasets.get(iid):
                        ds_key = node("dataset", pid + "/" + ds, ds, project_id=pid)
                        link(dkey, ds_key, "uses", evidence="planning")
            for plan in summary.get("plans", []):
                pkey = node(
                    "plan",
                    pid + "/" + plan["id"],
                    plan["title"],
                    project_id=pid,
                    status=plan["status"],
                )
                link(pkey, "project:" + pid, "included_in", evidence="planning")
                for did in plan.get("decisions", []):
                    dkey = "decision:" + pid + "/" + did
                    if dkey in nodes:
                        link(pkey, dkey, "derived_from", evidence="planning")
                if series_id := plan.get("series_id"):
                    skey = node("series", pid + "/" + series_id, series_id, project_id=pid)
                    link(pkey, skey, "included_in", evidence="planning")
                    link(skey, "project:" + pid, "included_in")
                if system_id := plan.get("system_id"):
                    sys_key = "system:" + system_id
                    if sys_key in nodes:
                        link(pkey, sys_key, "associated_with", evidence="planning")
    for e in experiments:
        project, key = e["project_id"], e["key"]
        context = dict(project_id=project, experiment_key=key)
        exp = node("experiment", key, e["experiment_id"], path=e["path"], **context)
        link(exp, "project:" + project, "included_in")
        if series := e.get("series_id"):
            series_key = node("series", project + "/" + series, series, project_id=project)
            link(exp, series_key, "included_in")
            link(series_key, "project:" + project, "included_in")
        for result in [e, *e["runs"]]:
            owner = exp
            if "run_id" in result:
                owner = node("run", key + "/" + result["run_id"], result["run_id"], **context)
                link(owner, exp, "included_in")
            if result.get("configuration") or result.get("parameters"):
                settings_node = node(
                    "configuration",
                    owner,
                    "Configuration · "
                    + (result["run_id"] if "run_id" in result else e["experiment_id"]),
                    **({"run_id": result["run_id"]} if "run_id" in result else {}),
                    **context,
                )
                link(owner, settings_node, "uses")
            for parent in result.get("parent_experiments", []):
                link(owner, "experiment:" + project + "/" + parent, "derived_from")
            for name in result.get("datasets", []):
                link(owner, node("dataset", project + "/" + name, name, project_id=project), "uses")
            for field, kind, relation in (
                ("related_publications", "manuscript", "included_in"),
                ("related_funded_projects", "funded_project", "funded_by"),
            ):
                for name in result.get(field, []):
                    link(owner, node(kind, name, name, project_id=project), relation)
            for rel in result.get("relations", []):
                kind = rel["target_kind"]
                name = rel["target_id"]
                if kind in {"plan", "decision"}:
                    target = f"{kind}:{project}/{name}"
                    if target in nodes:
                        link(owner, target, rel["type"], evidence="planning")
                    continue
                if kind in {"experiment", "run", "project"}:
                    if kind == "experiment" and "/" not in name:
                        name = project + "/" + name
                    target = kind + ":" + name
                else:
                    target = node(
                        kind,
                        (project + "/" if kind in {"dataset", "code"} else "") + name,
                        name,
                        project_id=project,
                    )
                link(owner, target, rel["type"])
            code = result.get("code_path") or result.get("code_version") or result.get("git_commit")
            if code:
                link(
                    owner,
                    node(
                        "code",
                        project + "/" + code,
                        Path(code).name,
                        **context,
                        **({"path": code} if result.get("code_path") else {}),
                    ),
                    "uses",
                )
            for file in result["artifacts"]:
                if file["kind"] not in {
                    "figure",
                    "table",
                    "technical_report",
                    "manuscript",
                    "presentation",
                    "poster",
                    "submission",
                    "report",
                }:
                    continue
                if file["kind"] == "table" and not file.get("artifact_id"):
                    continue
                item = node(
                    file["kind"],
                    key + "/" + file["id"],
                    file["title"],
                    path=file["path"],
                    artifact_id=file["id"],
                    **({"run_id": result["run_id"]} if "run_id" in result else {}),
                    **context,
                )
                link(
                    item,
                    owner,
                    "generated_by" if file["kind"] in {"figure", "table"} else "derived_from",
                )
    return {
        "nodes": list(nodes.values()),
        "edges": [
            dict(source=a, target=b, type=t, evidence=links[(a, b, t)])
            for a, b, t in sorted(links)
            if a in nodes and b in nodes
        ],
    }


def storage(
    root: Path,
    projects: list[Record],
    experiments: list[Record],
    systems: dict[str, str],
    stamp: str,
    *,
    empty: bool = False,
) -> list[Record]:
    """Sample only the configured local volume, even in an empty workspace."""
    if empty:
        return [
            dict(
                id="internal",
                title="Local storage",
                source="연구 루트 미등록",
                indexed_at=stamp,
                status="unknown",
                entries=[],
                missing=[],
            )
        ]
    try:
        with safe.directory(root) as fd:
            usage = shutil.disk_usage(fd)
    except (ValueError, OSError):
        return [
            dict(
                id="internal",
                title="Local storage",
                source="등록 경로를 열 수 없습니다.",
                indexed_at=stamp,
                status="unknown",
                entries=[],
                missing=["저장 위치를 확인하세요."],
            )
        ]
    entries = [dict(path=p["path"], project_id=p["id"]) for p in projects]
    entries.extend(dict(path="systems/" + name) for name in systems)
    for folder in ("datasets", "shared-code", "funded-projects"):
        entries.extend(
            dict(path=folder + "/" + name)
            for name in adapters.folders(root / folder)
            if safe.redact(name) == name
        )
    entries.extend(dict(path=e["path"], project_id=e["project_id"]) for e in experiments)
    missing = []
    keys = {e["key"] for e in experiments}
    for e in experiments:
        for parent in e["parent_experiments"]:
            if e["project_id"] + "/" + parent not in keys:
                missing.append(e["experiment_id"] + " · 미등록 선행 실험 " + parent)
    return [
        dict(
            id="internal",
            title="Internal SSD",
            source="색인 시점의 볼륨 용량 · 등록 경로",
            indexed_at=stamp,
            status="connected",
            total=usage.total,
            available=usage.free,
            entries=entries,
            missing=missing,
        )
    ]
