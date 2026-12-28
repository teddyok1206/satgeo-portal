"""Exercise declarative producer operations on new disposable studies."""

import argparse
import fcntl
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import pytest
import yaml

from app import contract, index, producer, safe


def call(operation: str, path: Path, *args: str) -> int:
    """Use exactly the offline argument parser used by the portal."""
    parser = argparse.ArgumentParser()
    contract.add_commands(parser.add_subparsers(required=True))
    ns = parser.parse_args([operation, str(path), *args])
    return ns.func(ns)


def allocate(project: Path, slug: str) -> int:
    return call(
        "allocate-experiment", project, "--series-id", "OBS", "--slug", slug, "--title", "합성 연구"
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    project = tmp_path.resolve() / "projects/lab"
    assert call("init-project", project, "--title", "가상 실험실") == 0
    return project


def test_initialization_and_concurrent_allocation(
    project: Path, capsys: pytest.CaptureFixture
) -> None:
    series = project / "series/OBS"
    assert call("init-project", project, "--title", "other") == 2
    assert call("init-series", series, "--title", "관측") == 0
    assert call("init-series", series, "--title", "other") == 2
    assert call("next-id", project, "--series-id", "OBS") == 0
    assert "OBS-001" in capsys.readouterr().out
    assert not (project / "experiments").exists()
    (project / "experiments/OBS-012_legacy").mkdir(parents=True)
    barrier = Barrier(5)

    def claim(_: int) -> int:
        barrier.wait(timeout=5)
        return allocate(project, "replicate")

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(claim, range(5))) == [0] * 5
    assert call("next-id", project, "--series-id", "OBS") == 0
    assert capsys.readouterr().out.strip().endswith("OBS-018")
    catalog = index.build(project.parent.parent)
    assert not catalog["issues"]
    assert catalog["projects"][0]["title"] == "가상 실험실"
    assert catalog["projects"][0]["series"][0]["title"] == "관측"
    assert sorted(e["experiment_id"] for e in catalog["experiments"]) == [
        f"OBS-{n:03}" for n in range(13, 18)
    ]


def test_run_and_experiment_edit_lifecycle(project: Path) -> None:
    assert allocate(project, "check") == 0
    exp = project / "experiments/OBS-001_check"
    run = exp / "runs/r01"
    assert call("init-run", run) == 0
    assert call("set-status", exp, "running", "--expected", "planned") == 0
    assert call("set-status", exp, "paused", "--expected", "planned") == 2
    assert call("add-dataset", run, "point-set-01") == 0
    assert call("set-status", run, "running") == 0
    manifest = run / "run.yaml"
    before = manifest.read_bytes()
    assert call("set-status", run, "completed") == 2
    assert call("set-status", exp, "completed") == 2
    assert call("add-dataset", run, "point-set-01") == 2
    assert call("add-artifact", run, "future.md") == 2
    assert call("attach-files", run, "--config") == 2
    assert manifest.read_bytes() == before
    (run / "report.md").write_text("## 결과\n측정 완료")
    (run / "metrics.json").write_text(json.dumps({"n": {"value": 2}}))
    (run / "config.yaml").write_text("size: 42\n")
    assert call("attach-files", run, "--metrics", "--config") == 0
    assert (
        call("add-artifact", run, "report.md", "--artifact-id", "result", "--kind", "report") == 0
    )
    assert call("add-artifact", run, "report.md") == 2
    assert call("set-status", run, "completed") == 0
    assert contract.load_experiment(exp)["status"] == "running"
    assert call("set-status", exp, "completed") == 0
    assert call("set-status", exp, "running") == 2
    assert call("add-dataset", run, "other") == 2
    assert call("validate", exp) == 0
    record = contract.load_experiment(exp)
    assert record["runs"][0]["configuration"] == {"size": 42}
    assert record["runs"][0]["artifacts"][0]["artifact_id"] == "result"
    assert call("set-status", exp, "archived") == 0
    assert contract.load_experiment(exp)["archived_status"] == "completed"


def test_parallel_updates_preserve_datasets_and_extensions(project: Path) -> None:
    assert allocate(project, "edits") == 0
    exp = project / "experiments/OBS-001_edits"
    with (exp / "experiment.yaml").open("a") as out:
        out.write("working_tree_dirty: true\nmy_extension: {value: 1}\n")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(lambda i: call("add-dataset", exp, f"data-{i}"), range(4))) == [0] * 4
    data = contract.load_experiment(exp)
    assert data["my_extension"]["value"] == 1
    assert sorted(data["datasets"]) == [f"data-{i}" for i in range(4)]
    assert index.build(project.parent.parent)["experiments"][0]["working_tree_dirty"] is True
    for state in ("running", "paused", "cancelled"):
        assert call("set-status", exp, state) == 0
    assert call("set-status", exp, "completed") == 2


def test_reject_alias_mutation(project: Path) -> None:
    assert allocate(project, "one") == 0
    exp = project / "experiments/OBS-001_one"
    manifest = exp / "experiment.yaml"
    original = manifest.read_bytes()
    (exp / "link.md").symlink_to(manifest)
    assert call("add-artifact", exp, "link.md") == 2
    alias = project / "alias"
    alias_extra = project / "alias-extra"
    alias.hardlink_to(manifest)
    alias_extra.hardlink_to(manifest)
    assert call("set-status", exp, "failed") == 2
    alias.unlink()
    alias_extra.unlink()
    alias.symlink_to(project)
    assert call("set-status", alias / "experiments" / exp.name, "failed") == 2
    assert manifest.read_bytes() == original
    (project / "project.yaml").write_text(yaml.safe_dump({"bad": True}))
    catalog = index.build(project.parent.parent)
    assert catalog["issues"] and len(catalog["experiments"]) == 1


def test_archive_excludes_new_runs_and_edits(project: Path) -> None:
    assert allocate(project, "archive") == 0
    exp = project / "experiments/OBS-001_archive"
    run = exp / "runs/r01"
    publish = producer._publish

    def checked_publish(*args):
        # A competing archive cannot pass the experiment lock while publishing.
        with safe.directory(exp) as contender, pytest.raises(BlockingIOError):
            fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
        publish(*args)

    with patch.object(producer, "_publish", side_effect=checked_publish):
        assert call("init-run", run) == 0
    assert call("set-status", exp, "archived") == 0
    assert call("init-run", exp / "runs/r02") == 2
    assert call("set-status", run, "running") == 2
    assert call("add-dataset", run, "new") == 2
    assert contract.load_experiment(exp)["runs"][0]["status"] == "planned"
