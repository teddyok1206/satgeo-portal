"""Exercise explicit trust, version replacement and renderer isolation."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from app import artifacts, extensions, settings, views


@pytest.fixture()
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path.resolve()
    monkeypatch.setattr(settings, "CONFIG", root / "install/.local/config")
    (root / "install").mkdir()
    return shutil.copytree(settings.PORTAL / "templates/module", root / "metric-count")


def test_pin_disable_and_version(source: Path) -> None:
    """Module changes need a new digest and review before affecting a build."""
    key = source.name
    pin = extensions.inspect(source)[0]["sha256"]
    with pytest.raises(ValueError):
        extensions.change("module-register", str(source), "0" * 64)
    record = extensions.change("module-register", str(source), pin)
    assert views.registry()[key]["digest"] == pin
    extensions.change("module-disable", key)
    assert key not in views.registry()
    with pytest.raises(ValueError):
        extensions.change("module-enable", key)
    extensions.change("module-enable", key, pin)
    assert key in views.registry()
    previous = extensions.installed(record)
    (source / "index.tsx").write_text("export default () => null;")
    assert views.registry()[key]["digest"] == pin
    with pytest.raises(ValueError):
        extensions.change("module-register", str(source), extensions.inspect(source)[0]["sha256"])
    manifest = source / "module.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "version": "1.1.0"}))
    current = extensions.inspect(source)[0]["sha256"]
    updated = extensions.change("module-register", str(source), current)
    assert previous.is_dir() and views.registry()[key]["version"] == "1.1.0"
    (extensions.installed(updated) / "index.tsx").write_text("/* Unreviewed change */")
    assert key not in views.registry() and "metrics-table" in views.registry()
    extensions.change("module-disable", key)
    with pytest.raises(ValueError):
        extensions.change("module-enable", key, current)


def test_source_links_and_invalid_defaults(source: Path) -> None:
    old = source / "module.json"
    actual = json.loads(old.read_text())
    old.write_text(json.dumps({**actual, "defaults": {"unknown-key": True}}))
    with pytest.raises(ValueError):
        extensions.inspect(source)
    old.rename(source / "real.json")
    old.symlink_to("real.json")
    with pytest.raises((OSError, ValueError)):
        extensions.inspect(source)


def test_coordinates_use_source_dimensions(tmp_path: Path) -> None:
    """Downsampled PNG previews retain a source-grid coordinate reference."""
    root = tmp_path.resolve()
    image = root / "scene.png"
    Image.new("L", (3800, 140)).save(image)
    entry = artifacts.describe(root, image.name)
    assert artifacts.dimensions(root, entry) == {"width": 3800, "height": 140}
    image.write_bytes(b"changed")
    with pytest.raises(ValueError):
        artifacts.dimensions(root, entry)
