"""Join a read-only snapshot with opted-in contract results in a separate root."""

from typing import Any

Record = dict[str, Any]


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
