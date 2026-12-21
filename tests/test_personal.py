"""Synthetic backup, path relocation and disabled trust after recovery."""

import json
import shutil
import stat
import zipfile
from pathlib import Path

import pytest

from app import extensions, personal, registry, settings, views


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve()
    local = root / "old/.local"
    cfg = local / "config"
    monkeypatch.setattr(settings, "CONFIG", cfg)
    monkeypatch.setattr(settings, "LOCAL", local)
    (cfg / "management").mkdir(parents=True)
    (cfg / "services").mkdir()
    view = cfg / "views/projects/example/experiments/EX-001/runs/r01"
    view.mkdir(parents=True)
    (view / "view.yaml").write_text("schema_version: 1\ntabs: []\n")
    (root / "old-data").mkdir()
    (cfg / "portal.yaml").write_text(
        json.dumps(
            dict(schema_version=1, mode="research", root=str(root / "old-data"), local_adapter=True)
        )
    )
    (local / "adapter.py").write_text("raise RuntimeError('Must remain inactive')")
    (local / "catalog-demo.json").write_text("research")
    (local / "supervision").mkdir()
    (local / "supervision/session.json").write_text("hidden")
    (cfg / ".env").write_text("hidden")
    (cfg / "private.key").write_text("hidden")
    (cfg / "discovery.yaml").write_text("schema_version: 1\nenabled: true\n")
    (cfg / "storage.yaml").write_text("schema_version: 1\ndevices: []\n")
    template = settings.PORTAL / "templates/registry"
    policy = json.loads((template / "management.example.json").read_text())
    policy["management_enabled"] = True
    policy["environment_variable_references"] = ["EXAMPLE_SERVICE_KEY"]
    (cfg / "management/example-simulation-web.json").write_text(json.dumps(policy))
    for item in template.glob("*.yaml"):
        shutil.copy(item, cfg / "services")
    module = shutil.copytree(settings.PORTAL / "templates/module", root / "metric-count")
    extensions.change("module-register", str(module), extensions.inspect(module)[0]["sha256"])
    return root


def test_recovery(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = workspace / "backup.zip"
    personal.export(archive)
    assert archive.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        personal.export(archive)
    files = personal.read(archive)
    assert not any(
        "hidden" in item.decode() or "catalog-demo" in name for name, item in files.items()
    )
    assert len([name for name in files if name.endswith("view.yaml")]) == 1
    with zipfile.ZipFile(archive) as zipped:
        assert (
            json.loads(zipped.read("manifest.json"))["files"] == personal._manifest(files)["files"]
        )
    install = workspace / "new"
    install.mkdir()
    local = install / ".local"
    cfg = local / "config"
    data = workspace / "relocated"
    data.mkdir()
    monkeypatch.setattr(settings, "CONFIG", cfg)
    monkeypatch.setattr(settings, "LOCAL", local)
    assert personal.restore(archive, str(data)) == sorted(files)
    assert not local.exists()
    local.mkdir(mode=0o700)  # environment verification may leave an empty work directory.
    personal.restore(archive, str(data), apply=True)
    with pytest.raises(FileExistsError):
        personal.restore(archive, str(data), apply=True)
    assert settings.read_settings() == ("research", data, None, True)
    assert (local / "adapter.py").is_file()
    assert registry.load(cfg / "services")["services"]
    policy = json.loads((cfg / "management/example-simulation-web.json").read_text())
    assert policy["management_enabled"] is False
    assert extensions.active() == {}
    pin = extensions.entries()["modules"][0]
    extensions.change("module-enable", "metric-count", pin["sha256"])
    assert views.registry()["metric-count"]["digest"] == pin["sha256"]


@pytest.mark.parametrize(
    "path,value",
    [
        ("adapter.py", 'api_key="unsafe-value"'),
        ("config/storage.yaml", "client_secret: sample"),
        ("config/discovery.yaml", "options: {secret: test}"),
        ("config/storage.yaml", 'url: "https://' + "example:placeholder" + '@example.invalid"'),
        ("config/storage.yaml", 'note: "ghp_' + "a" * 32 + '"'),
    ],
)
def test_reject_sensitive_settings(workspace: Path, path: str, value: str) -> None:
    (settings.LOCAL / path).write_text(value)
    target = workspace / "blocked.zip"
    with pytest.raises(ValueError):
        personal.export(target)
    assert not target.exists()


@pytest.mark.parametrize(
    "path",
    [
        "../outside",
        "config/../adapter.py",
        "config/modules.yaml",
        "config/portal.yaml",
        "adapter.py",
        "catalog.json",
    ],
)
def test_import_rejects_tampering(workspace: Path, path: str) -> None:
    source = workspace / "archive.zip"
    files = personal.inventory()
    with zipfile.ZipFile(source, "x") as archive:
        archive.writestr("manifest.json", json.dumps(personal._manifest(files)))
        for name, data in (files | {path: b"altered"}).items():
            archive.writestr(name, data)
    with pytest.raises(ValueError):
        personal.read(source)


def test_import_rejects_link_and_existing_target(workspace: Path) -> None:
    archive = workspace / "bad.zip"
    info = zipfile.ZipInfo("adapter.py")
    info.external_attr = (stat.S_IFLNK | 0o600) << 16
    with zipfile.ZipFile(archive, "x") as out:
        out.writestr(info, "outside")
    with pytest.raises(ValueError):
        personal.read(archive)
    linked = workspace / "target.zip"
    linked.symlink_to(archive)
    with pytest.raises((ValueError, OSError)):
        personal.read(linked)
    with pytest.raises((ValueError, OSError)):
        personal.export(linked)
    assert linked.is_symlink()


def test_preserve_unicode_service_and_long_view_id(workspace: Path) -> None:
    """A valid registration must not be silently omitted on export."""
    (settings.CONFIG / "services/simulation.yaml").rename(settings.CONFIG / "services/관측.yaml")
    view = settings.CONFIG / "views/projects" / ("a" * 128)
    view.mkdir()
    (view / "view.yaml").write_text("schema_version: 1\ntabs: []\n")
    files = personal.inventory()
    assert "config/services/관측.yaml" in files
    assert "config/views/projects/" + ("a" * 128) + "/view.yaml" in files
