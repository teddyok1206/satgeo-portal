"""Regression contracts for artifact revisions and publication references."""

import asyncio
import hashlib
import io
import json
import os
import shutil
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import yaml

from app import api, artifacts, discovery, index, lineage, settings

EXP = "projects/demo/experiments/DEMO-002_curve"
RUN = EXP + "/runs/r02"


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return shutil.copytree(settings.DEMO, tmp_path.resolve() / "study")


def _run(data: dict) -> dict:
    item = next(e for e in data["experiments"] if e["key"] == "demo/DEMO-002")
    return next(r for r in item["runs"] if r["run_id"] == "r02")


def _rewrite(path: Path) -> None:
    previous = path.stat()
    path.write_text("offset\n9.0\n")
    os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    current = path.stat()
    for field in ("st_ino", "st_mtime_ns", "st_size"):
        assert getattr(current, field) == getattr(previous, field)
    assert current.st_ctime_ns != previous.st_ctime_ns


def test_same_mtime_revision(root: Path) -> None:
    path = root / RUN / "values.csv"
    path.write_text("offset\n1.0\n")
    cache = root / "catalog.json"
    asyncio.run(_inspect_revision(root, path, cache))


async def _inspect_revision(root: Path, path: Path, cache: Path) -> None:
    transport = httpx.ASGITransport(app=api.create_app(root, cache, None))
    async with httpx.AsyncClient(transport=transport, base_url=api.URL) as client:
        engine = discovery.Incremental(root, cache)
        endpoint = "/api/artifacts/"
        old = _run(engine.refresh())["artifacts"][1]["id"]
        assert (await client.get(endpoint + old)).json()["rows"][1] == ["1.0"]
        _rewrite(path)
        before = await client.get(endpoint + old)
        new = _run(engine.refresh())["artifacts"][1]["id"]
        after = await client.get(endpoint + old)
        current = await client.get(endpoint + new)
        observation = before.status_code, after.status_code, old == new, current.json()["rows"][1]
        print("revision", observation)
        assert observation == (404, 404, False, ["9.0"])


def test_mid_read_revision(root: Path) -> None:
    path = root / RUN / "values.csv"
    path.write_text("offset\n1.0\n")
    item = artifacts.describe(root, str(path.relative_to(root)))
    real = io.open

    def interleaved(fd, *args, **kwargs):
        stream = real(fd, *args, **kwargs)
        if isinstance(fd, int):
            original = stream.read

            def read(*params):
                data = original(*params)
                _rewrite(path)
                return data

            stream.read = read
        return stream

    with patch.object(io, "open", side_effect=interleaved), pytest.raises(ValueError):
        artifacts.preview(root, item)


@pytest.mark.parametrize("action", ["remove", "publication"])
def test_publish_while_busy(root: Path, action: str) -> None:
    engine = discovery.Incremental(root, root / "catalog.json")
    old = _run(engine.refresh())["artifacts"][1]
    moving = root / RUN / "values.csv"
    if action == "remove":
        (root / "projects/demo/experiments/DEMO-001_curve").rename(root / "away")
    else:
        pub = root / "projects/demo/publications.yaml"
        pub.write_text(pub.read_text().replace("Figure 1", "Figure 2"))

    def write() -> bool:
        with moving.open("a") as out:
            out.write("1,45\n")
        return True

    write()
    snapshot = engine.refresh(settle=write)
    assert snapshot is not None
    assert _run(snapshot)["artifacts"][1] == old
    if action == "remove":
        assert len(snapshot["experiments"]) == 1
    else:
        assert snapshot["publications"][0]["sources"][0]["figure"] == "Figure 2"
    assert engine.refresh(settle=write) is None
    assert _run(engine.refresh())["artifacts"][1]["id"] != old["id"]


def _paper(root: Path, sources: list[dict]) -> dict:
    paper = dict(id="paper", title="Paper", kind="manuscript", sources=sources)
    (root / "projects/demo/publications.yaml").write_text(
        yaml.safe_dump(dict(schema_version=1, publications=[paper]))
    )
    return index.build(root)


def _source(**fields) -> dict:
    return dict(experiment_id="DEMO-002", run_id="r02", artifact_id="curve", **fields)


def test_bookmark_across_projects(root: Path) -> None:
    other = root / "projects/other/experiments/DEMO-002_curve"
    shutil.copytree(root / EXP, other)
    record = other / "experiment.yaml"
    record.write_text(record.read_text().replace("project_id: demo", "project_id: other"))
    a = _source(figure="Fig A")
    b = _source(figure="Fig B", project_id="other")

    def nodes(items):
        return {
            n["id"]: n
            for n in _paper(root, items)["graph"]["nodes"]
            if n["id"].startswith("figure:manuscript:demo/paper/")
        }

    first = nodes([a, b])
    key = next(k for k, v in first.items() if v["label"] == "Fig A")
    assert nodes([b, a])[key]["experiment_key"] == "demo/DEMO-002"
    assert nodes([_source(figure="Intro"), a, b])[key]["label"] == "Fig A"
    assert key not in nodes([b])
    assert "figure:manuscript:demo/paper/0" not in first


@pytest.mark.parametrize("kind", ["figure", "table"])
def test_pinned_citation(root: Path, kind: str) -> None:
    path = root / RUN / "curve.svg"
    original = path.read_bytes()
    source = _source(source_id="proof", sha256=hashlib.sha256(original).hexdigest(), **{kind: "1"})
    legacy = _source(figure="Unpinned")
    data = _paper(root, [source, legacy])
    assert not data["issues"]
    fixed, old = data["publications"][0]["sources"]
    assert fixed["verification"] == "verified" and old["verification"] == "unverified"
    key = fixed["source_node"]
    assert key.startswith(kind + ":")
    assert _paper(root, [legacy, source])["publications"][0]["sources"][1]["source_node"] == key
    path.write_bytes(original + b" ")
    changed = index.build(root)
    ref = changed["publications"][0]["sources"][1]
    assert ref["missing"] and "file_id" not in ref and ref["verification"] == "mismatch"
    assert key not in {n["id"] for n in changed["graph"]["nodes"]}
    path.write_bytes(original)
    assert index.build(root)["publications"][0]["sources"][1]["source_node"] == key
    _paper(root, [source, dict(source, artifact_id="different")])
    with pytest.raises(ValueError):
        lineage.read(root / "projects/demo")


def test_run_missing_does_not_bind_common(root: Path) -> None:
    path = root / RUN / "curve.svg"
    path.rename(root / "saved.svg")
    panel = _run(index.build(root))["view"]["tabs"][0]["panels"][0]
    assert "누락" in panel.get("error", "") and not panel["inputs"]
    run = root / RUN / "run.yaml"
    data = yaml.safe_load(run.read_text())
    data["artifacts"].pop(0)
    run.write_text(yaml.safe_dump(data))
    inherited = index.build(root)
    exp = next(e for e in inherited["experiments"] if e["key"] == "demo/DEMO-002")
    binding = _run(inherited)["view"]["tabs"][0]["panels"][0]
    assert binding["inputs"]["image"] == exp["artifacts"][1]["id"]


@pytest.mark.parametrize("with_id", [True, False])
def test_missing_relative_path_does_not_bind_common(root: Path, with_id: bool) -> None:
    """A relative path reference is also scoped, even without an artifact ID."""
    common = root / EXP / "experiment.yaml"
    common.write_text(common.read_text().replace("reference.svg", "curve.svg"))
    (root / EXP / "reference.svg").rename(root / EXP / "curve.svg")
    view = root / "projects/demo/series/DEMO/view.yaml"
    view.write_text(view.read_text().replace("artifact://curve", "artifact://curve.svg"))
    if not with_id:
        manifest = root / RUN / "run.yaml"
        data = yaml.safe_load(manifest.read_text())
        data["artifacts"][0].pop("artifact_id")
        manifest.write_text(yaml.safe_dump(data))
    (root / RUN / "curve.svg").rename(root / "moved.svg")
    panel = _run(index.build(root))["view"]["tabs"][0]["panels"][0]
    assert "누락" in panel.get("error", "") and not panel["inputs"]


def test_unverified_identity_cannot_redirect(root: Path) -> None:
    path = root / "projects/demo/experiment-reservations.json"
    uid = "a" * 32
    path.write_text(
        json.dumps(dict(schema_version=1, project_id="demo", series="*", owners={"demo-002": uid}))
    )
    manifest = root / EXP / "experiment.yaml"
    raw = manifest.read_text()
    manifest.write_text(raw + f"\nexperiment_uid: {uid}\n")
    engine = discovery.Incremental(root, root / "catalog.json")
    good = engine.refresh()
    assert not good["issues"]
    key = good["publications"][0]["sources"][0]["source_node"]
    manifest.write_text(raw)
    changed = engine.refresh()
    assert any("예약" in msg for msg in changed["issues"])
    assert changed["publications"][0]["sources"][0]["missing"]
    assert not any(n["id"] == key for n in changed["graph"]["nodes"])
    assert all(e["key"] != "demo/DEMO-002" for e in changed["experiments"])
    manifest.write_text(raw + f"\nexperiment_uid: {uid}\n")
    assert engine.refresh()["publications"][0]["sources"][0]["source_node"] == key
    path.unlink()
    assert engine.refresh()["publications"][0]["sources"][0]["missing"]


def test_no_rehash_on_unrelated_change(root: Path) -> None:
    """Only a newly observed file revision should cause another full hash."""
    path = root / RUN / "curve.svg"
    source = _source(figure="Fig", sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    _paper(root, [source])
    engine = discovery.Incremental(root, root / "catalog.json")
    with patch.object(artifacts, "fingerprint", wraps=artifacts.fingerprint) as calculate:
        assert engine.refresh()
        assert engine.refresh() is None
        other = root / "projects/demo/experiments/DEMO-001_curve/experiment.yaml"
        other.write_text(other.read_text() + "\n# update\n")
        assert engine.refresh() and engine.changed == 1
        assert calculate.call_count == 1
        path.write_bytes(path.read_bytes() + b" ")
        assert engine.refresh()["publications"][0]["sources"][0]["verification"] == "mismatch"
        assert calculate.call_count == 2


def test_missing_positional_image_is_local_to_run(root: Path) -> None:
    """A missing file in another run does not invalidate this scope."""
    view = root / "projects/demo/series/DEMO/view.yaml"
    view.write_text(view.read_text().replace("artifact://curve", "image:0"))
    (root / RUN / "curve.svg").rename(root / "moved.svg")
    data = index.build(root)
    exp = next(e for e in data["experiments"] if e["key"] == "demo/DEMO-002")
    valid = next(r for r in exp["runs"] if r["run_id"] == "r01")
    assert valid["view"]["tabs"][0]["panels"][0]["inputs"]["image"] == valid["artifacts"][0]["id"]
    assert "누락" in _run(data)["view"]["tabs"][0]["panels"][0]["error"]


def test_pin_over_limit_does_not_read_body(root: Path) -> None:
    path = root / RUN / "curve.svg"
    with path.open("r+b") as stream:
        stream.truncate(artifacts.IMAGE_LIMIT + 1)
    source = _source(figure="Proof", source_id="p", sha256="0" * 64)
    with patch.object(artifacts, "io") as access:
        result = _paper(root, [source])
        access.open.assert_not_called()
    assert result["publications"][0]["sources"][0]["missing"] and result["issues"]
