"""Small list payloads and bounded detail queries for large local catalogs."""

import json
from typing import Any

Record = dict[str, Any]
SUMMARY_LIMIT = 1_000_000


def brief(exp: Record) -> Record:
    """Keep the identifiers and filter fields needed by the project explorer."""
    fields = (
        "project_id",
        "experiment_id",
        "key",
        "series_id",
        "title",
        "status",
        "path",
        "datasets",
        "status_note",
        "objective",
        "method",
        "interpretation",
    )
    row = {key: exp[key] for key in fields if key in exp}
    row["artifact_count"] = sum(len(item["artifacts"]) for item in [exp, *exp["runs"]])
    row["runs"] = [
        {k: r[k] for k in ("run_id", "created_at", "updated_at", "status") if k in r}
        for r in exp["runs"]
    ]
    return row


def compact(data: Record) -> bytes:
    """Serialize navigation only. Request metadata for the active page separately."""
    summary: Record = dict(
        data,
        compact=True,
        experiments=[brief(e) for e in data["experiments"]],
        graph={"nodes": [], "edges": []},
        storage=[dict(d, entries=[]) for d in data["storage"]],
        publications=[],
    )
    return json.dumps(summary, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()


def section(data: Record, page: str, keys: list[str]) -> Record:
    """Expand at most two experiments, or fetch a specific collection on demand."""
    by_id = set(keys[:2])
    if page == "compare" and len(by_id) < 2:
        by_id.update(e["key"] for e in data["experiments"][:2])
    result: Record = {"indexed_at": data["indexed_at"]}
    if page == "overview":
        result["experiments"] = data["experiments"][:8]
    elif by_id:
        result["experiments"] = [e for e in data["experiments"] if e["key"] in by_id]
    if page in ("outputs", "publications", "experiments", "projects", "graph"):
        result["publications"] = data.get("publications", [])
    if page == "storage":
        result["storage"] = data["storage"]
    if page in ("graph", "projects", "outputs", "publications"):
        result["graph"] = data["graph"]
    elif by_id:
        center = {
            n["id"]
            for n in data["graph"]["nodes"]
            if n.get("experiment_key") in by_id and n["kind"] in {"experiment", "run"}
        }
        edges = [
            e for e in data["graph"]["edges"] if e["source"] in center or e["target"] in center
        ]
        ids = center | {e[k] for e in edges for k in ("source", "target")}
        # Expand one more hop for plan -> decision lineage in experiment detail views.
        plan_ids = {i for i in ids if i.startswith("plan:")}
        if plan_ids:
            extra_edges = [e for e in data["graph"]["edges"] if e["source"] in plan_ids]
            edges = list(
                {(e["source"], e["target"], e["type"]): e for e in [*edges, *extra_edges]}.values()
            )
            ids |= {e[k] for e in extra_edges for k in ("source", "target")}
        result["graph"] = {
            "nodes": [n for n in data["graph"]["nodes"] if n["id"] in ids],
            "edges": edges,
        }
    return result


def search(
    data: Record,
    query: str,
    project: str,
    offset: int,
    limit: int,
    *,
    files: bool = False,
    kind: str = "",
) -> Record:
    """Return a bounded page of records without opening the underlying artifacts."""
    words = query.casefold().split()
    rows = []
    count = 0
    for exp in data["experiments"]:
        if project and exp["project_id"] != project:
            continue
        if files:
            for item in [exp, *exp["runs"]]:
                for file in item["artifacts"]:
                    if kind and file["kind"] != kind:
                        continue
                    text = " ".join(
                        [exp["key"], item.get("run_id", ""), file["path"], file["title"]]
                    ).casefold()
                    if all(w in text for w in words):
                        if offset <= count < offset + limit:
                            rows.append(dict(key=exp["key"], run=item.get("run_id"), file=file))
                        count += 1
        else:
            text = " ".join(
                [exp["key"], exp["series_id"], exp["title"], *exp.get("datasets", [])]
            ).casefold()
            if all(w in text for w in words):
                if offset <= count < offset + limit:
                    rows.append(brief(exp))
                count += 1
    return dict(total=count, items=rows, indexed_at=data["indexed_at"])
