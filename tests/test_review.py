"""Regression cases from the independent review and modular view integration."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from app import contract, index, producer, relations, safe, service, settings


def fixture(root: Path, project: str = "demo", name: str = "DEMO-002_config-sweep") -> Path:
    path = root / "projects" / project / "experiments" / name
    shutil.copytree(index.PORTAL / "templates/full", path)
    manifest = path / "experiment.yaml"
    manifest.write_text(manifest.read_text().replace("project_id: demo", "project_id: " + project))
    return path


def test_public_artifact_and_invalid_sibling(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    path = fixture(root, "aws-study")
    (path / "runs/README.md").write_text("run notes")
    bad = path.parent / "bad"
    bad.mkdir()
    (bad / "experiment.yaml").write_text("bad: [")
    producer._validate(path)
    record = index.build(root)
    assert record["experiments"][0]["artifacts"][0]["preview"] == "text"
    assert len(record["issues"]) == 1


def test_declared_result_disappears(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    path = fixture(root)
    (path / "runs/r01/errors.csv").unlink()
    with pytest.raises(ValueError):
        contract.load_experiment(path)
    catalog = index.build(root)
    exp = catalog["experiments"][0]
    assert exp["status"] == exp["runs"][0]["status"] == "partial"
    assert exp["artifacts"] and exp["runs"][0]["metrics"] and catalog["issues"]


def test_duplicate_artifact_id(tmp_path: Path) -> None:
    path = fixture(tmp_path.resolve())
    (path / "other.md").write_text("new")
    f = path / "experiment.yaml"
    data = yaml.safe_load(f.read_text())
    data["artifacts"][0]["artifact_id"] = "frame"
    data["artifacts"].append(dict(path="other.md", artifact_id="Frame"))
    f.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        contract.load_experiment(path)


def test_timestamps_respect_offsets() -> None:
    def stamp(date):
        return index._latest(dict(runs=[], artifacts=[], updated_at=date))

    assert stamp("2026-12-01T01:00:00+09:00") < stamp("2026-11-30T20:00:00Z")


def test_shared_relationships(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    fixture(root)
    fixture(root, "sample-project")
    catalog = index.build(root)
    assert {item["key"] for item in catalog["experiments"]} == {
        "sample-project/DEMO-002",
        "demo/DEMO-002",
    }
    shared = next(n for n in catalog["graph"]["nodes"] if n["kind"] == "funded_project")
    assert "project_id" not in shared
    assert len([a for a in catalog["graph"]["edges"] if a["target"] == shared["id"]]) == 2
    assert not relations.graph([], [], {})["nodes"]


def test_sensitive_key_normalization() -> None:
    private = [
        "accessKey",
        "auth_header",
        "PASSCODE",
        "sessionid",
        "client-id",
        "x-api-key",
        "bearer",
        "pin",
        "privateKey",
        "clientSecret",
    ]
    assert safe.clean({"section": {k: "hide" for k in private}}) == {"section": {}}


def test_lifecycle_does_not_signal_unrelated_pid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    import psutil

    state = tmp_path / "state.json"
    monkeypatch.setattr(service, "STATE", state)
    state.write_text(
        json.dumps(
            dict(
                pid=os.getpid(),
                started=psutil.Process().create_time(),
                token="fixture",
            )
        )
    )
    assert service.process() is None
    assert service.control("stop") == 0
    assert state.is_file()


def test_portal_stop_retires_only_confirmed_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import Mock

    import psutil

    state = tmp_path / "service.json"
    proc = Mock(spec=psutil.Process)
    monkeypatch.setattr(service, "STATE", state)
    monkeypatch.setattr(service, "_identity", lambda: (proc, b"original"))
    state.write_bytes(b"original")
    proc.wait.side_effect = psutil.TimeoutExpired(10)
    assert service.control("stop") == 1
    assert state.read_bytes() == b"original"
    proc.wait.side_effect = lambda timeout: state.write_bytes(b"replacement")
    assert service.control("stop") == 0
    assert state.read_bytes() == b"replacement"
    proc.wait.side_effect = None
    state.write_bytes(b"original")
    assert service.control("stop") == 0
    assert not state.exists()


def test_service_receipt_replaces_stale_multi_linked_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import stat

    root = tmp_path.resolve()
    state = root / "service.json"
    state.write_text('{"pid": 1}', encoding="utf-8")
    link1 = root / "drivefs-snap-1.json"
    link2 = root / "drivefs-snap-2.json"
    os.link(state, link1)
    os.link(state, link2)
    assert state.stat().st_nlink == 3

    monkeypatch.setattr(service, "STATE", state)
    service._write_receipt(dict(pid=42, started=1.0, token="fresh", profile="cache.json"))

    info = state.lstat()
    assert stat.S_ISREG(info.st_mode)
    assert stat.S_IMODE(info.st_mode) == 0o600
    assert info.st_nlink == 1
    assert json.loads(state.read_text(encoding="utf-8"))["token"] == "fresh"
    assert json.loads(link1.read_text(encoding="utf-8"))["pid"] == 1


def test_private_project_does_not_corrupt_index(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    fixture(root, "token-lab")
    fixture(root)
    catalog = index.build(root)
    assert len(catalog["experiments"]) == 1
    assert "token-lab" not in json.dumps(catalog)


def test_image_ordinal_will_not_retarget_remaining_file() -> None:
    from app import views

    result = dict(
        missing_images=True, artifacts=[dict(artifact_id="other", id="other", preview="image")]
    )
    with pytest.raises(ValueError):
        views._input("image:0", ["image"], [result])
    assert views._input("artifact://other", ["image"], [result]) == "other"


def test_private_hooks_require_opt_in_and_matching_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    fixture(root)
    unregistered = root / "adapter.py"
    unregistered.write_text('raise AssertionError("never load a workspace file")')
    calls = []

    def load(path):
        calls.append(path)
        raise RuntimeError("private traceback")

    monkeypatch.setattr(index, "_load_adapter", load)
    monkeypatch.setattr(settings, "ROOT", root)
    monkeypatch.setattr(settings, "MODE", "research")
    monkeypatch.setattr(settings, "ADAPTER", None)
    assert len(index.build(root)["experiments"]) == 1
    adapter = index.PORTAL / ".local/adapter.py"
    monkeypatch.setattr(settings, "ADAPTER", adapter)
    assert not index.build(root / "unrelated")["experiments"]
    monkeypatch.setattr(settings, "MODE", "demo")
    assert len(index.build(root)["experiments"]) == 1
    monkeypatch.setattr(settings, "MODE", "empty")
    assert not index.build(root)["experiments"]
    assert not calls
    monkeypatch.setattr(settings, "MODE", "research")
    data = index.build(root)
    assert calls == [adapter] and len(data["experiments"]) == 1
    assert data["issues"] and "private traceback" not in str(data)


def test_adapter_never_uses_workspace_or_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    source = root / "adapter.py"
    source.write_text('raise AssertionError("link target should never run")')
    with pytest.raises(ValueError):
        index._load_adapter(source)
    monkeypatch.setattr(index, "PORTAL", root)
    (root / ".local").mkdir()
    link = root / ".local/adapter.py"
    link.symlink_to(source)
    with pytest.raises((OSError, ValueError)):
        index._load_adapter(link)


def test_caches_are_scoped_to_mode_root_and_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    monkeypatch.setattr(settings, "ADAPTER", None)
    names = {index.cache_path(root, mode) for mode in ("research", "demo", "empty")}
    names.add(index.cache_path(root / "second", "research"))
    monkeypatch.setattr(settings, "ADAPTER", index.PORTAL / ".local/adapter.py")
    names.add(index.cache_path(root, "research"))
    assert len(names) == 5 and all(root.name not in name.name for name in names)
