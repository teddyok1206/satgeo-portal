"""Ensure synthetic and local workspaces remain isolated from publication."""

from pathlib import Path

import pytest

from app import index, settings
from scripts import audit


def test_repository_boundary() -> None:
    for name in (
        "app/safe.py",
        "web/src/app.tsx",
        "demo/projects/demo/experiments/DEMO-002_curve/runs/r02/curve.svg",
    ):
        assert audit.allowed(name)
    assert audit.allowed("LICENSE")
    assert not audit.allowed("docs/LICENSE")
    for name in (
        "../README.md",
        "web/src/registry.generated.ts",
        "web/dist/app.js",
        ".local/config/portal.yaml",
        "views/projects/demo/view.yaml",
        "tests/figure.png",
        "web/src/.registered/custom/index.tsx",
        "docs/notes.db",
        "templates/full/secret.pem",
        "demo/private/curve.svg",
    ):
        assert not audit.allowed(name)
    for data in (
        b"\0binary",
        b"ghp_" + b"a" * 32,
        b"api_key=" + b"x" * 30,
        b"/Users/" + b"sample" + b"/private",
    ):
        assert not audit.inspect(data)
    assert audit.inspect(b"synthetic example")


def test_demo_empty_and_private_paths(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    base = {"schema_version": 1}
    assert settings.select({**base, "mode": "demo"}) == ("demo", settings.DEMO, None, False)
    assert settings.select({**base, "mode": "empty"}) == ("empty", settings.EMPTY, None, False)
    private = {**base, "mode": "research", "root": str(root), "local_adapter": True}
    assert settings.select(private)[2] == settings.LOCAL / "adapter.py"
    assert settings.select(private, str(root))[2:] == (None, False)
    assert index.cache_path(root, "demo") != index.cache_path(root, "research")
    assert index.cache_path(root, "research") != index.cache_path(root / "b", "research")
    for config in (
        {"mode": "invalid"},
        {"mode": "demo", "root": str(root)},
        {"mode": "research", "root": "/"},
        {"mode": "research", "root": "~/Library/CloudStorage/blocked"},
        {"mode": "empty", "local_adapter": True},
    ):
        with pytest.raises(ValueError):
            settings.select({**base, **config})


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_output_link_cannot_overwrite_a_file(tmp_path: Path, link: str) -> None:
    from app import safe

    folder = tmp_path.resolve()
    source = folder / "other"
    source.write_text("preserve")
    output = folder / "state"
    if link == "symlink":
        output.symlink_to(source)
    else:
        output.hardlink_to(source)
        (folder / "other-extra").hardlink_to(source)
    with pytest.raises((OSError, ValueError)), safe.private_output(output, replace=True) as stream:
        stream.write("bad")
    assert source.read_text() == "preserve"


def test_lifecycle_requires_same_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from app import service

    state = tmp_path.resolve() / "state"
    monkeypatch.setattr(service, "STATE", state)
    monkeypatch.setattr(service, "process", lambda: object())
    for profile in ("unrelated", index.CACHE.name):
        state.write_text(json.dumps({"profile": profile}))
        assert service.matches_profile() == (profile == index.CACHE.name)
