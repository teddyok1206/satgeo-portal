"""Reproduce cross-version ZIP acceptance and inherited-panel validation with inert data."""

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest

from app import extensions, personal, settings, views

BASE = "config/views/projects/demo"
RUN = BASE + "/experiments/DEMO-002/runs/r02/view.yaml"


def _put(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _patch(**fields: Any) -> dict[str, Any]:
    return dict(
        schema_version=1, tabs=[dict(id="results-view", panels=[dict(id="audit", **fields)])]
    )


def _select(monkeypatch: pytest.MonkeyPatch, local: Path, study: Path) -> None:
    monkeypatch.setattr(settings, "LOCAL", local)
    monkeypatch.setattr(settings, "CONFIG", local / "config")
    monkeypatch.setattr(settings, "ROOT", study)
    monkeypatch.setattr(settings, "PRIVATE", True)
    monkeypatch.setattr(settings, "OVERLAYS", local / "config/views")


@pytest.fixture
def profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path.resolve()
    study = shutil.copytree(settings.DEMO, base / "study")
    local = base / "original"
    _select(monkeypatch, local, study)
    _put(
        local / personal.PROFILE,
        dict(schema_version=1, mode="research", root=str(study), local_adapter=True),
    )
    module = shutil.copytree(settings.PORTAL / "templates/module", base / "metric-count")
    spec = module / "module.json"
    meta = json.loads(spec.read_bytes())
    schema = meta["config_schema"]
    schema["properties"].update(factor={"type": "number"}, epsilon={"type": "number"})
    schema["dependentRequired"] = {"epsilon": ["factor"]}
    _put(spec, meta)
    extensions.change("module-register", str(module), extensions.inspect(module)[0]["sha256"])
    _put(
        local / BASE / "view.yaml",
        _patch(module="metric-count", inputs={"metrics": "metrics"}, config={"factor": 5}),
    )
    return base


def _zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "x") as stream:
        stream.writestr("manifest.json", json.dumps(personal._manifest(files)))
        for key, value in files.items():
            stream.writestr(key, value)


@pytest.mark.parametrize("repeat", [False, True])
def test_numeric_patch_repeats_or_inherits_module(
    profile: Path, monkeypatch: pytest.MonkeyPatch, repeat: bool
) -> None:
    child = settings.LOCAL / RUN
    layer = _patch(config={"epsilon": 0.125}, **({"module": "metric-count"} if repeat else {}))
    _put(child, layer)
    views.validate_view(child)
    archive = profile / "validated.zip"
    personal.export(archive)
    files = personal.read(archive)
    assert files[RUN] == child.read_bytes()
    _select(monkeypatch, profile / "restored", settings.ROOT)
    personal.restore(archive, str(settings.ROOT), apply=True)
    assert not extensions.active()
    assert not settings.read_settings()[2]
    module = extensions.entries()["modules"][0]
    inert = views._manifest(extensions.installed(module))
    resolved = views.resolve(
        settings.ROOT,
        dict(id="demo", path="projects/demo"),
        dict(
            path="projects/demo/experiments/DEMO-002_curve",
            experiment_id="DEMO-002",
            series_id="DEMO",
        ),
        dict(run_id="r02"),
        modules={**views.builtins(), inert["id"]: inert},
    )
    panel = next(p for t in resolved["tabs"] for p in t["panels"] if p["id"] == "audit")
    assert panel["config"]["factor"] == 5 and panel["config"]["epsilon"] == 0.125
    assert not extensions.active()


def test_corrupted_legacy_scalar_never_published(
    profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = personal.inventory()
    files[RUN] = json.dumps(_patch(config={"epsilon": "1e-06"})).encode()
    archive = profile / "legacy.zip"
    _zip(archive, files)
    before = archive.read_bytes()
    _select(monkeypatch, profile / "restored", settings.ROOT)
    with pytest.raises(ValueError, match="results-view/audit"):
        personal.read(archive)
    for apply in (False, True):
        with pytest.raises(ValueError, match="results-view/audit"):
            personal.restore(archive, str(settings.ROOT), apply=apply)
        assert not settings.LOCAL.exists()
    assert archive.read_bytes() == before


def test_only_declared_series_can_supply_a_parent(
    profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Folder name and experiment ID say DEMO, explicit metadata says SENSOR.
    experiment = settings.ROOT / "projects/demo/experiments/DEMO-002_curve"
    _put(
        experiment / "experiment.yaml",
        dict(project_id="demo", experiment_id="DEMO-002", series_id="SENSOR"),
    )
    project_view = settings.LOCAL / BASE / "view.yaml"
    sensor = settings.LOCAL / BASE / "series/SENSOR/view.yaml"
    sensor.parent.mkdir(parents=True)
    project_view.rename(sensor)
    _put(settings.LOCAL / RUN, _patch(config={"epsilon": 0.125}))
    archive = profile / "series.zip"
    personal.export(archive)
    _select(monkeypatch, profile / "restored", settings.ROOT)
    with pytest.raises(ValueError, match="results-view/audit"):
        personal.read(archive)
    assert personal.read(archive, study=settings.ROOT)[RUN]
    with pytest.raises(ValueError, match="적용 보류"):
        personal.restore(archive, str(profile), apply=True)
    assert not settings.LOCAL.exists()
    personal.restore(archive, str(settings.ROOT), apply=True)
    assert not extensions.active()


def test_run_cannot_inherit_across_a_reset_or_replacement(profile: Path) -> None:
    layer = _patch(config={"epsilon": 0.125})
    _put(settings.LOCAL / RUN, dict(layer, reset=True))
    with pytest.raises(ValueError, match="results-view/audit"):
        personal.inventory()
    _put(
        settings.LOCAL / RUN,
        _patch(
            module="metric-count",
            replace=True,
            inputs={"metrics": "metrics"},
            config={"epsilon": 0.125},
        ),
    )
    with pytest.raises(ValueError, match="results-view/audit"):
        personal.inventory()
