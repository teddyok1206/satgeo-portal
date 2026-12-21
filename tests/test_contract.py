"""Offline producer/consumer integration in throwaway, isolated project trees."""

import argparse
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
import yaml

from app import contract

TEMPLATES = Path(__file__).parent.parent / "templates"


def _cli(*args: str) -> int:
    parser = argparse.ArgumentParser()
    contract.add_commands(parser.add_subparsers(required=True))
    options = parser.parse_args(args)
    return options.func(options)


def _init(folder: Path, identifier: str = "DEMO-001") -> int:
    return _cli(
        "init-experiment",
        str(folder),
        "--project-id",
        "demo",
        "--series-id",
        "DEMO",
        "--experiment-id",
        identifier,
        "--title",
        "검증용 실험",
    )


@pytest.fixture
def target(tmp_path: Path) -> Path:
    project = tmp_path.resolve() / "projects" / "demo"
    assert _cli("init-project", str(project), "--title", "Synthetic") == 0
    return project / "experiments" / "DEMO-001_test"


@pytest.fixture
def full(target: Path) -> Path:
    shutil.copytree(TEMPLATES / "full", target)
    return target


def test_templates_and_consumer(full: Path) -> None:
    contract.VALIDATOR.check_schema(contract.VALIDATOR.schema)
    minimal = contract.load_experiment(TEMPLATES / "minimal")
    assert minimal["runs"] == []
    standalone = contract.read_record(TEMPLATES / "run", "run.yaml")
    contract.check_schema(standalone, run=True)
    assert minimal["experiment_id"] == standalone["experiment_id"]
    record = contract.load_experiment(full)
    assert record["experiment_id"] == "DEMO-002"
    run = record["runs"][0]
    assert run["configuration"] == {"unit": "m", "exclude_missing": True}
    assert run["metrics"]["mae"]["value"] == 1.5
    assert run["artifacts"][0]["path"] == "errors.csv"
    assert _cli("validate", str(full / "runs/r01/run.yaml")) == 0


def test_offline_mock_agent(target: Path) -> None:
    assert _init(target) == 0
    original = (target / "experiment.yaml").read_bytes()
    for number in ("r01", "r02"):
        folder = target / "runs" / number
        assert _cli("init-run", str(folder)) == 0
        filename = folder / "run.yaml"
        data = yaml.safe_load(filename.read_text())
        assert data["status"] == "planned"
        data["status"] = "interrupted" if number == "r01" else "completed"
        data["metrics"] = {"count": {"value": 0}}
        data["extra_field"] = {"custom": True}
        temporary = folder / ".run.tmp"
        temporary.write_text(yaml.safe_dump(data))
        temporary.replace(filename)
    result = contract.load_experiment(target)
    assert [(run["run_id"], run["status"]) for run in result["runs"]] == [
        ("r01", "interrupted"),
        ("r02", "completed"),
    ]
    assert result["runs"][1]["extra_field"]["custom"]
    assert (target / "experiment.yaml").read_bytes() == original
    assert _cli("validate", str(target / "experiment.yaml")) == 0
    assert _cli("validate", str(target / "runs/r03/run.yaml")) != 0


def test_concurrent_exp_and_run_id_claim(target: Path) -> None:
    """Two same-ID claims on different folders must not both succeed."""
    barrier = Barrier(2)

    def claim(folder: Path) -> int:
        barrier.wait(timeout=5)
        return _init(folder)

    def claim_run(folder: Path) -> int:
        barrier.wait(timeout=5)
        return _cli("init-run", str(folder))

    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = [target, target.with_name("other")]
        assert sorted(pool.map(claim, paths)) == [0, 2]
        (experiment,) = target.parent.iterdir()
        run = experiment / "runs/r01"
        assert sorted(pool.map(claim_run, [run, run])) == [0, 2]
    assert _cli("validate", str(experiment)) == 0
    assert list(run.iterdir()) == [run / "run.yaml"]


def test_detect_manual_duplicate_and_reject_replace(target: Path) -> None:
    assert _init(target) == 0
    before = (target / "experiment.yaml").read_bytes()
    assert _init(target, "DEMO-003") != 0
    assert _init(target.with_name("new-folder"), "demo-001") != 0
    assert (target / "experiment.yaml").read_bytes() == before
    empty = target.with_name("empty")
    empty.mkdir()
    assert _init(empty, "DEMO-003") != 0
    assert not list(empty.iterdir())
    assert not list(target.parent.glob(".portal-*"))
    duplicate = target.with_name("second")
    shutil.copytree(target, duplicate)
    assert _cli("validate", str(target)) != 0


def test_guard_explicit_destinations(target: Path) -> None:
    assert _init(target.parent.parent / "wrong") != 0
    assert _init(target.parent / ".hidden") != 0
    assert _init(target, "../escape") != 0
    assert not target.parent.exists()
    assert _init(target) == 0
    assert _cli("init-run", str(target / "r01")) != 0
    assert _cli("init-run", str(target / "runs/r01"), "--run-id", "r02") != 0
    assert not (target / "runs").exists()


def test_no_symlink_ancestors_or_artifacts(target: Path, tmp_path: Path) -> None:
    outside = tmp_path.resolve() / "outside"
    outside.mkdir()
    target.parent.symlink_to(outside, target_is_directory=True)
    assert _init(target) != 0
    assert not list(outside.iterdir())
    target.parent.unlink()
    shutil.copytree(TEMPLATES / "full", target)
    report = target / "report.md"
    report.rename(outside / "report.md")
    report.symlink_to(outside / "report.md")
    with pytest.raises(ValueError):
        contract.load_experiment(target)


@pytest.mark.parametrize(
    "suffix",
    [
        "title: duplicate",
        "extra: {x: 1, x: 2}",
        "extra: &origin [*origin]",
        "extra: !!python/object:builtins.dict {}",
        "extra: !!binary YQ==",
        "extra: .nan",
        "extra: 9007199254740992",
        "extra: " + "[" * 40 + "]" * 40,
        "extra: " + "x" * contract.MAX_BYTES,
        "extra: {1: 2}",
        "---\nextra: 1",
        "runs: []",
        "created_at: 2026-02-30",
        "metrics: {x: {value: true}}",
        "metrics_file: ../metrics.json",
        "config_file: hidden.yaml",
        "parent_experiments: [DEMO-001]",
    ],
)
def test_reject_unsafe_or_ambiguous_metadata(target: Path, suffix: str) -> None:
    shutil.copytree(TEMPLATES / "minimal", target)
    with (target / "experiment.yaml").open("a") as stream:
        stream.write(suffix + "\n")
    with pytest.raises(ValueError):
        contract.load_experiment(target)


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        "[]",
        '{"mae":{"value":NaN}}',
        '{"mae":{"value":1e400}}',
        '{"mae":{"value":1,"value":2}}',
        '{"mae":{"value":1,"direction":"up"}}',
    ],
)
def test_reject_invalid_metrics(full: Path, raw: str) -> None:
    manifest = full / "runs/r01/run.yaml"
    data = yaml.safe_load(manifest.read_text())
    data["artifacts"] = []
    manifest.write_text(yaml.safe_dump(data))
    (full / "runs/r01/metrics.json").write_text(raw)
    with pytest.raises(ValueError):
        contract.load_experiment(full)


def test_reject_unsupported_version_wrong_run_and_false_completion(full: Path) -> None:
    file = full / "runs/r01/run.yaml"
    original = yaml.safe_load(file.read_text())
    for key, value in (
        ("schema_version", "2.0"),
        ("experiment_id", "DEMO-003"),
        ("run_id", "r02"),
        ("metrics", {}),
        ("configuration", {}),
    ):
        file.write_text(json.dumps({**original, key: value}))
        with pytest.raises(ValueError):
            contract.load_experiment(full)
    del original["metrics_file"]
    original["artifacts"] = []
    file.write_text(json.dumps(original))
    with pytest.raises(ValueError):
        contract.load_experiment(full)
    original["status"] = "failed"
    file.write_text(json.dumps(original))
    assert contract.load_experiment(full)["runs"][0]["status"] == "failed"


def test_missing_empty_sensitive_and_escape_artifacts(full: Path) -> None:
    (full / "empty.txt").touch()
    (full / "password.txt").write_text("test-only")
    file = full / "experiment.yaml"
    data = yaml.safe_load(file.read_text())
    for path in (
        "../report.md",
        "missing.txt",
        "empty.txt",
        "password.txt",
        "/etc/passwd",
        "file:///report.md",
        ".hidden.md",
        "experiment.yaml",
    ):
        data["artifacts"][0]["path"] = path
        file.write_text(yaml.safe_dump(data))
        with pytest.raises(ValueError):
            contract.load_experiment(full)
