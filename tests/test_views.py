"""Exercise view overlays only against synthetic records and isolated roots."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from app import views

PROJECT = {"id": "demo", "path": "projects/demo"}
EXPERIMENT = {
    "project_id": "demo",
    "series_id": "LAB",
    "experiment_id": "LAB-001",
    "path": "projects/demo/experiments/LAB-001_example",
    "artifacts": [
        {
            "id": "pic1",
            "path": "images/a.png",
            "relative_path": "images/a.png",
            "preview": "image",
            "artifact_id": "map",
        },
        {"id": "pic2", "path": "images/b.png", "relative_path": "images/b.png", "preview": "image"},
        {"id": "table", "path": "data.csv", "relative_path": "data.csv", "preview": "csv"},
    ],
}
RUN = {
    "run_id": "r01",
    "artifacts": [
        {
            "id": "pic3",
            "path": "images/c.png",
            "relative_path": "images/c.png",
            "preview": "image",
            "artifact_id": "map",
        }
    ],
}
METRICS = {"id": "metrics", "module": "metrics-table", "inputs": {"metrics": "metrics"}}
IMAGE = {"id": "view", "module": "image-viewer", "inputs": {"image": "image:0"}}
DEFAULT = {"id": "main", "title": "Results", "panels": [METRICS]}


def _write(path: Path, *tabs: dict, reset: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"schema_version": 1, "tabs": list(tabs), "reset": reset}
    # Reused fixture objects must serialize as ordinary values, never YAML anchors.
    path.write_text(yaml.safe_dump(json.loads(json.dumps(data)), sort_keys=False), encoding="utf8")
    return path


@pytest.fixture
def root(tmp_path: Path) -> Path:
    base = tmp_path.resolve()
    _write(base / "portal/views/default.yaml", DEFAULT)
    return base


def _resolve(base: Path, run: dict | None = None, exp: dict = EXPERIMENT) -> dict:
    return views.resolve(base, PROJECT, exp, run, base / "portal/views")


def _snapshot(root: Path) -> dict:
    return {
        file.relative_to(root): (
            file.stat().st_mtime_ns,
            hashlib.sha256(file.read_bytes()).hexdigest(),
        )
        for file in root.rglob("*")
        if file.is_file()
    }


def test_installed_examples_match_registry_and_legacy_inputs(root: Path) -> None:
    views.VALIDATOR.check_schema(views.VALIDATOR.schema)
    assert {
        "image-viewer",
        "image-comparison",
        "interactive-plot",
        "metrics-table",
    } <= views.registry().keys()
    for path in (views.PORTAL / "views").rglob("*.yaml"):
        views.validate_view(path)
    from app import index, settings

    catalog = index.build(settings.DEMO)
    assert len(catalog["experiments"]) == 2 and not catalog["issues"]
    assert all(
        r["view"]["tabs"][0]["panels"][0]["module"] == "image-viewer"
        for e in catalog["experiments"]
        for r in e["runs"]
    )


def test_full_precedence_reindex_and_no_data_writes(root: Path) -> None:
    project = root / PROJECT["path"]
    exp = root / EXPERIMENT["path"]
    overlays = root / "portal/views/projects/demo"
    exp_overlay = overlays / "experiments/LAB-001"
    _write(
        project / "view.yaml",
        {"id": "main", "title": "Project", "panels": [{**IMAGE, "config": {"height": 330}}]},
    )
    _write(overlays / "view.yaml", {"id": "main", "title": "Overlay"})
    _write(project / "series/LAB/view.yaml", {"id": "main", "title": "Series"})
    _write(overlays / "series/LAB/view.yaml", {"id": "main", "layout": "two-column"})
    _write(exp / "view.yaml", {"id": "main", "title": "Experiment"})
    _write(
        exp_overlay / "view.yaml",
        {"id": "main", "panels": [{"id": "view", "inputs": {"image": "artifact://map"}}]},
    )
    _write(exp / "runs/r01/view.yaml", {"id": "main", "title": "Run"})
    file = _write(
        exp_overlay / "runs/r01/view.yaml",
        {"id": "main", "panels": [{"id": "view", "config": {"title": "Overlay Run"}}]},
    )
    before = _snapshot(root)
    original = deepcopy((PROJECT, EXPERIMENT, RUN))
    resolved = _resolve(root, RUN)
    assert not resolved["issues"]
    assert [s["scope"] for s in resolved["sources"]] == [
        "portal",
        "project",
        "project",
        "series",
        "series",
        "experiment",
        "experiment",
        "run",
        "run",
    ]
    assert resolved["sources"][-1]["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    tab = resolved["tabs"][0]
    assert tab["title"] == "Run" and tab["layout"] == "two-column"
    panel = tab["panels"][1]
    assert panel["inputs"] == {"image": "pic3"}
    assert panel["config"] == {"title": "Overlay Run", "height": 330}
    assert panel["origins"]["config.height"] == "projects/demo/view.yaml"
    assert panel["origins"]["config.title"].endswith("LAB-001/runs/r01/view.yaml")
    assert panel["origins"]["inputs.image"].endswith("LAB-001/view.yaml")
    assert resolved["versions"]["image-viewer"] == "1.0.0"
    assert _resolve(root)["tabs"][0]["panels"][1]["inputs"] == {"image": "pic1"}
    assert _snapshot(root) == before and (PROJECT, EXPERIMENT, RUN) == original

    # A new agent's change affects future resolutions, not the original snapshot.
    _write(project / "view.yaml", {"id": "main", "panels": [{**IMAGE, "config": {"height": 400}}]})
    assert _resolve(root, RUN)["tabs"][0]["panels"][1]["config"]["height"] == 400
    assert panel["config"]["height"] == 330


def test_tab_and_panel_operations_and_reset(root: Path) -> None:
    project = root / PROJECT["path"]
    _write(
        project / "view.yaml",
        {"id": "new", "title": "Images", "panels": [IMAGE], "position": 0},
        {"id": "main", "panels": [{**IMAGE, "position": 0}]},
    )
    _write(
        project / "series/LAB/view.yaml",
        {"id": "new", "replace": True, "title": "Stats", "panels": [METRICS]},
        {"id": "main", "panels": [{"id": "metrics", "remove": True}]},
    )
    result = _resolve(root)
    assert [x["id"] for x in result["tabs"]] == ["new", "main"]
    assert result["tabs"][0]["panels"][0]["id"] == "metrics"
    assert [x["id"] for x in result["tabs"][1]["panels"]] == ["view"]
    assert _resolve(root, exp={**EXPERIMENT, "series_id": "OTHER"})["tabs"][0]["title"] == "Images"
    _write(
        root / EXPERIMENT["path"] / "view.yaml",
        {"id": "new", "remove": True},
        {"id": "main", "panels": [{**METRICS, "id": "view", "replace": True}]},
    )
    assert len(_resolve(root)["tabs"]) == 1
    assert _resolve(root)["tabs"][0]["panels"][0]["module"] == "metrics-table"
    _write(root / EXPERIMENT["path"] / "runs/r01/view.yaml", reset=True)
    resolved = _resolve(root, RUN)
    assert not resolved["issues"]
    assert resolved["tabs"][0]["panels"][0]["id"] == "metrics"
    assert resolved["tabs"][0]["origin"] == "portal/views/default.yaml"


def test_module_switch_discards_stale_fields(root: Path) -> None:
    _write(
        root / PROJECT["path"] / "view.yaml",
        {
            "id": "main",
            "panels": [{**IMAGE, "sync_group": "a", "config": {"height": 220}, "version": "3.0.0"}],
        },
    )
    _write(
        root / EXPERIMENT["path"] / "view.yaml",
        {"id": "main", "panels": [{**METRICS, "id": "view"}]},
    )
    panel = _resolve(root)["tabs"][0]["panels"][1]
    assert "error" not in panel and "sync_group" not in panel
    assert "height" not in panel["config"] and panel["inputs"] == {"metrics": "$metrics"}


@pytest.mark.parametrize(
    "changes",
    [
        [{"id": "main"}, {"id": "main"}],
        [{"id": "main", "position": 0}, {"id": "second", "position": 0}],
        [{"id": "main", "panels": [METRICS, METRICS]}],
        [{"id": "main", "remove": True, "replace": True}],
        [{"id": "main", "layout": "free-html"}],
        [{"id": "main", "panels": [{**IMAGE, "entry": "user.tsx"}]}],
        [{"id": "main", "panels": [{**IMAGE, "inputs": {"image": "artifact://../private.txt"}}]}],
        [{"id": "main", "panels": [{**IMAGE, "inputs": {"image": "https://invalid/image.png"}}]}],
        [{"id": "main", "panels": [{**IMAGE, "config": {"password": "blocked-content"}}]}],
    ],
)
def test_bad_layer_is_isolated_and_rejected(root: Path, changes: list[dict]) -> None:
    file = _write(root / PROJECT["path"] / "view.yaml", *changes)
    with pytest.raises(ValueError):
        views.validate_view(file)
    result = _resolve(root)
    assert result["issues"] and "blocked-content" not in json.dumps(result)
    assert result["tabs"][0]["title"] == "Results"


def test_atomic_rejection_and_later_valid_patch(root: Path) -> None:
    _write(
        root / PROJECT["path"] / "view.yaml",
        {"id": "main", "title": "Ignore this change"},
        {"id": "missing", "remove": True},
    )
    _write(root / EXPERIMENT["path"] / "view.yaml", {"id": "main", "layout": "two-column"})
    result = _resolve(root)
    assert result["issues"]
    assert result["tabs"][0]["title"] == "Results"
    assert result["tabs"][0]["layout"] == "two-column"


@pytest.mark.parametrize(
    "bad",
    [
        {"module": "not-installed"},
        {"version": "2.0.0"},
        {"config": {"height": -1}},
        {"inputs": {}},
        {"inputs": {"bad": "image:0"}},
        {"inputs": {"image": "image:9"}},
        {"inputs": {"image": "artifact://data.csv"}},
        {"inputs": {"image": "metrics"}},
    ],
)
def test_bad_panel_does_not_affect_working_panels(root: Path, bad: dict) -> None:
    _write(root / PROJECT["path"] / "view.yaml", {"id": "main", "panels": [{**IMAGE, **bad}]})
    result = _resolve(root)
    assert not result["issues"]
    good, broken = result["tabs"][0]["panels"]
    assert good["inputs"] == {"metrics": "$metrics"}
    assert broken["error"] and not broken["inputs"]


def test_input_scope_and_ambiguous_artifacts(root: Path) -> None:
    _write(
        root / PROJECT["path"] / "view.yaml",
        {
            "id": "main",
            "panels": [
                {**IMAGE, "id": f"panel{i}", "inputs": {"image": token}}
                for i, token in enumerate(
                    [
                        "image:1",
                        "artifact://images/b.png",
                        "artifact://images/c.png",
                        "artifact://map",
                    ]
                )
            ],
        },
    )
    panels = _resolve(root)["tabs"][0]["panels"]
    assert "error" in panels[3]
    panels = _resolve(root, RUN)["tabs"][0]["panels"]
    assert [p["inputs"]["image"] for p in panels[1:]] == ["pic1", "pic2", "pic3", "pic3"]
    exp = {**EXPERIMENT, "artifacts": [EXPERIMENT["artifacts"][0]] * 2}
    assert "error" in _resolve(root, exp=exp)["tabs"][0]["panels"][-1]


def test_reject_unsafe_files_and_versions(root: Path) -> None:
    file = root / PROJECT["path"] / "view.yaml"
    file.parent.mkdir(parents=True)
    for raw in [
        "schema_version: 2\ntabs: []",
        "schema_version: 1\ntabs: &x [*x]",
        "schema_version: 1\ntabs: []\ntabs: []",
        "x" * (views.LIMIT + 1),
    ]:
        file.write_text(raw)
        with pytest.raises(ValueError):
            views.validate_view(file)
        assert _resolve(root)["issues"]
    file.unlink()
    file.symlink_to(root / "portal/views/default.yaml")
    assert _resolve(root)["issues"]


def test_registry_discovers_code_manifest_only(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(views.settings, "CONFIG", root / "profile")
    base = root / "modules"
    data = {**views.registry()["metrics-table"], "id": "new-module"}
    monkeypatch.setattr(views, "MODULES", base)
    module = base / data["id"]
    module.mkdir(parents=True)
    file = module / "module.json"
    file.write_text(json.dumps(data))
    assert not views.registry()
    (module / "index.tsx").write_text("/* no execution */")
    assert views.registry() == {"new-module": data}
    file.write_text(
        json.dumps({**data, "config_schema": {"type": "object", "$ref": "https://invalid/"}})
    )
    assert not views.registry()


def test_unconfigured_legacy_overlays_do_not_leak(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(views, "PORTAL", root / "portal")
    monkeypatch.setattr(views.settings, "OVERLAYS", None)
    _write(root / "portal/views/projects/demo/view.yaml", {"id": "main", "title": "private"})
    result = views.resolve(root, PROJECT, EXPERIMENT)
    assert result["tabs"][0]["title"] == "Results"
    assert len(result["sources"]) == 1


def test_local_module_registration_filters_unrelated_fields(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = root / "other-install" / "custom-module"
    module.mkdir(parents=True)
    manifest = {**views.registry()["metrics-table"], "id": module.name}
    (module / "module.json").write_text(json.dumps({**manifest, "internal_note": "do not publish"}))
    (module / "index.tsx").write_text("/* module */")
    monkeypatch.setattr(views.settings, "CONFIG", root)
    assert module.name not in views.registry()
    (root / "modules.json").write_text(json.dumps({"modules": [str(module)]}))
    from app import extensions

    assert module.name not in views.registry()  # Legacy declarations require renewed trust.
    pin = extensions.inspect(module)[0]["sha256"]
    extensions.change("module-register", str(module), pin)
    assert views.registry()[module.name] == {**manifest, "digest": pin}


def test_default_tab_inheritance_reset_and_removed_target(root: Path) -> None:
    """A removed target must not break navigation to the other tabs."""
    default = root / "portal/views/default.yaml"
    default.write_text(default.read_text() + "default_tab: main\n")
    project = root / PROJECT["path"]
    _write(project / "view.yaml", {"id": "plot", "title": "Plot", "panels": [IMAGE]})
    series = project / "series/LAB/view.yaml"
    series.parent.mkdir(parents=True)
    series.write_text("schema_version: 1\ndefault_tab: plot\n")
    result = _resolve(root)
    assert result["default_tab"] == "plot" and result["default_origin"].endswith(
        "series/LAB/view.yaml"
    )
    exp = root / EXPERIMENT["path"]
    _write(exp / "view.yaml", {"id": "plot", "remove": True})
    broken = _resolve(root)
    assert "default_tab" not in broken and "plot" in broken["issues"][0]
    _write(exp / "runs/r01/view.yaml", reset=True)
    restored = _resolve(root, RUN)
    assert restored["default_tab"] == "main" and not restored["issues"]
