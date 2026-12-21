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
