"""Bounded polling, interruption and recovery across synthetic workspaces."""

import json
import os
import shutil
import time
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from app import contract, discovery, index, settings


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path.resolve()
    for kind in ("minimal", "full"):
        shutil.copytree(
            index.PORTAL / "templates" / kind, base / "projects/demo/experiments" / kind
        )
    return base


def test_incremental_metadata_view_and_files(root: Path) -> None:
    engine = discovery.Incremental(root, root / "index.json")
    exp = root / "projects/demo/experiments/full"
    run = exp / "runs/r01"
    assert len(engine.refresh()["experiments"]) == 2
    with patch.object(contract, "load_experiment", wraps=contract.load_experiment) as parse:
        assert engine.refresh() is None
        parse.assert_not_called()
        (run / "metrics.json").write_text('{"n":{"value":42}}')
        changed = engine.refresh()
        assert engine.changed == 1
        assert parse.call_count == 1
        assert parse.call_args.args[0] == exp
    actual = next(x for x in changed["experiments"] if x["experiment_id"] == "DEMO-002")
    assert actual["runs"][0]["metrics"]["n"]["value"] == 42
    (run / "config.yaml").write_text("size: 100\n")
    assert engine.refresh() and engine.changed == 1
    (run / "errors.csv").write_text("a,b\n3,4\n")
    assert engine.refresh() and engine.changed == 1
    (run / "errors.csv").unlink()
    assert engine.refresh()["issues"]
    (run / "errors.csv").write_text("a,b\n1,2\n")
    assert not engine.refresh()["issues"]
    (exp / "report.md").write_text("changed")
    assert engine.refresh() and engine.changed == 1
    file = run / "run.yaml"
    data = yaml.safe_load(file.read_text())
    data["status"] = "paused"
    data["artifacts"].append({"path": "reports/next.md", "kind": "report"})
    file.write_text(yaml.safe_dump(data))
    assert engine.refresh()["issues"]
    (run / "reports").mkdir()
    (run / "reports/next.md").write_text("New")
    assert not engine.refresh()["issues"]
    view = "schema_version: 1\ntabs: [{id: results-view, title: Changed}]\n"
    (run / "view.yaml").write_text(view)
    assert engine.refresh() and engine.changed == 1
    (exp / "view.yaml").write_text(view)
    assert engine.refresh() and engine.changed == 1
    (exp.parent.parent / "view.yaml").write_text(view)
    assert engine.refresh() and engine.changed == 2
    (exp.parent.parent / "publications.yaml").write_text("bad: [")
    assert engine.refresh()["issues"] and engine.changed == 0


def test_appearance_movement_removal_and_cache_recovery(root: Path) -> None:
    cache = root / "index.json"
    engine = discovery.Incremental(root, cache)
    engine.refresh()
    new_project = root / "projects/fresh"
    new_project.mkdir()
    assert len(engine.refresh()["projects"]) == 2
    (new_project / "series/FRAME").mkdir(parents=True)
    assert any(p["series"] for p in engine.refresh()["projects"])
    exp = root / "projects/demo/experiments/full"
    duplicate = exp.parent / "duplicate"
    shutil.copytree(exp, duplicate)
    assert len(engine.refresh()["experiments"]) == 1
    shutil.rmtree(duplicate)
    assert len(engine.refresh()["experiments"]) == 2
    moved = exp.rename(exp.with_name("moved"))
    assert any(e["path"].endswith("/moved") for e in engine.refresh()["experiments"])
    new = moved / "runs/r02"
    shutil.copytree(moved / "runs/r01", new)
    assert engine.refresh()["issues"]
    record = new / "run.yaml"
    record.write_text(record.read_text().replace("r01", "r02"))
    assert any(len(e["runs"]) == 2 for e in engine.refresh()["experiments"])
    shutil.rmtree(moved)
    assert len(engine.refresh()["experiments"]) == 1
    cache.write_text("{")
    assert engine.refresh()["experiments"]
    cache.unlink()
    assert engine.refresh()["experiments"]
    assert json.loads(cache.read_text())["issues"] == []


def test_watch_does_not_visit_ignored_roots(root: Path) -> None:
    engine = discovery.Incremental(root, root / "index.json")
    study = root / "projects/demo/experiments/full"
    external = root / "other"
    external.mkdir()
    (root / "projects/alias").symlink_to(external)
    engine.refresh()
    for path in (
        study / ".git",
        study / "node_modules",
        study / "large",
        root / "projects/venv",
        root / "projects/.cache",
    ):
        path.mkdir()
        (path / "experiment.yaml").write_text("ignored")
    assert engine.refresh() is None
    (study / "runs/r01/view.yaml").symlink_to(external / "view.yaml")
    assert engine.refresh()["issues"]
    (external / "view.yaml").write_text("untrusted")
    assert engine.refresh() is None


def test_interrupt_and_debounce_keep_previous_snapshot(root: Path) -> None:
    cache = root / "index.json"
    engine = discovery.Incremental(root, cache)
    engine.refresh()
    before = cache.read_bytes()
    doc = root / "projects/demo/experiments/minimal/experiment.yaml"
    doc.write_text(doc.read_text().replace("planned", "paused"))
    with patch.object(os, "replace", side_effect=OSError("interruption")), pytest.raises(OSError):
        engine.refresh()
    assert cache.read_bytes() == before

    def race() -> bool:
        doc.write_text(doc.read_text().replace("paused", "running"))
        return True

    assert engine.refresh(settle=race) is None
    assert cache.read_bytes() == before
    assert engine.refresh() and engine.changed == 1
    assert engine.refresh() is None


@pytest.mark.parametrize("enabled", [True, False])
def test_startup_reconciles_deleted_dependencies(root: Path, enabled: bool) -> None:
    cache = root / "index.json"
    folder = root / "projects/demo/experiments/full"
    override = folder / "view.yaml"
    override.write_text("schema_version: 1\ntabs: [{id: results-view, title: Changed}]\n")
    initial = index.rebuild(root, cache)
    override.unlink()
    (folder / "report.md").unlink()
    watcher = discovery.Watcher(root, cache)
    watcher.enabled = enabled
    watcher.start()
    try:
        data = json.loads(cache.read_bytes())
        assert data["indexed_at"] != initial["indexed_at"]
        study = next(e for e in data["experiments"] if e["experiment_id"] == "DEMO-002")
        assert study["status"] == "partial"
        assert not any(s["scope"] == "experiment" for s in study["view"]["sources"])
        assert watcher.engine.refresh() is None
    finally:
        watcher.stop()


@pytest.mark.parametrize("enabled", [True, False])
def test_background_and_manual_polling(root: Path, enabled: bool) -> None:
    cache = root / "index.json"
    initial = index.rebuild(root, cache)
    watcher = discovery.Watcher(root, cache)
    watcher.interval, watcher.debounce, watcher.enabled = 0.035, 0.01, enabled
    watcher.start()
    initial = json.loads(cache.read_bytes())
    try:
        doc = root / "projects/demo/experiments/minimal/experiment.yaml"
        doc.write_text(doc.read_text().replace("planned", "running"))
        if not enabled:
            time.sleep(0.15)
            assert json.loads(cache.read_bytes())["indexed_at"] == initial["indexed_at"]
            watcher.request()
        for _ in range(100):
            if any(e["status"] == "running" for e in json.loads(cache.read_bytes())["experiments"]):
                break
            time.sleep(0.02)
        else:
            pytest.fail("No publication")
        assert watcher.status()["error"] is None
    finally:
        watcher.stop()
    assert not watcher._thread.is_alive()


def test_private_poll_settings(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CONFIG", root)
    monkeypatch.setattr(settings, "ROOT", root)
    path = root / "discovery.yaml"
    path.write_text("schema_version: 1\nenabled: false\n")
    assert not discovery.Watcher(root, root / "cache.json").enabled
    path.write_text("schema_version: 1\ninterval: 0\n")
    watcher = discovery.Watcher(root, root / "cache.json")
    assert not watcher.enabled and watcher.status()["error"]


def test_busy_output_does_not_block_other_experiments(root: Path) -> None:
    engine = discovery.Incremental(root, root / "index.json")
    engine.refresh()
    base = root / "projects/demo/experiments"
    report = base / "full/report.md"
    manifest = base / "minimal/experiment.yaml"
    report.write_text("under construction")
    manifest.write_text(manifest.read_text().replace("planned", "running"))

    def writer() -> bool:
        report.write_text("done")
        return True

    catalog = engine.refresh(settle=writer)
    assert engine.changed == 1
    assert any(e["status"] == "running" for e in catalog["experiments"])
    assert engine.refresh() and engine.changed == 1
    assert engine.refresh() is None


def test_asset_replaced_during_publication(root: Path) -> None:
    engine = discovery.Incremental(root, root / "index.json")
    original = index.build

    def replace(*args, **kwargs):
        data = original(*args, **kwargs)
        (root / "projects/demo/experiments/full/report.md").write_text("different contents")
        return data

    with patch.object(index, "build", side_effect=replace):
        assert engine.refresh() is None
    assert engine.refresh() and engine.refresh() is None


def test_incomplete_run_isolated_from_other_results(root: Path) -> None:
    base = root / "projects/demo/experiments/full"
    other = base / "runs/r02"
    other.mkdir()
    (other / "run.yaml").write_text("bad: [")
    with pytest.raises(ValueError):
        contract.load_experiment(base)
    data = index.build(root)
    exp = next(e for e in data["experiments"] if e["experiment_id"] == "DEMO-002")
    assert len(exp["runs"]) == 1 and exp["runs"][0]["run_id"] == "r01"
    assert exp["status"] == "partial" and data["issues"]


def test_missing_asset_created_while_publishing(root: Path) -> None:
    report = root / "projects/demo/experiments/full/report.md"
    report.unlink()
    engine = discovery.Incremental(root, root / "index.json")
    original = index.build

    def replace(*args, **kwargs):
        data = original(*args, **kwargs)
        report.write_text("Ready")
        return data

    with patch.object(index, "build", side_effect=replace):
        assert engine.refresh() is None
    assert not engine.refresh()["issues"]
    assert engine.refresh() is None


def test_empty_startup_without_root(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    absent = root / "empty"
    monkeypatch.setattr(settings, "ROOT", absent)
    monkeypatch.setattr(settings, "MODE", "empty")
    monkeypatch.setattr(settings, "PRIVATE", False)
    cache = root / "cache.json"
    watcher = discovery.Watcher(absent, cache)
    watcher.start()
    try:
        assert not watcher.enabled and watcher.status()["error"] is None
        assert not absent.exists()
        assert json.loads(cache.read_bytes())["experiments"] == []
    finally:
        watcher.stop()
