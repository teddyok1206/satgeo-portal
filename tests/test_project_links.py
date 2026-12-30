"""Tests for scoped study registration and frozen daily workspaces."""

import asyncio
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI

from app import (
    api,
    contract,
    index,
    management,
    project_links,
    registry,
    reservations,
    supplement,
)
from app.project_links import Change, Links


@pytest.fixture
def links(tmp_path: Path) -> Links:
    # The daily profile also writes beside its folder, so keep that inside this test.
    base = tmp_path.resolve() / "lab"
    root = base / "workspace"
    (root / "projects").mkdir(parents=True, mode=0o700)
    folder = base / "private"
    folder.mkdir(mode=0o700)
    return Links(dict(root=str(root), excluded=["held"], create=True), folder)


def test_exclusive_creation(links: Links) -> None:
    cmd = Change(
        action="create",
        project_id="sample-lab",
        title="연구실",
        project_type="laboratory_assignment",
    )
    links.edit(cmd, set())
    path = links.parent / cmd.project_id
    assert {p.name for p in path.iterdir()} == {
        "project.yaml",
        "README.md",
        "AGENTS.md",
        "frame.md",
        reservations.NAME,
    }
    assert (path / "frame.md").read_bytes() == b""
    assert reservations.owners(path) == {}
    assert contract.read_record(path, "project.yaml")["status"] == "planned"
    before = {p: p.read_bytes() for p in path.iterdir()}
    with pytest.raises(management.Denied):
        links.edit(cmd, set())
    links.edit(Change(action="remove", project_id=cmd.project_id), set())
    with pytest.raises(ValueError):
        links.edit(cmd, set())
    assert before == {p: p.read_bytes() for p in path.iterdir()}
    with pytest.raises(management.Denied):
        links.edit(cmd, {"sample-lab"})


@pytest.mark.parametrize(
    "pid",
    ["held", "h-e-l-d", "held-study", "../unlisted", "my/hack", "a.b", ".git", "HELD", "my-token"],
)
def test_refuse_before_lookup(links: Links, pid: str) -> None:
    with patch("app.safe.directory", side_effect=AssertionError):
        for action in ("create", "register", "resume"):
            with pytest.raises(management.Denied):
                links.edit(Change(action=action, project_id=pid, title="Test"), set())


def test_active_scope_is_not_a_tree_scan(links: Links) -> None:
    path = links.parent / "demo"
    path.mkdir()
    (links.parent / "held").mkdir()
    (links.parent / "alias").symlink_to(path)
    with pytest.raises(OSError):
        links.edit(Change(action="register", project_id="alias"), set())
    links.edit(Change(action="register", project_id="demo"), set())
    assert list(path.iterdir()) == []
    engine = links.watcher.engine

    def checked(folder: Path):
        assert folder not in [links.root, links.parent, links.parent / "held"]
        assert not folder.is_relative_to(links.parent / "held")
        return original(folder)

    from app import adapters

    original = adapters.folders
    with (
        patch.object(adapters, "folders", side_effect=checked),
        patch("app.relations.storage", side_effect=AssertionError),
    ):
        assert engine.refresh()["projects"][0]["id"] == "demo"
        assert engine.refresh() is None
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "templates/full", path / "experiments/example"
        )
        data = engine.refresh()
        assert data["experiments"][0]["experiment_id"] == "DEMO-002"
        assert any(n["id"] == "project:demo" for n in data["graph"]["nodes"])
        assert (links.resolve(data["experiments"][0]["artifacts"][0])) == links.root
        (path / "project.yaml").write_text(
            "schema_version: 1\nproject_id: demo\ntitle: First\nstatus: planned\n"
        )
        assert engine.refresh()["projects"][0]["title"] == "First"
        (path / "project.yaml").write_text(
            "schema_version: 1\nproject_id: demo\ntitle: Updated\nstatus: running\n"
        )
        data = engine.refresh()
        assert data["projects"][0]["status"] == "running"
        item = data["experiments"][0]["artifacts"][0]
        assert not engine.changed
        (path / "experiments/example/runs/r01/metrics.json").write_text('{"n":{"value":12}}')
        assert engine.refresh()["experiments"][0]["runs"][0]["metrics"]["n"]["value"] == 12
        links.edit(Change(action="pause", project_id="demo"), set())
        with pytest.raises(ValueError):
            links.resolve(item)
        with (
            patch("app.discovery._assets", side_effect=AssertionError),
            patch.object(links, "inspect", side_effect=AssertionError),
        ):
            assert not engine.refresh()["projects"]
        links.edit(Change(action="resume", project_id="demo"), set())
        assert len(engine.refresh()["experiments"]) == 1
        path.rename(links.parent / "other")
        path.mkdir()
        assert not engine.refresh()["projects"]
        assert links.public()["projects"][0]["missing"]
        with pytest.raises(ValueError):
            links.resolve(item)


def test_existing_ledger_and_bad_declaration(links: Links) -> None:
    path = links.parent / "demo"
    path.mkdir()
    file = path / "project.yaml"
    file.write_text("project_id: other")
    with pytest.raises(management.Denied):
        links.edit(Change(action="register", project_id="demo"), set())
    file.write_text("schema_version: 1\nproject_id: demo\ntitle: Original")
    links.edit(Change(action="register", project_id="demo"), set())
    engine = links.watcher.engine
    assert engine.refresh()["projects"][0]["title"] == "Original"
    file.write_text("x: [")
    assert not engine.refresh()["projects"]
    assert not (path / reservations.NAME).exists()
    links.edit(Change(action="remove", project_id="demo"), set())
    assert file.read_text() == "x: ["


def test_overlay_conflict(links: Links) -> None:
    path = links.parent / "demo"
    shutil.copytree(
        Path(__file__).resolve().parents[1] / "templates/full", path / "experiments/one"
    )
    links.edit(Change(action="register", project_id="demo"), set())
    data = links.watcher.engine.refresh()
    merged, files = supplement.direct(data, data)
    assert not files and len(merged["experiments"]) == 1
    assert any("충돌" in s for s in merged["issues"])


def _daily_app(links: Links, monkeypatch: pytest.MonkeyPatch, **access: object) -> FastAPI:
    """Build the real daily profile on synthetic data."""
    from app import daily

    local = links.folder.parent
    runtime = local / "runtime"
    (runtime / "incoming/projects/demo").mkdir(parents=True)
    (runtime / "incoming/projects/demo/project.yaml").write_text(
        "schema_version: 1\nproject_id: demo\ntitle: Old\n"
    )
    directory = local / "config/services"
    shutil.copytree(index.PORTAL / "templates/registry", directory)
    roster = registry.load(directory)
    (directory.parent / "observation.json").write_text(
        json.dumps(
            dict(
                version=1,
                process_root=str(runtime),
                origin=api.URL,
                public=dict(notes={}, roles=[]),
                rules={s["id"]: {"mode": "blocked"} for s in roster["services"]},
                build="fixture",
            )
        )
    )
    cache = local / "frozen.json"
    cache.write_text(json.dumps(index.build(runtime)))
    (local / "daily.json").write_text("{}")
    (local.parent / "VERSION").write_text("fixture")
    monkeypatch.setattr(index, "PORTAL", local.parent)
    monkeypatch.setattr(index, "ROOT", runtime)
    monkeypatch.setattr(index, "CACHE", cache)
    monkeypatch.setattr(registry, "DIRECTORY", directory)
    monkeypatch.setattr(
        daily,
        "verify_installation",
        lambda: (
            dict(
                incoming="incoming",
                project_access=dict(
                    root=str(links.root),
                    create=True,
                    excluded=["held"],
                    edit_frames=True,
                    **access,
                ),
            ),
            None,
        ),
    )
    (local.parent / ".local").mkdir(mode=0o700, exist_ok=True)
    (local.parent / ".local/daily.json").write_text("{}")
    monkeypatch.setattr(project_links, "_confirm", lambda *args: False)
    return api.create_app(runtime, cache, directory)


def test_library_excludes_formerly_frozen_projects(
    links: Links, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Monitoring permission never lists or opens files of a protected project."""
    from app import planning, workflow

    held, free = links.parent / "held-reviewed", links.parent / "free"
    released = links.parent / "held-finished"
    for path in (held, free, released):
        workflow.initialize(path, "Study", False)
        (path / "literature").mkdir()
        (path / "literature/paper.pdf").write_bytes(b"x")
    grants = {"held-reviewed": held.stat().st_ino}
    access = dict(
        migrated_projects=grants, released_projects={"held-finished": released.stat().st_ino}
    )
    app = _daily_app(links, monkeypatch, **access)
    policy = dict(root=str(links.root), excluded=["held"], create=True, **access)
    live = Links(policy, links.folder.parents[1] / ".local")
    for pid in ("held-reviewed", "free", "held-finished"):
        live.edit(Change(action="register", project_id=pid), {pid})
    opened: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        api.library, "launch", lambda f, d, *, reveal: opened.append((f.name, reveal))
    )
    doc = planning.document_id("literature/paper.pdf")
    click = {"Origin": api.URL, "Sec-Fetch-Site": "same-origin", "X-Portal-Library": "open"}

    async def run() -> None:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=api.URL) as c,
        ):
            for _ in range(100):
                found = {p["id"] for p in (await c.get("/api/catalog")).json()["projects"]}
                if {"held-reviewed", "free", "held-finished"} <= found:
                    break
                await asyncio.sleep(0.05)
            assert {"held-reviewed", "free", "held-finished"} <= found
            for pid, expected in (("held-reviewed", 404), ("free", 200), ("held-finished", 200)):
                url = f"/api/library/projects/{pid}"
                read = await c.get(url, headers={"X-Portal-Library": "read"})
                assert read.status_code == expected
                assert (await c.post(f"{url}/open/{doc}", headers=click)).status_code == expected
            assert (await c.post(f"/api/library/projects/free/open/{doc}")).status_code == 403
            assert (await c.post(f"/api/library/projects/free/delete/{doc}")).status_code == 403
            res = await c.post(f"/api/library/systems/free/open/{doc}", headers=click)
            assert res.status_code == 403  # Apps have no separate library.

    asyncio.run(run())
    assert opened == [("free", False), ("held-finished", False)]


def test_profile_endpoints(links: Links, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the real middleware and discovery lifespan with synthetic data."""
    local = links.folder.parent
    runtime = local / "runtime"
    app = _daily_app(links, monkeypatch)

    async def run() -> None:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=api.URL) as c,
        ):
            endpoint = project_links.ENDPOINT
            headers = {
                "Origin": api.URL,
                "Sec-Fetch-Site": "same-origin",
                "X-Portal-Project": "confirm",
            }
            data = dict(action="create", title="Live", project_id="new-lab")
            assert (await c.get(endpoint)).json()["projects"] == []
            assert (await c.post(endpoint, json=data)).status_code == 403
            assert (await c.post(endpoint, json=data, headers=headers)).status_code == 403
            folder = local.parent / ".local/project-links"
            headers["X-Project-Key"] = management.issue_key(folder, runtime)
            assert (await c.post(endpoint, json=data, headers=headers)).status_code == 403
            headers["X-Project-Key"] = management.issue_key(folder, links.root)
            assert (
                await c.post(endpoint, json=dict(data, path="/tmp"), headers=headers)
            ).status_code == 400
            assert (
                await c.post(endpoint, json=dict(data, project_id="held"), headers=headers)
            ).status_code == 400
            assert (await c.post(endpoint, json=data, headers=headers)).status_code == 200
            assert (await c.post(endpoint, json=data, headers=headers)).status_code == 409
            assert (await c.post("/api/index/refresh", headers=headers)).status_code == 403
            path = links.parent / "demo"
            shutil.copytree(
                Path(__file__).resolve().parents[1] / "templates/full", path / "experiments/one"
            )
            (path / "project.yaml").write_text("schema_version: 1\nproject_id: demo\ntitle: Live\n")
            data = dict(action="register", project_id="demo")
            assert (await c.post(endpoint, json=data, headers=headers)).status_code == 200
            for _ in range(50):
                d = (await c.get("/api/catalog")).json()
                if d["experiments"]:
                    break
                await asyncio.sleep(0.1)
            assert (
                len([p for p in d["projects"] if p["id"] == "demo" and p["title"] == "Live"]) == 1
            )
            assert (
                len(
                    [
                        n
                        for n in d["graph"]["nodes"]
                        if n["id"] == "project:demo" and n["label"] == "Live"
                    ]
                )
                == 1
            )
            assert len(d["projects"]) == 2
            frame_url = "/api/project-frames/new-lab"
            viewing = {"X-Portal-Frame": "read"}
            assert (await c.get(frame_url)).status_code == 403
            assert (await c.get("/api/project-frames/held", headers=viewing)).status_code == 404
            doc = await c.get(frame_url, headers=viewing)
            assert doc.status_code == 200 and doc.json()["text"] == ""
            assert (
                await c.get(frame_url, headers={**viewing, "If-None-Match": doc.headers["etag"]})
            ).status_code == 304
            save = dict(
                action="save-frame",
                project_id="new-lab",
                text="## Method\n\nSynthetic sample!",
                revision=doc.json()["revision"],
            )
            confirm = {**headers, "X-Portal-Project": "save-frame"}
            assert (await c.post(endpoint, json=save, headers=headers)).status_code == 400
            assert (
                await c.post(endpoint, json=save, headers={**confirm, "X-Project-Key": "invalid"})
            ).status_code == 403
            assert (
                await c.post(
                    endpoint, json=save, headers={**confirm, "Origin": "https://example.invalid"}
                )
            ).status_code == 403
            assert (
                await c.post(endpoint, json=dict(save, path="../readme"), headers=confirm)
            ).status_code == 400
            assert (await c.post(endpoint, json=save, headers=confirm)).status_code == 200
            assert (await c.post(endpoint, json=save, headers=confirm)).status_code == 409
            assert (await c.get(frame_url, headers=viewing)).json()["text"] == save["text"]
            assert "Synthetic sample!" not in (await c.get("/api/catalog")).text
            item = d["experiments"][0]["artifacts"][0]
            url = "/api/artifacts/" + item["id"]
            assert (await c.get(url)).status_code == 200
            assert (
                await c.post(endpoint, json=dict(data, action="pause"), headers=headers)
            ).status_code == 200
            assert (await c.get(url)).status_code == 404

    asyncio.run(run())


def test_no_binding_io_during_daily_start(tmp_path: Path) -> None:
    """An approved pinned file is rechecked only when the reader actually opens it."""
    from app import artifacts, science

    base = tmp_path.resolve()
    file = base / "data/example.txt"
    file.parent.mkdir()
    file.write_text("before")
    pin = artifacts.describe(base, "data/example.txt")
    target = dict(pin, id="frozen", path="study/data/example.txt", preview="metadata")
    snapshot = dict(issues=[], experiments=[dict(key="demo/a", artifacts=[target])])
    collection = science.Collection.__new__(science.Collection)
    collection.base = base
    collection.notices = {}
    collection.relative = "study"
    collection.files = {pin["path"]: pin["id"]}
    collection.entries = [dict(key="demo/a", views=[dict(artifact="frozen", src=pin["path"])])]
    collection.code = b""
    collection.title = "Sample"
    collection.name = "sample"
    catalog = api.Catalog(base, base / "empty.json")
    catalog.data = snapshot
    assert catalog.links is None
    with patch("app.safe.opened", side_effect=AssertionError):
        catalog.attach({"sample": collection}, None)
    bound = catalog.bound
    assert target["preview"] == "text"
    assert "before" in str(artifacts.preview(*bound["frozen"]))
    file.write_text("after")
    with pytest.raises(ValueError):
        artifacts.preview(*bound["frozen"])


def test_registry_damage_revokes_access(links: Links) -> None:
    path = links.parent / "demo"
    path.mkdir()
    links.edit(Change(action="register", project_id="demo"), set())
    engine = links.watcher.engine
    assert len(engine.refresh()["projects"]) == 1
    (links.folder / "registry.json").write_text("{")
    assert not engine.refresh()["projects"]
    assert links.registry_issue


def test_creation_failure_keeps_one_ledger(links: Links) -> None:
    cmd = Change(action="create", project_id="new-lab", title="Lab")
    with (
        patch("app.management.save", side_effect=OSError),
        pytest.raises(management.Denied, match="생성됐습니다"),
    ):
        links.edit(cmd, set())
    path = links.parent / "new-lab"
    original = (path / reservations.NAME).read_bytes()
    links.edit(Change(action="register", project_id="new-lab"), set())
    assert (path / reservations.NAME).read_bytes() == original


def test_read_only_allowlist(links: Links) -> None:
    """An operator may disable creation and authorize one existing folder only."""
    locked = Links(
        dict(root=str(links.root), create=False, excluded=["held"], only=["example"]),
        links.folder.parent,
    )
    with pytest.raises(management.Denied):
        locked.edit(Change(action="create", project_id="example", title="New"), set())
    assert not (links.parent / "example").exists()
    with patch("app.safe.directory", side_effect=AssertionError), pytest.raises(management.Denied):
        locked.edit(Change(action="register", project_id="other"), set())
    (links.parent / "example").mkdir()
    locked.edit(Change(action="register", project_id="example"), set())
    assert locked.active() == ("example",)
    assert not list((links.parent / "example").iterdir())


def test_new_project_producer_roundtrip(links: Links) -> None:
    import argparse

    from app import workflow

    links.edit(Change(action="create", project_id="fresh", title="New"), set())
    path = links.parent / "fresh"
    engine = links.watcher.engine
    assert not engine.refresh()["experiments"]
    workflow.initialize(path / "series/OBS", "Timeline", True)
    folder = workflow._allocate(
        path,
        argparse.Namespace(
            operation="allocate-experiment", series_id="OBS", title="Observation", slug="trial"
        ),
    )
    assert (path / "experiments" / folder / "experiment.yaml").is_file()
    snapshot = engine.refresh()
    assert snapshot["projects"][0]["series"] == [dict(id="OBS", title="Timeline")]
    assert snapshot["experiments"][0]["key"] == "fresh/OBS-001"
    assert snapshot["experiments"][0]["experiment_uid"] == reservations.owners(path)["obs-001"]
    assert not snapshot["issues"]


def test_migration_approves_one_folder_not_its_namespace(links: Links) -> None:
    """Permit reading a reviewed replacement, never creating or reusing it."""
    from app import workflow

    pid = "held-reviewed"
    path = links.parent / pid
    workflow.initialize(path, "Reviewed", False)
    settings = dict(
        root=str(links.root),
        excluded=["held"],
        create=True,
        migrated_projects={pid: path.stat().st_ino},
        edit_frames=True,
    )
    live = Links(settings, links.folder.parent)
    with pytest.raises(management.Denied):
        live.edit(Change(action="create", project_id=pid, title="No"), set())
    live.edit(Change(action="register", project_id=pid), {pid})
    assert live.active() == (pid,)
    with pytest.raises(ValueError):
        live.manuscript(pid)
    with patch("app.safe.directory", side_effect=AssertionError), pytest.raises(management.Denied):
        live.inspect("held-other")
    with pytest.raises(ValueError):
        Links(dict(settings, frame_folders=settings["migrated_projects"]), links.folder.parent)
    path.rename(links.parent / "old")
    workflow.initialize(path, "Wrong", False)
    assert not live.active()
    live.edit(Change(action="remove", project_id=pid), set())
    with pytest.raises(ValueError):
        live.edit(Change(action="register", project_id=pid), set())


def test_released_project_is_pinned_but_works_like_any_other(links: Links) -> None:
    """Lifting a hold opens one exact folder, never the protected word."""
    from app import workflow

    pid = "held-finished"
    path = links.parent / pid
    workflow.initialize(path, "Finished", False)
    policy = dict(
        root=str(links.root),
        excluded=["held"],
        create=True,
        released_projects={pid: path.stat().st_ino},
        edit_frames=True,
    )
    live = Links(policy, links.folder.parent)
    with pytest.raises(management.Denied):
        live.edit(Change(action="create", project_id=pid, title="No"), set())
    live.edit(Change(action="register", project_id=pid), {pid})
    assert live.active() == (pid,) and pid not in live.migrated
    assert live.manuscript(pid)[0] == path
    with pytest.raises(management.Denied):
        live.inspect("held-other")
    with pytest.raises(ValueError):
        Links(dict(policy, migrated_projects=policy["released_projects"]), links.folder.parent)
    with pytest.raises(ValueError):
        Links(dict(policy, released_projects={"free": 1}), links.folder.parent)
    path.rename(links.parent / "old")
    workflow.initialize(path, "Wrong", False)
    assert not live.active()


def test_migration_preserves_frozen_graph_and_conflict_checks() -> None:
    """The in-memory transition is scoped; old handles must not leak back."""
    previous = dict(key="lab/A", project_id="lab")
    unrelated = dict(key="other/B", project_id="other")
    label = dict(id="project:lab", project_id="lab", kind="project")
    node = dict(id="experiment:lab/A", project_id="lab", kind="experiment")
    edge = dict(source=node["id"], target=label["id"], type="included_in")
    snapshot = dict(
        indexed_at="a",
        experiments=[previous, unrelated],
        issues=[],
        projects=[dict(id="lab", series=[])],
        publications=[],
        graph=dict(nodes=[label, node], edges=[edge]),
    )
    saved = json.dumps(snapshot)
    baseline = supplement.retire(snapshot, {"lab"})
    assert baseline["experiments"] == [unrelated] and baseline["graph"] == dict(
        nodes=[label], edges=[]
    )
    fresh = dict(snapshot, indexed_at="b", experiments=[dict(previous, runs=[], artifacts=[])])
    live, _ = supplement.direct(baseline, fresh)
    assert [e["key"] for e in live["experiments"]] == ["lab/A", "other/B"]
    assert live["graph"] == snapshot["graph"]
    assert supplement.direct(snapshot, fresh)[0]["issues"]
    assert json.dumps(snapshot) == saved


def test_imported_bookmarks_require_pinned_revision() -> None:
    item = dict(id="current")
    exp = dict(
        key="lab/A", project_id="lab", artifacts=[item], runs=[dict(run_id="r1", artifacts=[item])]
    )
    fresh = dict(experiments=[exp])
    view = dict(artifact="current", former_artifact="old")
    groups = [dict(entries=[dict(key="lab/A", views=[view])])]
    record = supplement.bookmarks(fresh, {"lab": 1}, groups)["experiments"][0]
    assert record["artifacts"][0]["former_id"] == "old"
    assert "former_id" not in record["runs"][0]["artifacts"][0]
    assert "former_id" not in item
    item["id"] = "changed"
    assert supplement.bookmarks(fresh, {"lab": 1}, groups) == fresh


def test_registration_connects_a_system_to_its_project() -> None:
    nodes = [
        {"id": "project:radio", "path": "projects/radio"},
        {"id": "system:radio", "path": "systems/radio"},
        {"id": "system:lone", "path": "systems/lone"},
    ]
    entries = [{"path": "projects/radio"}, {"path": "systems/radio"}, {"path": "systems/lone"}]
    data = {"graph": {"nodes": nodes, "edges": []}, "storage": [{"id": "ssd", "entries": entries}]}
    apps = [
        {"id": "radio", "kind": "system", "path": "projects/radio/app", "project_id": "radio"},
        {"id": "lone", "kind": "system", "path": "systems/lone"},
        {"id": "gone", "kind": "system", "path": "projects/gone", "project_id": "radio"},
    ]
    linked = supplement.connect(data, apps)
    edge = dict(source="system:radio", target="project:radio", type="included_in")
    assert linked["graph"]["edges"] == [dict(edge, evidence="registry")]
    paths = [n["path"] for n in linked["graph"]["nodes"]]
    assert paths == ["projects/radio", "projects/radio/app", "systems/lone"]
    assert linked["storage"][0]["entries"] == [entries[0], entries[2]]
    assert supplement.connect(linked, apps) == linked
    assert data["graph"]["edges"] == [] and nodes[1]["path"] == "systems/radio"
