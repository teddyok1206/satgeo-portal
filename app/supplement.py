"""Join a read-only snapshot with opted-in contract results in a separate root."""

from typing import Any

Record = dict[str, Any]


def retire(base: Record, projects: set[str]) -> Record:
    """Exclude superseded rows in memory without altering the recovery snapshot.

    Keep the project label, not historical experiment ownership. An absent
    live source must never resurrect retired results or publication evidence.
    """
    if not projects:
        return base
    graph = base["graph"]
    removed = {
        n["id"]
        for n in graph["nodes"]
        if n.get("project_id") in projects and n["kind"] != "project"
    }
    return dict(
        base,
        experiments=[e for e in base["experiments"] if e["project_id"] not in projects],
        publications=[p for p in base["publications"] if p.get("project_id") not in projects],
        graph=dict(
            nodes=[n for n in graph["nodes"] if n["id"] not in removed],
            edges=[e for e in graph["edges"] if not {e["source"], e["target"]} & removed],
        ),
    )


def bookmarks(fresh: Record, migrated: dict[str, int], collections: list[Record]) -> Record:
    """Resolve previous common-file links only for a sealed exact revision."""
    pairs = {
        (entry["key"], view["artifact"]): view["former_artifact"]
        for group in collections
        for entry in group["entries"]
        if "key" in entry
        for view in entry["views"]
        if view.get("former_artifact") and view.get("artifact")
    }
    rows = []
    for exp in fresh["experiments"]:
        if exp["project_id"] in migrated:
            files = []
            for item in exp["artifacts"]:
                previous = pairs.get((exp["key"], item["id"]))
                files.append(dict(item, former_id=previous) if previous else item)
            exp = dict(exp, artifacts=files)
        rows.append(exp)
    return dict(fresh, experiments=rows)


def merge(base: Record, fresh: Record) -> Record:
    """Keep the frozen workspace authoritative on identifier collisions.

    The overlay may add new experiments to an existing logical project. Ambiguous
    experiment claims quarantine the incoming snapshot instead of mixing ancestry.
    """
    known = {e["key"].casefold() for e in base["experiments"]}
    issues = base["issues"] + fresh["issues"]
    if any(e["key"].casefold() in known for e in fresh["experiments"]):
        return dict(
            base,
            indexed_at=fresh["indexed_at"],
            issues=[*issues, "기존 실험 ID와 충돌 · 신규 색인 적용 보류"],
        )
    projects = {p["id"]: p for p in [*fresh["projects"], *base["projects"]]}
    nodes = {n["id"]: n for n in [*fresh["graph"]["nodes"], *base["graph"]["nodes"]]}
    edges = {
        (e["source"], e["target"], e["type"]): e for g in (fresh, base) for e in g["graph"]["edges"]
    }
    return dict(
        base,
        indexed_at=fresh["indexed_at"],
        snapshot_at=base["indexed_at"],
        issues=issues,
        projects=list(projects.values()),
        experiments=fresh["experiments"] + base["experiments"],
        graph=dict(nodes=list(nodes.values()), edges=list(edges.values())),
        publications=base["publications"] + fresh["publications"],
    )


def connect(data: Record, applications: list[Record]) -> Record:
    """Attach a registered system to the project that its registration names.

    The registration also states where the system is now. A frozen snapshot may
    still name the folder that it had before it moved into its project.
    """
    owned = {
        "system:" + app["id"]: app
        for app in applications
        if app["kind"] == "system" and app.get("project_id")
    }
    if not owned:
        return data
    graph = data["graph"]
    known = {n["id"] for n in graph["nodes"]}
    present = {(e["source"], e["target"], e["type"]) for e in graph["edges"]}
    edges = [
        dict(source=source, target=target, type="included_in", evidence="registry")
        for source, app in owned.items()
        if {source, target := "project:" + app["project_id"]} <= known
        and (source, target, "included_in") not in present
    ]
    nodes = [
        dict(n, path=owned[n["id"]]["path"]) if n["id"] in owned else n for n in graph["nodes"]
    ]
    former = {n["path"] for n in graph["nodes"] if n["id"] in owned and n.get("path")}
    current = {app["path"] for app in owned.values()}
    storage = [
        dict(s, entries=[e for e in s["entries"] if e["path"] not in former - current])
        for s in data.get("storage", [])
    ]
    graph = dict(graph, nodes=nodes, edges=[*graph["edges"], *edges])
    return dict(data, graph=graph, storage=storage)


def direct(base: Record, fresh: Record) -> tuple[Record, dict[str, Record]]:
    """Prefer approved live declarations while retaining legacy views and provenance."""
    merged = merge(base, fresh)
    merged["snapshot_at"] = base.get("snapshot_at", base["indexed_at"])
    merged["indexed_at"] = max(fresh["indexed_at"], base["indexed_at"])
    if merged["experiments"] is base["experiments"]:
        return merged, {}
    source = {p["id"]: p for p in fresh["projects"]}
    projects = []
    for project in merged["projects"]:
        if live := source.get(project["id"]):
            series = {s["id"]: s for s in [*project.get("series", []), *live["series"]]}
            project = dict(project, **live)
            project["series"] = list(series.values())
        projects.append(project)
    merged["projects"] = projects
    labels = {n["id"]: n for n in fresh["graph"]["nodes"] if n["kind"] in ("project", "series")}
    merged["graph"]["nodes"] = [labels.get(n["id"], n) for n in merged["graph"]["nodes"]]
    files = {
        item["id"]: item
        for exp in fresh["experiments"]
        for record in [exp, *exp["runs"]]
        for item in record["artifacts"]
    }
    return merged, files
