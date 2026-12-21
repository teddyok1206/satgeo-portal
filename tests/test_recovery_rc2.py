"""Recovery must preserve actual consumers, not just manifest hashes."""

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest

from app import adapters, contract, discovery, extensions, locations, personal, settings, views

OVERLAY = "config/views/projects/demo/experiments/DEMO-002/runs/r02/view.yaml"
WATCH = "config/discovery.yaml"
STORAGE = "config/storage.yaml"
SERVICE = "config/services/simulation.yaml"
POLICY = "config/management/example-simulation-web.json"
TEMPLATES = settings.PORTAL / "templates/registry"


def _select(patch: pytest.MonkeyPatch, local: Path, study: Path) -> None:
    """Bind the independent installation and synthetic fixtures."""
    patch.delenv("SATGEO_ROOT", raising=False)
    patch.setattr(settings, "LOCAL", local)
    patch.setattr(settings, "CONFIG", local / "config")
    patch.setattr(settings, "ROOT", study)
    patch.setattr(settings, "OVERLAYS", local / "config/views")
    patch.setattr(settings, "PRIVATE", True)
    patch.setattr(settings, "MODE", "research")


def _write(local: Path, files: dict[str, bytes]) -> None:
    for path, data in files.items():
        destination = local / path
        destination.parent.mkdir(exist_ok=True, parents=True)
        destination.write_bytes(data)


def _archive(path: Path, files: dict[str, bytes]) -> None:
    """Build an old-format ZIP with valid checksums, including for malformed settings."""
    with zipfile.ZipFile(path, "x") as stream:
        stream.writestr("manifest.json", json.dumps(personal._manifest(files)))
        for name, data in files.items():
            stream.writestr(name, data)


def _snapshot() -> dict[str, Any]:
    """Read the effective watcher, resolved tabs, bindings and input locations."""
    root = settings.ROOT
    issues: list[str] = []
    watcher = discovery.Watcher(root, settings.LOCAL / "unused.json")
    project = adapters.projects(root, issues)[0]
    experiments = adapters.common(root, project, issues)
    exp = next(e for e in experiments if e["experiment_id"] == "DEMO-002")
    run = next(r for r in exp["runs"] if r["run_id"] == "r02")
    result = views.resolve(root, project, exp, run)
    storage = [dict(id="local", entries=[], missing=[], status="connected")]
    locations.attach(root, storage, experiments, "sample", issues)
    assert not issues
    return dict(
        tabs=result["tabs"],
        issues=result["issues"],
        enabled=watcher.enabled,
        debounce=watcher.debounce,
        devices=storage,
    )


@pytest.mark.parametrize("notation", ["0.000001", "1.0e-06"])
def test_restore_consumer_types_and_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, notation: str
) -> None:
    base = tmp_path.resolve()
    study = shutil.copytree(settings.DEMO, base / "original")
    source = base / "one/.local"
    target = base / "two/.local"
    target.parent.mkdir()
    _select(monkeypatch, source, study)
    overlay = f"""schema_version: 1
tabs:
  - id: diag
    title: Calibration
    panels:
      - id: sensitivity
        module: metric-count
        inputs: {{metrics: metrics}}
        config: {{epsilon: {notation}}}
"""
    _write(
        source,
        {
            personal.PROFILE: json.dumps(
                dict(schema_version=1, mode="research", root=str(study))
            ).encode(),
            OVERLAY: overlay.encode(),
            WATCH: f"schema_version: 1\nenabled: true\ndebounce: {notation}\n".encode(),
            STORAGE: b"""schema_version: 1
devices:
  - id: offline
    title: Offline
    locations:
      - {project_id: demo, dataset_id: synthetic-curve-v1, path: lab/sample}
""",
        },
    )
    module = shutil.copytree(settings.PORTAL / "templates/module", base / "metric-count")
    info = module / "module.json"
    manifest = json.loads(info.read_text())
    manifest["config_schema"]["properties"]["epsilon"] = {"type": "number"}
    info.write_text(json.dumps(manifest))
    digest = extensions.inspect(module)[0]["sha256"]
    extensions.change("module-register", str(module), digest)
    before = _snapshot()
    assert before["enabled"] and before["debounce"] == 1e-6
    assert before["devices"][-1]["entries"][0]["path"] == "lab/sample"
    archive = base / "backup.zip"
    personal.export(archive)
    relocated = study.rename(base / "new-study")
    _select(monkeypatch, target, relocated)
    personal.read(archive)
    personal.restore(archive, str(relocated))
    assert not target.exists()
    personal.restore(archive, str(relocated), apply=True)
    assert not extensions.active()
    extensions.change("module-enable", "metric-count", digest)
    after = _snapshot()
    panel = next(t["panels"][0] for t in after["tabs"] if t["id"] == "diag")
    epsilon = panel["config"].get("epsilon")
    saved = contract.read_record(target, OVERLAY)["tabs"][0]["panels"][0]["config"]["epsilon"]
    print("stored", type(saved).__name__, repr(saved))
    print(
        "watcher", after["enabled"], after["debounce"], "epsilon", type(epsilon).__name__, epsilon
    )
    assert after["enabled"] and after["debounce"] == 1e-6
    assert type(epsilon) is type(saved) is float and epsilon == saved == 1e-6
    assert after == before
    for name in (WATCH, OVERLAY, STORAGE):
        assert (target / name).read_bytes() == (source / name).read_bytes()


def test_compact_view_keeps_all_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path.resolve()
    study = shutil.copytree(settings.DEMO, base / "study")
    source = base / "one/.local"
    target = base / "two/.local"
    target.parent.mkdir()
    _select(monkeypatch, source, study)
    keys = ["mae"] + [f"channel-{i:05d}" for i in range(4200)]
    panel = dict(
        id="selection", module="metrics-table", inputs={"metrics": "metrics"}, config={"keys": keys}
    )
    spec = dict(schema_version=1, tabs=[dict(id="bands", title="Band metrics", panels=[panel])])
    compact = json.dumps(spec, separators=(",", ":")).encode()
    assert len(compact) == 67379
    _write(source, {personal.PROFILE: b"schema_version: 1\nmode: demo\n", OVERLAY: compact})
    before = _snapshot()
    assert not before["issues"]
    archive = base / "compact.zip"
    personal.export(archive)
    _select(monkeypatch, target, study)
    personal.restore(archive, str(study))
    personal.restore(archive, str(study), apply=True)
    result = _snapshot()
    print("view bytes", len(compact), (target / OVERLAY).stat().st_size, "issues", result["issues"])
    assert not result["issues"]
    assert result == before
    assert (target / OVERLAY).read_bytes() == compact


def _broken(case: str) -> dict[str, bytes]:
    config = (TEMPLATES / "simulation.yaml").read_bytes()
    policy = (TEMPLATES / "management.example.json").read_bytes()
    view = b"schema_version: 1\ntabs: []\n"
    if case == "duplicate_id":
        return {SERVICE: config, "config/services/other.yaml": config}
    if case == "duplicate_port":
        return {
            SERVICE: config,
            "config/services/other.yaml": config.replace(
                b"example-simulation", b"second-simulation"
            ),
        }
    if case == "dependency":
        return {SERVICE: config.replace(b"dependencies: []", b"dependencies: [absent]")}
    if case == "orphan_policy":
        return {POLICY: policy}
    if case == "large_policy":
        return {SERVICE: config, POLICY: policy + b" " * 65536}
    if case == "large_view":
        return {OVERLAY: view.ljust(views.LIMIT + 1)}
    if case == "watcher":
        return {WATCH: b"schema_version: 1\ndebounce: '1e-06'\n"}
    if case == "internal_volume":
        return {STORAGE: b"schema_version: 1\ndevices: [{id: internal, volume_name: Sample}]\n"}
    if case == "unnamed_device":
        return {STORAGE: b"schema_version: 1\ndevices: [{id: sample}]\n"}
    if case == "storage":
        return {
            STORAGE: b"schema_version: 1\ndevices: [{id: sample, title: Sample, locations: [{}]}]\n"
        }
    if case in {"missing_input", "replaced_panel", "replaced_tab", "wrong_kind"}:
        panel: dict[str, Any] = dict(id="values", module="metrics-table")
        tab = dict(id="results-view", title="Test", panels=[panel])
        if case == "replaced_panel":
            panel["replace"] = True
        elif case == "replaced_tab":
            tab["replace"] = True
        elif case == "missing_input":
            tab["id"] = "new-tab"
        else:
            panel["inputs"] = {"metrics": "image:0"}
        reset = case in {"missing_input", "wrong_kind"}
        return {OVERLAY: json.dumps(dict(schema_version=1, reset=reset, tabs=[tab])).encode()}
    if case == "view":
        return {
            OVERLAY: b"""schema_version: 1
tabs:
  - id: diagnostics
    title: Test
    panels:
      - id: counts
        module: metrics-table
        inputs: {metrics: metrics}
        config: {keys: 0}
"""
        }
    if case == "module":
        spec = {"id": "bad", "version": "1.0.0"}
        manifest = json.dumps(spec).encode()
        code = b"throw Error('never execute')"
        sha = hashlib.sha256(manifest + b"\0" + code).hexdigest()
        pins = dict(schema_version=2, modules=[dict(**spec, sha256=sha, enabled=False)], pending=[])
        return {
            personal.PINS: json.dumps(pins).encode(),
            f"modules/{sha}/bad/module.json": manifest,
            f"modules/{sha}/bad/index.tsx": code,
        }
    raise AssertionError(case)


@pytest.mark.parametrize(
    "case",
    [
        "duplicate_id",
        "duplicate_port",
        "dependency",
        "orphan_policy",
        "large_policy",
        "large_view",
        "watcher",
        "storage",
        "internal_volume",
        "unnamed_device",
        "view",
        "missing_input",
        "replaced_panel",
        "replaced_tab",
        "wrong_kind",
        "module",
    ],
)
def test_reject_invalid_profile_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    base = tmp_path.resolve()
    source = base / "one/.local"
    target = base / "two/.local"
    target.parent.mkdir()
    _select(monkeypatch, source, base)
    files = {personal.PROFILE: b'{"schema_version":1,"mode":"demo"}', **_broken(case)}
    _write(source, files)
    backup = base / "export.zip"
    archive = base / "invalid.zip"
    _archive(archive, files)
    status = [personal._cli(argparse.Namespace(operation="personal-export", archive=backup))]
    _select(monkeypatch, target, base)
    status.append(personal._cli(argparse.Namespace(operation="personal-check", archive=archive)))
    for apply in (False, True):
        status.append(
            personal._cli(
                argparse.Namespace(
                    operation="personal-import", archive=archive, root=str(base), apply=apply
                )
            )
        )
    print(case, "export/check/preview/apply", status, "published", target.exists())
    assert status == [2, 2, 2, 2]
    assert not backup.exists() and not target.exists()
    assert not list(target.parent.iterdir())


def test_read_valid_previous_format(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path.resolve()
    local = base / ".local"
    _select(monkeypatch, local, base)
    archive = base / "old.zip"
    files = {
        personal.PROFILE: b'{"schema_version":1,"mode":"research","root":"old"}',
        WATCH: b'{"schema_version":1,"debounce":0.125}',
        OVERLAY: b'{"schema_version":1,"tabs":[]}',
    }
    _archive(archive, files)
    personal.restore(archive, str(base), apply=True)
    assert settings.read_settings() == ("research", base, None, True)
    assert discovery.Watcher(base, base / "unused.json").debounce == 0.125


@pytest.mark.parametrize("external_write", [False, True])
def test_interrupted_staging_leaves_destination_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, external_write: bool
) -> None:
    """Inject a deterministic I/O failure or competing writer during private staging."""
    base = tmp_path.resolve()
    dest = base / "target"
    local = dest / ".local"
    dest.mkdir()
    _select(monkeypatch, local, base)
    archive = base / "ok.zip"
    _archive(archive, {personal.PROFILE: b'{"schema_version":1,"mode":"demo"}'})
    actual = Path.chmod

    def interfere(path: Path, mode: int, **kwargs: Any) -> None:
        if path.name == "portal.yaml" and dest in path.parents:
            if not external_write:
                raise OSError("stage failed")
            local.mkdir()
            (local / "keep").write_text("other writer")
        actual(path, mode, **kwargs)

    monkeypatch.setattr(Path, "chmod", interfere)
    with pytest.raises(OSError):
        personal.restore(archive, str(base), apply=True)
    if external_write:
        assert (local / "keep").read_text() == "other writer"
        assert list(local.iterdir()) == [local / "keep"]
    else:
        assert not list(dest.iterdir())


@pytest.mark.parametrize("reset", [False, True])
def test_overlay_may_inherit_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reset: bool
) -> None:
    """Only complete replacements need explicit inputs when the source is unavailable."""
    base = tmp_path.resolve()
    _select(monkeypatch, base / ".local", base)
    archive = base / "partial.zip"
    panel = dict(id="values", module="metrics-table", config={"keys": ["mae"]})
    tab = dict(id="results-view", panels=[panel])
    view = json.dumps(dict(schema_version=1, reset=reset, tabs=[tab])).encode()
    _archive(archive, {personal.PROFILE: b'{"schema_version":1,"mode":"demo"}', OVERLAY: view})
    personal.restore(archive, str(base), apply=True)
    assert (settings.LOCAL / OVERLAY).read_bytes() == view
