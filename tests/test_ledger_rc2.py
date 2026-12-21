"""Lossless metadata writes and durable project identities in disposable roots."""

import argparse
import contextlib
import io
import json
import os
import shutil
import stat
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from app import contract, index, producer

LEDGER = "experiment-reservations.json"


def cli(*args: str | Path) -> tuple[int, str]:
    """Run the public offline parser against the active checkout only."""
    parser = argparse.ArgumentParser()
    contract.add_commands(parser.add_subparsers(required=True))
    opts = parser.parse_args(list(map(str, args)))
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = opts.func(opts)
    return code, out.getvalue().strip()


def allocate(project: Path, slug: str = "night", series: str = "OBS") -> tuple[int, str]:
    return cli(
        "allocate-experiment", project, "--series-id", series, "--slug", slug, "--title", slug
    )


def explicit(project: Path, identifier: str, series: str = "OBS") -> int:
    return cli(
        "init-experiment",
        project / "experiments/custom",
        "--project-id",
        project.name,
        "--series-id",
        series,
        "--experiment-id",
        identifier,
        "--title",
        "new",
    )[0]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    result = tmp_path.resolve() / "projects/lab"
    assert cli("init-project", result, "--title", "Synthetic")[0] == 0
    return result


def write(project: Path, suffix: str) -> Path:
    exp = project / "experiments/OBS-001"
    exp.mkdir(parents=True)
    (exp / "experiment.yaml").write_text(
        "schema_version: '1.0'\nproject_id: lab\nseries_id: OBS\nexperiment_id: OBS-001\n"
        "title: Synthetic\nstatus: planned\n" + suffix + "\n"
    )
    return exp


def test_ex03_roundtrip(project: Path) -> None:
    exp = write(
        project,
        r'parameters: {labels: ["a\x85b", "a b"], p: [true, 1, 1.0, null, 0.000001, -0.0, "한글"]}',
    )
    manifest = exp / "experiment.yaml"
    manifest.chmod(0o640)
    before = contract.read_record(exp, manifest.name)
    assert cli("validate", exp)[0] == 0
    code, _ = cli("set-status", exp, "running", "--expected", "planned")
    valid = cli("validate", exp)[0]
    after = contract.read_record(exp, manifest.name)
    print("EX-03", repr(before["parameters"]), repr(after["parameters"]), code, valid)
    assert code == valid == 0
    assert after.pop("status") == "running"
    del after["updated_at"], before["status"]
    assert json.dumps(after, sort_keys=True) == json.dumps(before, sort_keys=True)
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o640


def test_ex03_limit_refuses_unreadable_output(project: Path) -> None:
    exp = write(project, "parameters:\n  sweep: [" + ",".join(["0"] * 29982) + "]")
    file = exp / "experiment.yaml"
    before = file.read_bytes()
    assert cli("validate", exp)[0] == 0
    root = project.parent.parent
    cache = root / "snapshot.json"
    index.rebuild(root, cache)
    previous = cache.read_bytes()
    code = cli("set-status", exp, "running", "--expected", "planned")[0]
    valid = cli("validate", exp)[0]
    count = len(index.build(root)["experiments"])
    print("EX-03 29999", code, valid, count, before == file.read_bytes())
    assert (code, valid, count) == (2, 0, 1)
    assert before == file.read_bytes() and cache.read_bytes() == previous
    assert not list(exp.glob(".portal-*"))


@pytest.mark.parametrize(
    ("original", "replacement"), [("true", "1"), ("1", "1.0"), ("1.0", "true")]
)
def test_ex03_reject_nested_type_drift(project: Path, original: str, replacement: str) -> None:
    exp = write(project, f"private_extension: [{{flag: {original}}}]")
    manifest = exp / "experiment.yaml"
    before = manifest.read_bytes()
    dump = yaml.safe_dump

    def corrupt(data, *args, **kw):
        return dump({**data, "private_extension": [{"flag": json.loads(replacement)}]}, *args, **kw)

    with patch.object(yaml, "safe_dump", side_effect=corrupt):
        code = cli("set-status", exp, "paused")[0]
    assert code != 0 and before == manifest.read_bytes()
    assert not list(exp.glob(".portal-*"))


@pytest.mark.parametrize(
    "operation", ["init-project", "init-series", "allocate-experiment", "init-experiment"]
)
def test_ex03_initial_title(project: Path, operation: str) -> None:
    label = "a\x85b"
    folder = {
        "init-project": project.parent / "new",
        "init-series": project / "series/OBS",
        "allocate-experiment": project,
        "init-experiment": project / "experiments/fresh",
    }[operation]
    args = {
        "allocate-experiment": ["--series-id", "OBS", "--slug", "label"],
        "init-experiment": [
            "--project-id",
            "lab",
            "--series-id",
            "OBS",
            "--experiment-id",
            "OBS-001",
        ],
    }.get(operation, [])
    code, name = cli(operation, folder, "--title", label, *args)
    assert code == 0
    if operation == "allocate-experiment":
        folder = project / "experiments" / name
    path = next(folder.glob("*.yaml"))
    assert contract.read_record(folder, path.name)["title"] == label


def test_ex03_version_change_before_replace(project: Path) -> None:
    exp = write(project, "")
    manifest = exp / "experiment.yaml"
    original = manifest.read_bytes()
    sync = os.fsync

    def concurrent_edit(fd):
        sync(fd)
        manifest.write_bytes(original + b"# concurrent edit\n")

    with patch.object(os, "fsync", side_effect=concurrent_edit):
        code = cli("set-status", exp, "running")[0]
    assert code == 2
    assert manifest.read_bytes() == original + b"# concurrent edit\n"
    assert not list(exp.glob(".portal-*"))


def trial(project: Path, slug: str) -> Path:
    code, name = allocate(project, slug)
    assert code == 0
    exp = project / "experiments" / name
    run = exp / "runs/r01"
    assert cli("init-run", run)[0] == 0
    (run / "result.csv").write_text("value\n" + ("0" if slug == "night" else "255") + "\n")
    assert (
        cli("add-artifact", run, "result.csv", "--artifact-id", "result", "--kind", "table")[0] == 0
    )
    assert cli("set-status", run, "completed")[0] == 0
    assert cli("set-status", exp, "completed")[0] == 0
    return exp


def publish(folder: Path, identifier: str) -> None:
    (folder / "publications.yaml").write_text(
        "schema_version: 1\npublications:\n  - id: paper\n    kind: manuscript\n    title: Synthetic\n"
        "    sources:\n      - {project_id: lab, experiment_id: "
        + identifier
        + ", run_id: r01, artifact_id: result}\n"
    )


def test_ex01_unmoved_citation_after_move_and_reinstall(project: Path) -> None:
    root = project.parent.parent
    night = trial(project, "night")
    publish(project, "OBS-001")
    cache = root / "snapshot.json"
    original = (project / "publications.yaml").read_bytes()
    assert not index.rebuild(root, cache)["publications"][0]["sources"][0].get("missing")
    night.rename(root / "retained")
    assert index.rebuild(root, cache)["publications"][0]["sources"][0]["missing"]
    cache.unlink()
    copy = root / "copy"
    restored = copy / "projects/lab"
    shutil.copytree(project, restored)
    day = trial(restored, "day")
    after = index.rebuild(copy, copy / "new.json")["publications"][0]["sources"][0]
    print("EX-01", night.name, day.name, "unresolved", after.get("missing", False))
    assert day.name == "OBS-002_day" and after.get("missing")
    assert (restored / "publications.yaml").read_bytes() == original


def test_ex01_deleted_explicit_id_across_series(project: Path) -> None:
    assert explicit(project, "OBS-017") == 0
    shutil.rmtree(project / "experiments")
    code = explicit(project, "obs-017", "OTHER")
    nxt = cli("next-id", project, "--series-id", "OBS")
    print("EX-01 removed", code, nxt)
    assert code == 2 and nxt == (0, "OBS-018")


def test_ex01_cited_by_sibling_project(project: Path) -> None:
    peer = project.parent / "peer"
    peer.mkdir()
    publish(peer, "OBS-005")
    code = explicit(project, "OBS-005")
    assert code == 2
    assert allocate(project) == (0, "OBS-006_night")
    (peer / "publications.yaml").unlink()
    assert explicit(project, "OBS-005") == 2


def test_ex01_interruption_after_reservation(project: Path) -> None:
    with patch.object(producer, "_publish", side_effect=OSError("interrupted")):
        assert allocate(project)[0] == 2
    assert not list((project / "experiments").iterdir())
    retry = allocate(project, "retry")
    print("EX-01 interrupted", retry)
    assert retry == (0, "OBS-002_retry")


def test_ex01_keep_legacy_reference_and_folder(project: Path) -> None:
    exp = write(project, "parent_experiments: [OBS-010]")
    legacy = project / "experiments/OBS-009_record"
    legacy.mkdir()
    assert allocate(project) == (0, "OBS-011_night")
    shutil.rmtree(exp)
    legacy.rmdir()
    for i in ("OBS-010", "OBS-009", "OBS-001"):
        assert explicit(project, i) == 2


class SyntheticLegacy:
    """Mimic adapter-only records without reading a profile or importing code."""

    @staticmethod
    def collect(root, projects, issues):
        row = dict(
            project_id="field",
            key="field/SIM-001",
            experiment_id="SIM-001",
            series_id="SIM",
            title="Old dry run",
            path="old/SIM-001_a",
            status="planned",
            configuration={},
            parameters={},
            metrics={},
            datasets=[],
            parent_experiments=[],
            runs=[],
            artifacts=[],
        )
        assert (root / row["path"]).exists()
        return projects, [row], {}

    @staticmethod
    def storage(root, projects, storage):
        return storage


def test_ac01_adapter_history_and_disjoint_series(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    project = root / "projects/field"
    (root / "old/SIM-001_a").mkdir(parents=True)
    project.mkdir(parents=True)
    adapter = SyntheticLegacy()
    assert not index._collect(root, adapter, None)["issues"]
    no_history = allocate(project, "unknown", "SIM")[0]
    manual = explicit(project, "SIM-001", "SIM")
    print("AC-01 unreviewed", no_history, manual)
    assert (no_history, manual) == (2, 2)
    history = {
        "schema_version": 1,
        "project_id": "field",
        "series": ["LAB"],
        "owners": {"SIM-001": ""},
    }
    ledger = project / LEDGER
    ledger.write_text(json.dumps(history))
    assert allocate(project, "new", "LAB") == (0, "LAB-001_new")
    assert allocate(project, "unknown", "SIM")[0] == 2
    assert explicit(project, "sim-001", "LAB") == 2
    restored = json.loads(ledger.read_bytes())
    restored["series"].append("SIM")
    ledger.write_text(json.dumps(restored))
    assert allocate(project, "new", "SIM") == (0, "SIM-002_new")
    assert explicit(project, "SIM-001", "SIM") == 2
    data = index._collect(root, adapter, None)
    assert not data["issues"]
    assert sorted(e["key"] for e in data["experiments"]) == [
        "field/LAB-001",
        "field/SIM-001",
        "field/SIM-002",
    ]


def test_ex01_ledger_is_authoritative(project: Path) -> None:
    assert allocate(project)[0] == 0
    file = project / LEDGER
    file.write_text("{")
    assert allocate(project)[0] == 2
    assert explicit(project, "OBS-003") == 2
    file.unlink()
    assert allocate(project)[0] == 2
    assert explicit(project, "OBS-004") == 2


def test_ac01_explicit_unreviewed_namespace_writes_nothing(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    project = root / "projects/field"
    project.mkdir(parents=True)
    (root / "old/SIM-001_a").mkdir(parents=True)
    assert explicit(project, "SIM-001", "SIM") == 2
    assert not list(project.iterdir())
    assert allocate(project, "unknown", "SIM")[0] == 2
    assert not list(project.iterdir())
    (project / LEDGER).write_text(
        json.dumps({"schema_version": 1, "project_id": "field", "series": ["LAB"], "owners": {}})
    )
    assert explicit(project, "SIM-001", "LAB") == 2


def test_ex01_filename_is_also_reserved(project: Path) -> None:
    write(project, "").rename(project / "experiments/OBS-008_old")
    assert allocate(project) == (0, "OBS-009_night")


def test_ex01_reject_identity_substitution(project: Path) -> None:
    exp = project / "experiments/OBS-001_night"
    assert allocate(project)[0] == 0
    record = contract.read_record(exp, "experiment.yaml")
    record.pop("experiment_uid", None)
    manifest = exp / "experiment.yaml"
    manifest.write_text(yaml.safe_dump(record))
    before = manifest.read_bytes()
    assert cli("validate", exp)[0] == 2
    assert cli("set-status", exp, "running")[0] == 2
    assert cli("init-run", exp / "runs/r01")[0] == 2
    assert before == manifest.read_bytes()


def test_ex03_preserve_run_parameters_on_every_edit(project: Path) -> None:
    exp = project / "experiments/OBS-001_night"
    run = exp / "runs/r01"
    assert allocate(project)[0] == 0
    assert cli("init-run", run)[0] == 0
    with (run / "run.yaml").open("a") as out:
        out.write(r'extra: {label: "a\x85b", ratio: 1.0e-06}' + "\n")
    (run / "metrics.json").write_text('{"n":{"value":1}}')
    (run / "result.txt").write_text("done")
    for operation, args in (
        ("set-status", ["running"]),
        ("add-dataset", ["synthetic"]),
        ("attach-files", ["--metrics"]),
        ("add-artifact", ["result.txt", "--artifact-id", "output"]),
        ("set-status", ["completed"]),
        ("set-status", ["archived"]),
    ):
        assert cli(operation, run, *args)[0] == 0
        assert contract.read_record(run, "run.yaml")["extra"] == {"label": "a\x85b", "ratio": 1e-6}


def test_ex01_concurrent_manual_change_preserved(project: Path) -> None:
    path = project / LEDGER
    peer = b'{"schema_version":1,"project_id":"lab","series":["OBS"],"owners":{"obs-007":""}}'
    sync = os.fsync

    def concurrent_edit(fd):
        sync(fd)
        path.write_bytes(peer)

    with patch.object(os, "fsync", side_effect=concurrent_edit):
        code = allocate(project)[0]
    assert code == 2 and path.read_bytes() == peer
    assert not list(project.glob(".portal-*"))
    assert allocate(project) == (0, "OBS-008_night")


@pytest.mark.parametrize(
    ("owner", "scope", "relation"),
    [
        ("lab", "run", "parent_experiments: [OBS-005]"),
        ("lab", "run", "relations: [{type: extends, target_kind: experiment, target_id: OBS-005}]"),
        (
            "peer",
            "experiment",
            "relations: [{type: uses, target_kind: run, target_id: lab/OBS-005/r01}]",
        ),
        (
            "peer",
            "run",
            "relations: [{type: extends, target_kind: experiment, target_id: lab/OBS-005}]",
        ),
    ],
)
def test_ex01_reserve_graph_references(
    project: Path, owner: str, scope: str, relation: str
) -> None:
    """A missing graph target cannot silently resolve to an unrelated new result."""
    study = project.parent / owner
    if owner != project.name:
        assert cli("init-project", study, "--title", "Peer")[0] == 0
    assert allocate(study, series="LAB") == (0, "LAB-001_night")
    exp = study / "experiments/LAB-001_night"
    run = exp / "runs/r01"
    assert cli("init-run", run)[0] == 0
    declaration = run / "run.yaml" if scope == "run" else exp / "experiment.yaml"
    with declaration.open("a") as stream:
        stream.write(relation + "\n")
        if owner != project.name:
            stream.write("parent_experiments: [OBS-099]\n")
    before = declaration.read_bytes()
    assert cli("validate", exp)[0] == 0
    candidate = cli("next-id", project, "--series-id", "OBS")
    print("EX-01", owner, scope, candidate)
    assert candidate == (0, "OBS-006")
    assert explicit(project, "OBS-005") == 2
    assert allocate(project) == (0, "OBS-006_night")
    assert declaration.read_bytes() == before
    shutil.rmtree(exp)
    assert explicit(project, "OBS-005") == 2


def test_ex01_scan_declarations_only(project: Path) -> None:
    """Never search caches, payload trees or sibling runtime folders for IDs."""
    for name in ("venv", "node_modules", ".git", "cache", "volumes", "cloudstorage"):
        ignored = project.parent / name / "experiments/legacy"
        ignored.mkdir(parents=True)
        (ignored / "experiment.yaml").write_text("{")
    exp = write(project, "artifacts: [{path: sample.csv}]")
    for name in ("outputs", "runs/venv", "runs/.git", "runs/node_modules"):
        ignored = exp / name
        ignored.mkdir(parents=True)
        (ignored / "run.yaml").write_text("{")
    (exp / "sample.csv").write_text("test")
    with patch("app.safe.file_info", side_effect=AssertionError("artifact inspected")):
        assert allocate(project) == (0, "OBS-002_night")


def test_ac01_partial_history_excludes_nested_prefix(project: Path) -> None:
    """LAB does not grant access to a separate, unreviewed LAB-OLD series."""
    ledger = project / LEDGER
    ledger.write_text(
        json.dumps(
            {"schema_version": 1, "project_id": project.name, "series": ["LAB"], "owners": {}}
        )
    )
    original = ledger.read_bytes()
    assert explicit(project, "LAB-OLD-003", "LAB") == 2
    assert ledger.read_bytes() == original
    assert explicit(project, "LAB-003", "LAB") == 0
