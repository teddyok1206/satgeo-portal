"""Read the SATGEO 1.0 contract without a running server or project imports."""

import argparse
import json
import math
import os
from collections.abc import Hashable
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from app import safe

SCHEMA = Path(__file__).parent.parent / "schemas" / "experiment.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
MAX_BYTES = 512 * 1024
MAX_DEPTH = 32
Record = dict[str, Any]
# None marks an invalid declaration, () an explicitly missing file.
References = dict[Path, tuple[int, ...] | None]


IGNORED = {
    "node_modules",
    "venv",
    "__pycache__",
    "cache",
    "tmp",
    "temp",
    "cloudstorage",
    "mobile documents",
    "volumes",
}


def visible(name: str) -> bool:
    """Do not interpret tool folders, caches or temporary directories as studies."""
    return not name.startswith(".") and name.casefold() not in IGNORED


def _unique(items: list[tuple[str, Any]]) -> dict[Hashable, Any]:
    """Reject ambiguous map keys instead of silently keeping the last value."""
    result: dict[Hashable, Any] = {}
    for key, value in items:
        if not isinstance(key, str) or key in result:
            raise ValueError("문자열 키만 허용하며 키를 중복할 수 없습니다.")
        result[key] = value
    return result


class ContractLoader(yaml.SafeLoader):
    """Limit YAML to one bounded tree with JSON-compatible scalar values."""

    depth = 0
    nodes = 0
    # Keep unquoted ISO dates as strings without changing PyYAML's global rules.
    yaml_implicit_resolvers = {
        ch: [(tag, regex) for tag, regex in tags if not tag.endswith(":timestamp")]
        for ch, tags in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def compose_node(self, parent: Any, index: Any) -> yaml.Node | None:
        event = self.peek_event()
        if event.anchor is not None or event.tag is not None:
            raise ValueError("YAML 앵커, 별칭, 태그는 사용할 수 없습니다.")
        self.depth += 1
        self.nodes += 1
        if self.depth > MAX_DEPTH or self.nodes > 30000:
            raise ValueError("YAML 구조가 너무 큽니다.")
        result = super().compose_node(parent, index)
        self.depth -= 1
        return result

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        return _unique(self.construct_pairs(node, deep))


def _check_values(value: Any, depth: int = 0) -> None:
    """Ensure every value can round-trip through the web client's JSON parser."""
    if depth > MAX_DEPTH:
        raise ValueError("중첩 제한을 초과했습니다.")
    if isinstance(value, dict):
        for key, item in value.items():
            _check_values(key, depth + 1)
            _check_values(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_values(item, depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("유한한 수만 허용합니다.")
    elif isinstance(value, int) and abs(value) >= 2**53:
        raise ValueError("큰 정수는 문자열로 작성하세요.")


def read_record(folder: Path, name: str) -> Record:
    """Read an exact manifest name, suppressing parser excerpts in diagnostics."""
    return parse_record(safe.read_bytes(folder, name, MAX_BYTES), name)


def parse_record(payload: bytes, name: str) -> Record:
    """Apply the same content limits to staged bytes and existing declarations."""
    try:
        if len(payload) > MAX_BYTES:
            raise ValueError("Document too large")
        raw = payload.decode("utf-8-sig")
        if name.endswith(".json"):
            data = json.loads(raw, object_pairs_hook=_unique)
        else:
            data = yaml.load(raw, Loader=ContractLoader)
        if not isinstance(data, dict):
            raise TypeError
        _check_values(data)
        return data
    except (ValueError, TypeError, OverflowError, RecursionError, yaml.YAMLError) as exc:
        raise ValueError(f"{name} 형식 또는 크기를 확인하세요.") from exc


def same_values(left: Any, right: Any) -> bool:
    """Compare JSON-like trees without merging integers, booleans or signed zeros."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            same_values(value, right[key]) for key, value in left.items()
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            same_values(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, float):
        return left.hex() == right.hex()
    return left == right


def encode_record(record: Record, name: str) -> bytes:
    """Reject lossy writes and invalid final documents before staging a change."""
    try:
        text = yaml.safe_dump(record, allow_unicode=True, sort_keys=False)
        # YAML folds literal next-line characters. Force escaped Unicode when needed.
        if "\x85" in text:
            text = yaml.safe_dump(record, allow_unicode=False, sort_keys=False)
        payload = text.encode("utf-8")
    except (yaml.YAMLError, UnicodeError, RecursionError) as exc:
        raise ValueError("선언을 안전하게 직렬화할 수 없습니다.") from exc
    decoded = parse_record(payload, name)
    if not same_values(record, decoded):
        raise ValueError("선언을 다시 읽으면 값 또는 자료형이 바뀝니다.")
    if name in {"experiment.yaml", "run.yaml"}:
        check_schema(decoded, run=name == "run.yaml")
    return payload


def check_schema(record: Record, *, run: bool) -> None:
    """Validate structure and dates, without exposing field values on failure."""
    name = "run.yaml" if run else "experiment.yaml"
    if ("run_id" in record) != run:
        raise ValueError(f"{name}의 run_id 유무를 확인하세요.")
    error = next(VALIDATOR.iter_errors(record), None)
    if error:
        field = error.path[0] if error.path else error.validator
        if not error.path and error.validator == "required":
            field = ", ".join(key for key in error.validator_value if key not in record)
        elif not error.path and error.validator == "anyOf" and run:
            field = "완료 실행에 필요한 지표 또는 결과"
        raise ValueError(f"{name} 규격 오류 ({field})")
    for key in ("created_at", "updated_at"):
        if key in record:
            try:
                datetime.fromisoformat(record[key])
            except ValueError as exc:
                raise ValueError(f"{name}의 {key} 날짜가 잘못됐습니다.") from exc


def _read_result(
    folder: Path,
    *,
    run: bool,
    unavailable: list[str] | None,
    proposed: tuple[Path, Record] | None,
    references: References | None,
) -> Record:
    """Validate the manifest before opening any declared file."""
    record = (
        proposed[1].copy()
        if proposed and proposed[0] == folder
        else read_record(folder, "run.yaml" if run else "experiment.yaml")
    )
    check_schema(record, run=run)
    expanded = record.copy()
    for key, field in (("config_file", "configuration"), ("metrics_file", "metrics")):
        if key in expanded:
            expanded[field] = read_record(folder, expanded.pop(key))
    if "config_file" in record or "metrics_file" in record:
        check_schema(expanded, run=run)
        record.update(expanded)

    seen = set()
    artifact_ids = set()
    available = []
    missing_ids = []
    missing_paths = []
    for artifact in record.get("artifacts", []):
        path = artifact["path"]
        if "artifact_id" in artifact:
            identifier = artifact["artifact_id"].casefold()
            if identifier in artifact_ids:
                raise ValueError("중복 artifact_id입니다.")
            artifact_ids.add(identifier)
        if (
            not safe.allowed(path)
            or any(not visible(part) for part in Path(path).parts[:-1])
            or Path(path).name.casefold()
            in {
                "run.yaml",
                "experiment.yaml",
                "metrics.json",
            }
        ):
            raise ValueError("공개할 수 없는 결과 경로입니다.")
        if path.casefold() in seen:
            raise ValueError("같은 결과가 중복 등록됐습니다.")
        seen.add(path.casefold())
        if references is not None:
            references[folder / path] = None
        try:
            info = safe.file_info(folder, path)
            if references is not None:
                references[folder / path] = (
                    info.st_ino,
                    info.st_size,
                    info.st_mtime_ns,
                    info.st_ctime_ns,
                )
            size = info.st_size
        except FileNotFoundError:
            if references is not None:
                references[folder / path] = ()
            if unavailable is None:
                raise
            unavailable.append(path)
            missing_paths.append(path)
            if "artifact_id" in artifact:
                missing_ids.append(artifact["artifact_id"])
            continue
        if not size:
            raise ValueError("빈 파일은 결과로 등록할 수 없습니다.")
        available.append(artifact)
    # Derived diagnostics must not come from producer-supplied extension fields.
    record.pop("missing_artifact_ids", None)
    record.pop("missing_artifact_paths", None)
    if missing_paths:
        record["missing_artifact_paths"] = missing_paths
    if missing_ids:
        record["missing_artifact_ids"] = missing_ids
    if len(available) != len(seen):
        record["artifacts"] = available
        if record["status"] == "completed":
            record["status"] = "partial"
    return record


def _runs(
    folder: Path,
    experiment: Record,
    unavailable: list[str] | None,
    proposed: tuple[Path, Record] | None,
    references: References | None,
    invalid_runs: list[str] | None,
) -> list[Record]:
    """Collect explicit run IDs without interpreting arbitrary output folders."""
    root = folder / "runs"
    try:
        with safe.directory(root) as fd:
            names = []
            with os.scandir(fd) as entries:
                for entry in entries:
                    if not visible(entry.name):
                        continue
                    if entry.is_symlink():
                        raise ValueError("실행 폴더 링크는 허용하지 않습니다.")
                    if entry.is_dir(follow_symlinks=False):
                        names.append(entry.name)
            names.sort()
    except FileNotFoundError:
        return []
    if len(set(name.casefold() for name in names)) != len(names):
        raise ValueError("중복된 실행 ID입니다.")
    results = []
    for name in names:
        try:
            run = _read_result(
                root / name,
                run=True,
                unavailable=unavailable,
                proposed=proposed,
                references=references,
            )
            if run["run_id"] != name:
                raise ValueError("실행 ID가 폴더 이름과 다릅니다.")
            for key in ("project_id", "series_id", "experiment_id"):
                if key in run and run[key] != experiment[key]:
                    raise ValueError(f"실행의 {key}가 상위 실험과 다릅니다.")
            results.append(run)
        except (ValueError, OSError):
            if invalid_runs is None:
                raise
            invalid_runs.append(name)
    return results


def load_experiment(
    folder: Path,
    *,
    unavailable: list[str] | None = None,
    proposed: tuple[Path, Record] | None = None,
    references: References | None = None,
    invalid_runs: list[str] | None = None,
) -> Record:
    """Load a portable experiment with its attached configuration and results.

    Args:
        folder: Directory containing experiment.yaml, with no symlink ancestors.
        unavailable: Optional index diagnostic sink. CLI validation remains strict.
        proposed: Replacement declaration to validate without publishing it.
        references: Optional declared file revisions for incremental discovery.
        invalid_runs: Optional index diagnostic sink to isolate incomplete runs.

    Returns:
        Validated experiment data with a runs list. Artifact paths are relative
        to the declaring manifest. The caller must filter private fields for HTTP.

    Raises:
        ValueError: A declaration, attached file, or run is invalid or inaccessible.
    """
    folder = folder.absolute()
    try:
        data = _read_result(
            folder, run=False, unavailable=unavailable, proposed=proposed, references=references
        )
        if folder.parent.name == "experiments" and folder.parent.parent.name != data["project_id"]:
            raise ValueError("경로의 프로젝트와 project_id가 다릅니다.")
        if data["experiment_id"] in data.get("parent_experiments", []):
            raise ValueError("자기 자신을 부모 실험으로 지정할 수 없습니다.")
        data["runs"] = _runs(folder, data, unavailable, proposed, references, invalid_runs)
        if (unavailable or invalid_runs) and data["status"] == "completed":
            data["status"] = "partial"
        for result in [*data["runs"], data]:
            if result["status"] != "completed":
                continue
            if result.get("metrics") or result.get("artifacts"):
                continue
            if not any(item["status"] == "completed" for item in result.get("runs", [])):
                raise ValueError("완료한 실험 또는 실행에는 지표나 결과가 필요합니다.")
        return data
    except OSError as exc:
        raise ValueError("선언 파일 또는 결과 경로를 안전하게 열 수 없습니다.") from exc


def add_commands(subparsers: argparse._SubParsersAction) -> None:
    """Register offline producer commands only when the CLI is used."""
    from app import producer, workflow

    producer.add_commands(subparsers)
    workflow.add_commands(subparsers)
