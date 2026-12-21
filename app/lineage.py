"""Resolve explicit publication declarations against the current research snapshot."""

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from app import contract, safe

Record = dict[str, Any]
SCHEMA = Path(__file__).resolve().parents[1] / "schemas/publications.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text()))


def read(folder: Path) -> list[Record]:
    """Read a bounded project bibliography, rejecting ambiguous identifiers."""
    data = contract.read_record(folder, "publications.yaml")
    if (
        type(data.get("schema_version")) is not int
        or not VALIDATOR.is_valid(data)
        or safe.clean(data) != data
    ):
        raise ValueError("성과 규격을 확인하세요.")
    items = data["publications"]
    if len({row["id"].casefold() for row in items}) != len(items):
        raise ValueError("성과 ID 중복")
    return items


def _reference(source: Record, project: str, records: dict[str, Record]) -> Record:
    """Match a single source in its declared scope. Never guess the latest run."""
    key = source.get("project_id", project) + "/" + source["experiment_id"]
    exp = records[key]
    run = source.get("run_id")
    result = next(r for r in exp["runs"] if r["run_id"] == run) if run else exp
    ref = dict(
        source, experiment_key=key, owner="run:" + key + "/" + run if run else "experiment:" + key
    )
    if "artifact_id" in source:
        matches = [a for a in result["artifacts"] if a.get("artifact_id") == source["artifact_id"]]
        if len(matches) != 1:
            raise ValueError("확인되지 않은 결과")
        file = matches[0]
        ref.update(
            file_id=file["id"],
            title=file["title"],
            artifact_node="artifact:" + ref["owner"] + "/" + source["artifact_id"],
        )
    return ref


def attach(
    root: Path, projects: list[Record], experiments: list[Record], graph: Record, issues: list[str]
) -> list[Record]:
    """Attach evidence without converting broken references into graph edges."""
    records = {e["key"]: e for e in experiments}
    publications: list[Record] = []
    nodes = {n["id"]: n for n in graph["nodes"]}
    seen = {(e["source"], e["target"], e["type"]) for e in graph["edges"]}

    def node(key: str, label: str, **fields: str) -> str:
        if key not in nodes:
            item = dict(id=key, kind=key.split(":", 1)[0], label=label, **fields)
            nodes[key] = item
            graph["nodes"].append(item)
        return key

    def link(a: str, b: str, relation: str) -> None:
        edge = (a, b, relation)
        if edge not in seen:
            graph["edges"].append(
                dict(source=a, target=b, type=relation, evidence="publications.yaml")
            )
            seen.add(edge)

    for project in projects:
        pid = project["id"]
        if project["path"] != "projects/" + pid:
            continue
        try:
            rows = read(root / project["path"])
        except FileNotFoundError:
            continue
        except (ValueError, OSError, TypeError, RecursionError):
            issues.append(f"{pid} · publications.yaml 규격 또는 경로 오류")
            continue
        for row in rows:
            pub = node(row["kind"] + ":" + pid + "/" + row["id"], row["title"], project_id=pid)
            nodes[pub].update(label=row["title"], project_id=pid)
            link(pub, "project:" + pid, "included_in")
            for grant in row.get("funded_projects", []):
                link(pub, node("funded_project:" + grant, grant), "funded_by")
            if conference := row.get("conference"):
                link(
                    pub,
                    node("conference:" + conference, conference),
                    "submitted_to" if row["kind"] == "submission" else "associated_with",
                )
            sources = []
            for i, source in enumerate(row["sources"]):
                try:
                    ref = _reference(source, pid, records)
                except (KeyError, StopIteration, ValueError):
                    issues.append(f"{pid}/{row['id']} · 출처 {i + 1}의 실험·실행·결과 ID 확인 필요")
                    sources.append(dict(source, missing=True))
                    continue
                origin = ref["owner"]
                if "artifact_node" in ref:
                    attrs = dict(
                        experiment_key=ref["experiment_key"],
                        artifact_id=ref["file_id"],
                        project_id=ref["experiment_key"].split("/")[0],
                    )
                    if ref.get("run_id"):
                        attrs["run_id"] = ref["run_id"]
                    artifact = node(ref["artifact_node"], ref["title"], **attrs)
                    link(artifact, origin, "generated_by")
                    origin = artifact
                    if "figure" in ref:
                        figure = node(f"figure:{pub}/{i}", ref["figure"], **attrs)
                        link(figure, artifact, "derived_from")
                        origin = figure
                link(origin, pub, "included_in")
                sources.append(ref)
            publications.append(dict(row, sources=sources, project_id=pid, node_id=pub))
    return publications
