"""Local, synthetic regressions for declaration conflicts and missing ledgers."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from app import contract, discovery, reservations


def cli(*args: str | Path) -> int:
    """Use the official offline producer, without any research or server access."""
    parser = argparse.ArgumentParser()
    contract.add_commands(parser.add_subparsers(required=True))
    opts = parser.parse_args(list(map(str, args)))
    return opts.func(opts)


def create(project: Path) -> int:
    return cli(
        "init-experiment",
        project / "experiments/SYN-041",
        "--project-id",
        project.name,
        "--series-id",
        "SYN",
        "--experiment-id",
        "SYN-041",
        "--title",
        "Synthetic",
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "projects/field"
    assert cli("init-project", root, "--title", "Synthetic") == 0
    assert create(root) == 0
    return root


@pytest.mark.parametrize("run", [False, True])
@pytest.mark.parametrize("extension", ["{prior: [4, 5, 6]}", "null", "'planned'"])
def test_archive_does_not_clobber_extension(project: Path, run: bool, extension: str) -> None:
    folder = project / "experiments/SYN-041"
    if run:
        folder = folder / "runs/r01"
        assert cli("init-run", folder) == 0
    manifest = folder / ("run.yaml" if run else "experiment.yaml")
    with manifest.open("a") as stream:
        stream.write(f"archived_status: {extension}\n")
    before = manifest.read_bytes()
    assert cli("validate", folder) == 0
    assert cli("set-status", folder, "archived", "--expected", "planned") == 2
    assert manifest.read_bytes() == before


@pytest.mark.parametrize("atomic", [True, False])
@pytest.mark.parametrize("ledger", [True, False])
def test_preserve_uncooperative_final_gap(project: Path, ledger: bool, atomic: bool) -> None:
    """A separate process saves *after* the final stat and before the kernel swap."""
    folder = project / "experiments/SYN-041"
    declaration = folder / "experiment.yaml"
    file = project / reservations.NAME if ledger else declaration
    previous = file.read_bytes()
    if ledger:
        record = json.loads(previous)
        record["owners"]["syn-076"] = ""
        peer = json.dumps(record).encode()
    else:
        peer = previous.replace(b"Synthetic", b"New Value")
        assert peer != previous and len(peer) == len(previous)
    stamp = file.stat().st_mtime_ns
    swap = reservations._exchange
    events = []

    def gap(stage, name, *, fd):
        if not events:
            script = """
from pathlib import Path
import os, sys
file = Path(sys.argv[1])
tmp = file.with_name('peer') if sys.argv[2]=='True' else file
tmp.write_bytes(sys.stdin.buffer.read())
stamp = int(sys.argv[3])
os.utime(tmp, ns=(stamp, stamp))
if tmp != file:
    os.replace(tmp, file)
"""
            subprocess.run(
                [sys.executable, "-IB", "-c", script, file, str(atomic), str(stamp)],
                input=peer,
                check=True,
                timeout=10,
            )
            assert file.read_bytes() == peer
        events.append(name)
        swap(stage, name, fd=fd)

    with patch.object(reservations, "_exchange", gap):
        if ledger:
            code = cli(
                "allocate-experiment",
                project,
                "--series-id",
                "SYN",
                "--slug",
                "test",
                "--title",
                "Synthetic",
            )
        else:
            code = cli("set-status", folder, "running")
    assert code == 2 and events == [file.name, file.name]
    assert file.read_bytes() == peer
    assert not list(file.parent.glob(".portal-*"))
    assert not (project / "experiments/SYN-042_test").exists()


def test_two_external_edits_preserve_both_versions(project: Path) -> None:
    """Never erase a second writer's work during conflict recovery."""
    exp = project / "experiments/SYN-041"
    file = exp / "experiment.yaml"
    swap = reservations._exchange
    first, second = file.read_bytes() + b"# first\n", file.read_bytes() + b"# second\n"

    def gap(stage, name, *, fd):
        file.write_bytes(first)
        swap(stage, name, fd=fd)
        file.write_bytes(second)

    with patch.object(reservations, "_exchange", gap):
        assert cli("set-status", exp, "running") == 2
    assert file.read_bytes() == second
    (retained,) = exp.glob(".portal-*")
    assert retained.read_bytes() == first


def test_blank_path_is_not_proof_of_first_use(project: Path) -> None:
    ledger = project / reservations.NAME
    shutil.rmtree(project / "experiments")
    ledger.unlink()
    (project / "project.yaml").unlink()
    # The producer now publishes the guides and an empty draft with each new project.
    assert (project / "frame.md").read_bytes() == b""
    for name in ("README.md", "AGENTS.md", "frame.md"):
        (project / name).unlink()
    assert not list(project.iterdir())
    assert create(project) == 2
    assert cli("init-project", project, "--title", "Previously used") == 2
    assert not list(project.iterdir())
    (project / "experiments").mkdir()
    assert create(project) == 2
    assert not ledger.exists() and not list((project / "experiments").iterdir())


@pytest.mark.parametrize("damage", ["lost", "corrupt", "missing-claim"])
def test_orphaned_results_are_readable_but_not_citable(project: Path, damage: str) -> None:
    root = project.parent.parent
    folder = project / "experiments/SYN-041"
    result = folder / "data.csv"
    result.write_text("value\n1\n")
    assert cli("add-artifact", folder, "data.csv", "--kind", "table", "--artifact-id", "data") == 0
    declaration = folder / "experiment.yaml"
    before = declaration.read_bytes()
    uid = contract.read_record(folder, declaration.name)["experiment_uid"]
    source = dict(
        experiment_id="SYN-041",
        experiment_uid=uid,
        source_id="proof",
        table="Table 1",
        artifact_id="data",
        sha256=hashlib.sha256(result.read_bytes()).hexdigest(),
    )
    paper = dict(id="paper", kind="manuscript", title="Paper", sources=[source])
    (project / "publications.yaml").write_text(
        yaml.safe_dump(dict(schema_version=1, publications=[paper]))
    )
    engine = discovery.Incremental(root, root / "catalog.json")
    pinned = engine.refresh()["publications"][0]["sources"][0]
    assert pinned["verification"] == "verified"
    ledger = project / reservations.NAME
    saved = ledger.read_bytes()
    if damage == "lost":
        ledger.unlink()
    elif damage == "corrupt":
        ledger.write_bytes(b"{")
    else:
        ledger.write_text(json.dumps(dict(json.loads(saved), owners={})))
    assert cli("next-id", project, "--series-id", "SYN") == 2
    assert cli("set-status", folder, "running") == 2
    assert cli("init-run", folder / "runs/r01") == 2
    orphaned = engine.refresh()
    (exp,) = orphaned["experiments"]
    assert exp["reservation_status"] == "unverified"
    assert exp["artifacts"][0]["artifact_id"] == "data"
    assert orphaned["publications"][0]["sources"][0]["missing"]
    assert not any(n.get("experiment_key") == exp["key"] for n in orphaned["graph"]["nodes"])
    assert declaration.read_bytes() == before
    assert (not ledger.exists()) == (damage == "lost")
    ledger.write_bytes(saved)
    restored = engine.refresh()
    assert not restored["issues"]
    assert restored["experiments"][0].get("reservation_status") != "unverified"
    assert restored["publications"][0]["sources"][0] == pinned
