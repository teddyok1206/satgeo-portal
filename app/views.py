"""Resolve local, declarative visualization layers against one catalog result."""

import hashlib
import json
import os
import re
from collections.abc import Iterator
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, SchemaError

from app import contract, safe, settings

PORTAL = Path(__file__).parent.parent
MODULES = PORTAL / "web/src/modules"
SCHEMA = PORTAL / "schemas/view.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
LIMIT = 96 * 1024
Record = dict[str, Any]
ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
TYPES = {"metrics", "image", "csv", "text", "metadata"}


@lru_cache(maxsize=64)
def _config_validator(schema: str) -> Draft202012Validator:
    """Compile only self-contained schemas. A manifest never triggers a URL fetch."""
    parsed = json.loads(schema)
    if parsed.get("type") != "object" or re.search(r'"\$(?:dynamic|recursive)?ref"', schema, re.I):
        raise ValueError("모듈 설정 스키마를 확인하세요.")
    Draft202012Validator.check_schema(parsed)
    return Draft202012Validator(parsed)


def _manifest(directory: Path) -> Record:
    if (
        safe.file_info(directory, "module.json").st_size > 128 * 1024
        or safe.file_info(directory, "index.tsx").st_size > 2 * 1024 * 1024
    ):
        raise ValueError("모듈 용량을 확인하세요.")
    data = contract.read_record(directory, "module.json")
    if (
        data["id"] != directory.name
        or len(data["id"]) > 64
        or safe.clean(data) != data
        or not VERSION.fullmatch(data["version"])
        or data["entry"] != "index.tsx"
        or data["error_handling"] != "panel"
        or not all(isinstance(data[k], str) and data[k].strip() for k in ("name", "description"))
        or not all(isinstance(data[k], list) for k in ("dependencies", "interactions"))
        or not all(isinstance(item, str) for item in data["interactions"] + data["dependencies"])
        or not all(
            isinstance(data[k], dict)
            for k in ("inputs", "optional_inputs", "defaults", "config_schema")
        )
        or data["inputs"].keys() & data["optional_inputs"].keys()
    ):
        raise ValueError("모듈 선언 오류")
    for kinds in (data["inputs"] | data["optional_inputs"]).values():
        if not isinstance(kinds, list) or not kinds or not set(kinds) <= TYPES:
            raise ValueError("모듈 입력 형식 오류")
    safe.file_info(directory, "index.tsx")
    _config_validator(json.dumps(data["config_schema"]))
    fields = (
        "id",
        "version",
        "name",
        "description",
        "inputs",
        "optional_inputs",
        "config_schema",
        "defaults",
        "entry",
        "interactions",
        "dependencies",
        "error_handling",
    )
    return {key: data[key] for key in fields}


def builtins() -> dict[str, Record]:
    """Load only bundled manifest data, independent of the current private profile."""
    modules = {}
    try:
        with safe.directory(MODULES) as fd, os.scandir(fd) as entries:
            names = sorted(
                e.name for e in entries if ID.fullmatch(e.name) and e.is_dir(follow_symlinks=False)
            )
    except (OSError, ValueError):
        return {}
    for name in names:
        try:
            modules[name] = _manifest(MODULES / name)
        except (KeyError, OSError, TypeError, ValueError, SchemaError):
            # A reference to this unavailable module gets its own panel error.
            continue
    return modules


def registry() -> dict[str, Record]:
    """Read trusted local build manifests without importing any renderer code."""
    from app import extensions

    modules = builtins()
    for key, item in extensions.active().items():
        modules.setdefault(key, item)
    return modules


def _check_list(items: list[Record]) -> None:
    ids = set()
    positions = set()
    for item in items:
        if item["id"] in ids:
            raise ValueError("같은 단계에서 ID가 중복됐습니다.")
        ids.add(item["id"])
        if "position" in item:
            position = item["position"]
            if type(position) is not int or position in positions:
                raise ValueError("같은 단계의 위치가 잘못됐거나 중복됐습니다.")
            positions.add(position)
        for ref in item.get("inputs", {}).values():
            if ref.startswith("artifact://"):
                safe.parts(ref.removeprefix("artifact://"))
        _check_list(item.get("panels", []))


@lru_cache(maxsize=64)
def _parse(raw: bytes) -> Record:
    """Parse one immutable patch with no evaluator, remote schema or YAML alias."""
    try:
        doc = yaml.load(raw.decode("utf-8-sig"), Loader=contract.ContractLoader)
        json.dumps(doc, allow_nan=False, ensure_ascii=False).encode()
        if not VALIDATOR.is_valid(doc) or type(doc["schema_version"]) is not int:
            raise ValueError
        if safe.clean(doc) != doc:
            raise ValueError
    except (yaml.YAMLError, ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("View v1 문서 형식 또는 공개 범위를 확인하세요.") from exc
    _check_list(doc.get("tabs", []))
    return doc


def _configuration(panel: Record, modules: Record) -> tuple[Record, Record]:
    module = modules.get(panel["module"])
    if module is None:
        raise ValueError("등록되지 않은 모듈입니다.")
    if panel.get("version", module["version"]) != module["version"]:
        raise ValueError("모듈 버전이 일치하지 않습니다.")
    if panel.get("inputs", {}).keys() - module["inputs"].keys() - module["optional_inputs"].keys():
        raise ValueError("모듈에서 지원하지 않는 입력 이름입니다.")
    config = module["defaults"] | panel.get("config", {})
    if not _config_validator(json.dumps(module["config_schema"])).is_valid(config):
        raise ValueError("모듈 설정이 config_schema와 일치하지 않습니다.")
    return module, config


def validate_view(path: Path) -> None:
    """Check an isolated layer. Inherited fields and artifacts need a full resolve.

    Raises:
        ValueError: The document or an explicitly declared module is invalid.
    """
    try:
        layer = _parse(safe.read_bytes(path.parent, path.name, LIMIT))
    except OSError as exc:
        raise ValueError("View 파일을 안전하게 열 수 없습니다.") from exc
    modules = registry()
    overlays = settings.OVERLAYS
    if overlays is not None and path.is_relative_to(overlays):
        relative = path.relative_to(overlays).as_posix()
        validate_overlay(relative, overlays, settings.ROOT, modules, {})
        return
    for tab in layer.get("tabs", []):
        for panel in tab.get("panels", []):
            if "module" in panel:
                _configuration(panel, modules)


def _merge(
    previous: list[Record], changes: list[Record], source: str, *, tabs: bool
) -> list[Record]:
    """Merge ID-addressed siblings atomically. Positions refer to the final list."""
    entries = {x["id"]: deepcopy(x) for x in previous}
    positions = {}
    for change in changes:
        key = change["id"]
        if (change.get("remove") or change.get("replace")) and key not in entries:
            raise ValueError("삭제 또는 교체할 ID가 없습니다.")
        if change.get("remove"):
            del entries[key]
            continue
        item = entries.get(key, {})
        if change.get("replace") or ("module" in change and change["module"] != item.get("module")):
            item = {}
        origins = item.setdefault("origins", {})
        item["origin"] = source
        for field, value in change.items():
            if field == "replace":
                continue
            if field == "panels":
                item[field] = _merge(item.get(field, []), value, source, tabs=False)
            elif field in {"config", "inputs"}:
                item.setdefault(field, {}).update(deepcopy(value))
                origins.update({f"{field}.{k}": source for k in value})
            else:
                origins[field] = source
                if field == "position":
                    positions[value] = key
                else:
                    item[field] = value
        if tabs:
            if not item.get("title") or not item.get("panels"):
                raise ValueError("탭에는 제목과 하나 이상의 패널이 필요합니다.")
            item.setdefault("layout", "vertical")
            origins.setdefault("layout", "portal/schemas/view.schema.json")
        elif not item.get("module"):
            raise ValueError("새 패널에는 모듈이 필요합니다.")
        entries[key] = item
    if len(entries) > 32:
        raise ValueError("탭 또는 패널 수가 한도를 초과했습니다.")
    order = [key for key in entries if key not in positions.values()]
    for index, key in sorted(positions.items()):
        if index >= len(entries):
            raise ValueError("요청한 위치가 목록 범위를 벗어납니다.")
        order.insert(index, key)
    return [entries[key] for key in order]


def _layers(
    root: Path | None,
    project: Record,
    exp: Record,
    run: Record | None,
    views: Path,
    *,
    overlay_dir: Path | None = None,
) -> Iterator[tuple[str, Path, str]]:
    """Pair each research declaration with its portal-only overlay."""
    yield "portal", views, "default.yaml"
    overlays: Path | None = views
    if views == PORTAL / "views":
        overlays = settings.OVERLAYS if root == settings.ROOT else None
    if overlay_dir is not None:
        overlays = overlay_dir
    physical = project["path"]
    overlay = "projects/" + project["id"]
    folder = exp.get("path", "")
    if "legacy_path" in project and folder.startswith(project["legacy_path"] + "/"):
        physical = project["legacy_path"]
    is_study = folder.startswith(physical + "/experiments/")
    if root is not None:
        yield "project", root, physical + "/view.yaml"
    if overlays is not None:
        yield "project", overlays, overlay + "/view.yaml"
    if series := exp.get("series_id"):
        subpath = "/series/" + series + "/view.yaml"
        if root is not None and (is_study or "experiment_id" not in exp):
            yield "series", root, physical + subpath
        if overlays is not None:
            yield "series", overlays, overlay + subpath
    if "experiment_id" not in exp:
        return
    overlay += "/experiments/" + exp["experiment_id"]
    if root is not None and is_study:
        yield "experiment", root, folder + "/view.yaml"
    if overlays is not None:
        yield "experiment", overlays, overlay + "/view.yaml"
    if run:
        run_id = run["run_id"]
        if root is not None and is_study:
            directory = folder + "/runs/" + run_id
            directory = run.get("legacy_path", directory)
            yield "run", root, directory + "/view.yaml"
        if overlays is not None:
            yield "run", overlays, overlay + "/runs/" + run_id + "/view.yaml"


class ViewIssue(ValueError):
    """A validation diagnostic that discloses only schema-checked tab/panel IDs."""


def _apply(tabs: list[Record], defaults: list[Record], layer: Record, label: str) -> list[Record]:
    """Use the same inheritance and reset semantics for runtime and recovery."""
    return _merge(defaults if layer.get("reset") else tabs, layer.get("tabs", []), label, tabs=True)


def _preferred(current: Record, default: Record, layer: Record, label: str) -> Record:
    """Merge the opening tab independently from its position in the dashboard."""
    if "default_tab" in layer:
        return dict(default_tab=layer["default_tab"], default_origin=label)
    return default if layer.get("reset") else current


def _declarations(root: Path, project: str) -> dict[str, Record]:
    """Read only metadata for this project, never an adapter, result or asset.

    Series are explicit. Folder names, experiment numbers and directory order
    cannot identify the series. Duplicate declarations cannot select a parent.
    """
    directory = f"projects/{project}/experiments"
    entries: dict[str, Record] = {}
    try:
        with safe.directory(root / directory) as fd, os.scandir(fd) as listing:
            for entry in listing:
                if not contract.visible(entry.name) or not entry.is_dir(follow_symlinks=False):
                    continue
                path = f"{directory}/{entry.name}"
                try:
                    data = contract.read_record(root, path + "/experiment.yaml")
                except FileNotFoundError:
                    continue
                key = data.get("experiment_id")
                series = data.get("series_id")
                if not isinstance(key, str) or data.get("project_id") != project or key in entries:
                    raise ValueError("실험 선언의 ID와 중복 여부를 확인하세요.")
                if series and (
                    not isinstance(series, str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", series)
                ):
                    raise ValueError("시리즈 ID가 잘못됐습니다.")
                entries[key] = {"path": path, "series_id": series}
    except FileNotFoundError:
        pass
    return entries


def _validate_panel(panel: Record, modules: Record) -> None:
    """Check names and static input kinds without opening any result file."""
    manifest, _ = _configuration(panel, modules)
    inputs = panel.get("inputs", {})
    if manifest["inputs"].keys() - inputs.keys():
        raise ValueError("Missing module inputs")
    accepted = manifest["inputs"] | manifest["optional_inputs"]
    for key, ref in inputs.items():
        if ref == "metrics" and "metrics" not in accepted[key]:
            raise ValueError("Unexpected metrics input")
        if ref.startswith("image:") and "image" not in accepted[key]:
            raise ValueError("Unexpected image input")


def validate_overlay(
    relative: str,
    overlays: Path,
    study: Path | None,
    modules: Record,
    declarations: dict[str, dict[str, Record]],
) -> None:
    """Check a target overlay after merging the available parent chain.

    Args:
        relative: The overlay path beneath the profile's views directory.
        overlays: Approved local or staged overlay root.
        study: Explicitly allowed study, never a root obtained from a ZIP.
        modules: Inert bundled and verified private manifests.
        declarations: One metadata map per project within this single preflight.

    Raises:
        ViewIssue: A panel is invalid or its parent is unresolved.
        ValueError: A path or layer is invalid.
    """
    parts = safe.parts(relative)
    if (
        len(parts) not in (3, 5, 7)
        or parts[0] != "projects"
        or parts[-1] != "view.yaml"
        or len(parts) > 3
        and parts[2] not in {"series", "experiments"}
        or len(parts) == 7
        and (parts[2] != "experiments" or parts[4] != "runs")
    ):
        raise ValueError("지원하지 않는 View 경로입니다.")
    pid = parts[1]
    project = dict(id=pid, path="projects/" + pid)
    exp: Record = {}
    run = None
    if len(parts) > 3:
        if parts[2] == "series":
            exp["series_id"] = parts[3]
        else:
            exp["experiment_id"] = parts[3]
            if study is not None:
                if pid not in declarations:
                    declarations[pid] = _declarations(study, pid)
                exp.update(declarations[pid].get(parts[3], {}))
            if len(parts) == 7:
                run = {"run_id": parts[5]}
    tabs: list[Record] = []
    defaults: list[Record] = []
    preferred: Record = {}
    portal_preference: Record = {}
    for scope, base, name in _layers(
        study, project, exp, run, PORTAL / "views", overlay_dir=overlays
    ):
        try:
            layer = _parse(safe.read_bytes(base, name, LIMIT))
        except FileNotFoundError:
            if scope == "portal" or (base == overlays and name == relative):
                raise
            continue
        try:
            tabs = _apply(tabs, defaults, layer, name)
        except ValueError as exc:
            ids = [
                t["id"] + "/" + p["id"] for t in layer.get("tabs", []) for p in t.get("panels", [])
            ]
            raise ViewIssue(
                f"View 상속 미확인 · {scope} · {', '.join(ids[:8]) or '탭'} · "
                "상위 선언과 --root를 확인하세요. 적용 보류."
            ) from exc
        preferred = _preferred(preferred, portal_preference, layer, name)
        if scope == "portal":
            defaults = tabs
            portal_preference = preferred
    if preferred and preferred["default_tab"] not in {t["id"] for t in tabs}:
        raise ViewIssue(f"기본 탭 {preferred['default_tab']} 없음")
    for tab in tabs:
        for panel in tab["panels"]:
            try:
                _validate_panel(panel, modules)
            except ValueError as exc:
                raise ViewIssue(
                    f"View 설정 미확인 · {tab['id']}/{panel['id']} · "
                    "모듈 버전·설정·입력과 상위 선언을 확인하세요. 적용 보류."
                ) from exc


def _input(ref: str, accepted: list[str], results: list[Record]) -> str:
    """Resolve symbols only against the selected run and its experiment."""
    if ref == "metrics":
        if "metrics" not in accepted:
            raise ValueError("지표를 받을 수 없는 입력입니다.")
        return "$metrics"
    if ref.startswith("image:"):
        if any(r.get("missing_images") for r in results):
            raise ValueError(
                "누락된 그림이 있어 위치 참조를 중단했습니다. artifact:// ID를 지정하세요."
            )
        index = int(ref[6:])
        images = [a for r in results for a in r.get("artifacts", []) if a["preview"] == "image"]
        matches = images[index : index + 1]
    else:
        key = ref.removeprefix("artifact://")
        matches = []
        for result in results:
            if key in result.get("missing_artifact_ids", []) or key in result.get(
                "missing_artifact_paths", []
            ):
                scope = "실행 " + result["run_id"] if "run_id" in result else "실험 공통"
                raise ValueError(f"{scope} · 선언된 결과 누락. 공통 결과로 대체하지 않습니다.")
            for file in result.get("artifacts", []):
                if key in (file.get("artifact_id"), file.get("relative_path")):
                    matches.append(file)
            if matches:
                break
    if not matches:
        raise ValueError("선택한 결과에서 입력을 찾지 못했습니다.")
    if len(matches) > 1:
        raise ValueError("입력 참조가 여러 결과에 해당합니다.")
    if matches[0]["preview"] not in accepted:
        raise ValueError("결과 미리보기 형식이 모듈 입력과 다릅니다.")
    return matches[0]["id"]


def _bind(panel: Record, modules: Record, results: list[Record]) -> None:
    """Keep a missing or incompatible panel from hiding its working siblings."""
    try:
        module, config = _configuration(panel, modules)
        accepted = module["inputs"] | module["optional_inputs"]
        refs = panel.get("inputs", {})
        if module["inputs"].keys() - refs.keys():
            raise ValueError("필수 입력이 선언되지 않았습니다.")
        panel["inputs"] = {k: _input(ref, accepted[k], results) for k, ref in refs.items()}
        panel["config"] = config
        panel["version"] = module["version"]
        if "digest" in module:
            panel["digest"] = module["digest"]
        manifest = f"portal/web/src/modules/{module['id']}/module.json"
        if not (MODULES / module["id"]).is_dir():
            manifest = f"local-module:{module['id']}/module.json"
        for field in ["version", *(f"config.{k}" for k in config)]:
            panel["origins"].setdefault(field, manifest)
    except ValueError as exc:
        panel.update(error=str(exc), inputs={}, config={})


def resolve(
    root: Path,
    project: Record,
    exp: Record,
    run: Record | None = None,
    view_dir: Path | None = None,
    modules: dict[str, Record] | None = None,
) -> Record:
    """Resolve a fresh view without mutating the provided experiment or its files.

    Args:
        root: Approved SATGEO directory.
        project: Catalog project containing the experiment.
        exp: Experiment with indexed artifacts.
        run: Selected execution, if any.
        view_dir: Alternate portal overlay directory for isolated tests.
        modules: Immutable manifest snapshot shared within a single rebuild.

    Returns:
        Ordered tabs, module versions, per-field provenance and local diagnostics.
    """
    views = view_dir or PORTAL / "views"
    tabs: list[Record] = []
    defaults: list[Record] = []
    sources, issues = [], []
    preferred: Record = {}
    portal_preference: Record = {}
    for scope, base, path in _layers(root, project, exp, run, views):
        prefix = (
            "portal/views/"
            if base == views
            else "portal/.local/config/views/"
            if base == settings.OVERLAYS
            else ""
        )
        label = safe.redact(prefix + path)
        try:
            raw = safe.read_bytes(base, path, LIMIT)
            layer = _parse(raw)
            tabs = _apply(tabs, defaults, layer, label)
            preferred = _preferred(preferred, portal_preference, layer, label)
            if scope == "portal":
                defaults = deepcopy(tabs)
                portal_preference = preferred
            sources.append(dict(scope=scope, path=label, sha256=hashlib.sha256(raw).hexdigest()))
        except FileNotFoundError:
            if scope == "portal":
                issues.append(f"{label} · 기본 구성이 없습니다.")
        except OSError:
            issues.append(f"{label} · 안전하게 읽을 수 없습니다.")
        except ValueError as exc:
            issues.append(f"{label} · {exc}")
    modules = registry() if modules is None else modules
    versions = {}
    results = [run, exp] if run else [exp]
    for tab in tabs:
        for panel in tab["panels"]:
            _bind(panel, modules, results)
            name = panel["module"]
            if name in modules:
                versions[name] = modules[name]["version"]
    if preferred and preferred["default_tab"] not in {t["id"] for t in tabs}:
        issues.append(f"{preferred['default_origin']} · 기본 탭 {preferred['default_tab']} 없음")
        preferred = {}
    return dict(
        schema_version=1, tabs=tabs, versions=versions, sources=sources, issues=issues, **preferred
    )
