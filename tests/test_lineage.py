"""Test publication provenance, offline mapping and scalable catalog access."""

import asyncio
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import yaml

from app import api, browse, index, lineage, locations, settings


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    return shutil.copytree(settings.DEMO, tmp_path.resolve() / "workspace")


def test_shared_source_and_evidence(workspace: Path) -> None:
    """Verify the same logical result can be cited more than once without copies."""
    data = index.build(workspace)
    paper, talk = data["publications"]
    assert len(paper["sources"]) == 2 and paper["funded_projects"] == ["sample-grant"]
    source = paper["sources"][0]
    assert source["file_id"] == talk["sources"][0]["file_id"]
    assert source["owner"] == "run:demo/DEMO-002/r02"
    edges = data["graph"]["edges"]
    links = {
        e["source"]
        for e in edges
        if e["target"] == source["artifact_node"] and e["type"] == "derived_from"
    }
    assert len(links) == 2
    assert any(
        e["source"] == source["artifact_node"] and e["target"] == source["owner"] for e in edges
    )
    assert any(e["target"] == "conference:demo-meeting" for e in edges)
    assert not data["issues"]


def test_no_source_inference(workspace: Path) -> None:
    """An unknown ID cannot fall back to an artifact from a different run."""
    project = workspace / "projects/demo"
    path = project / "publications.yaml"
    path.write_text(path.read_text().replace("run_id: r02", "run_id: r09", 1))
    data = index.build(workspace)
    assert data["publications"][0]["sources"][0]["missing"]
    assert len(data["issues"]) == 1 and len(data["experiments"]) == 2
    assert all("r09" not in str(e) for e in data["graph"]["edges"])
    rows = lineage.read(project)
    path.write_text(yaml.safe_dump(dict(schema_version=1, publications=[rows[0]] * 2)))
    with pytest.raises(ValueError):
        lineage.read(project)
    assert not index.build(workspace)["publications"]


def test_storage_metadata_only(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ROOT", workspace)
    monkeypatch.setattr(settings, "PRIVATE", True)
    monkeypatch.setattr(settings, "ADAPTER", None)
    monkeypatch.setattr(settings, "MODE", "research")
    monkeypatch.setattr(settings, "CONFIG", workspace)
    path = workspace / "storage.yaml"
    path.write_text("""schema_version: 1
devices:
  - id: lab
    title: Archive
    volume_name: Sample
    locations:
      - {project_id: demo, dataset_id: points, path: dataset/one}
""")
    experiments = [dict(project_id="demo", datasets=["points"], runs=[])]
    storage = [dict(id="internal", entries=[], missing=[], status="connected")]
    issues = []
    with patch.object(locations, "mounted", return_value="disconnected") as mount:
        locations.attach(workspace, storage, experiments, "today", issues)
        mount.assert_called_once_with("Sample")
    assert not issues and storage[1]["entries"][0]["availability"] == "offline"
    assert storage[1]["checked_at"] == "today"
    path.write_text("schema_version: 1\ndevices: [{id: abc, title: A}, {id: abc}]")
    locations.attach(workspace, storage, experiments, "today", issues)
    assert len(storage) == 2 and issues


def test_incomplete_cache_and_paging(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rebuild incomplete valid JSON and return bounded queries without private paths."""
    cache = workspace / "catalog.json"
    cache.write_text('{"experiments":[]}')
    monkeypatch.setattr(browse, "SUMMARY_LIMIT", 10)
    app = api.create_app(workspace, cache, None)

    async def inspect() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=api.URL
        ) as client:
            stamp = (await client.get("/api/index")).json()["indexed_at"]
            full = (await client.get("/api/catalog")).json()
            summary = (
                await client.get("/api/catalog", headers={"X-Portal-Mode": "summary"})
            ).json()
            assert len(full["experiments"]) == 2 and stamp == full["indexed_at"]
            assert summary["compact"] and "view" not in str(summary)
            response = (await client.get("/api/experiments?limit=1&offset=1")).json()
            assert len(response["items"]) == 1 and response["total"] == 2
            assert (await client.get("/api/experiments?limit=101")).status_code == 422
            assert (await client.get("/api/experiments/demo/DEMO-002")).json()["runs"]
            assert (await client.get("/api/experiments/demo/missing")).status_code == 404
            files = (await client.get("/api/experiments?files=true&kind=figure&q=DEMO-002")).json()
            assert files["total"] > 0 and files["items"][0]["key"] == "demo/DEMO-002"
            assert (await client.post("/api/index/refresh")).status_code == 403
            assert (
                await client.post(
                    "/api/index/refresh", headers={"Origin": api.URL, "X-Portal-Refresh": "1"}
                )
            ).status_code == 202
            assert (await client.get("/api/section?page=graph")).json()["publications"]
            assert str(workspace) not in json.dumps(full)

    asyncio.run(inspect())
