"""Offline project and lifecycle commands for contract-native producers."""

import argparse
import fcntl
import os
import re
import stat
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import yaml

from app import contract, producer, safe

STATES = contract.VALIDATOR.schema["properties"]["status"]["enum"]
KINDS = contract.VALIDATOR.schema["$defs"]["artifact"]["properties"]["kind"]["enum"]
PROJECT = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SERIES = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,110}")


def _time() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _project_id(path: Path) -> str:
    if (
        path.parent.name != "projects"
        or not PROJECT.fullmatch(path.name)
        or not contract.visible(path.name)
        or len(path.name) > 96
        or safe.redact(path.name) != path.name
    ):
        raise ValueError("projects/<project_id> 경로를 확인하세요.")
    return path.name


def _init(path: Path, title: str, series: bool) -> str:
    """Create a fresh project or series folder with one minimal identity declaration."""
    if not title.strip() or len(title) > 512 or safe.redact(title) != title:
        raise ValueError("표시 제목을 확인하세요.")
    if series and (
        path.parent.name != "series"
        or not SERIES.fullmatch(path.name)
        or not contract.visible(path.name)
        or safe.redact(path.name) != path.name
    ):
        raise ValueError("series/<series_id> 경로를 확인하세요.")
    project = _project_id(path.parent.parent if series else path)
    data: contract.Record = dict(schema_version=1, project_id=project, title=title)
    if series:
        data["series_id"] = path.name
    with producer._locked_parent(path.parent) as fd:
        if any(name.casefold() == path.name.casefold() for name in os.listdir(fd)):
            raise ValueError("이미 존재하는 ID입니다.")
        producer._publish(fd, path.name, "series.yaml" if series else "project.yaml", data)
    return path.name


def _candidate(fd: int, folder: Path, series: str) -> str:
    """Respect both declared identifiers and legacy ID_description names."""
    match = re.compile(re.escape(series) + r"-([0-9]+)(?:_|$)", re.I)
    highest = 0
    with os.scandir(fd) as entries:
        for entry in entries:
            if not contract.visible(entry.name):
                continue
            names = [entry.name]
            if entry.is_dir(follow_symlinks=False):
                try:
                    data = contract.read_record(folder / entry.name, "experiment.yaml")
                except FileNotFoundError:
                    pass
                else:
                    names.append(str(data.get("experiment_id", "")))
            for name in names:
                if result := match.match(name):
                    highest = max(highest, int(result[1]))
    return f"{series}-{highest + 1:03d}"


def _allocate(project: Path, args: argparse.Namespace) -> str:
    """Allocate and publish under one directory lock. next-id never reserves."""
    identifier = _project_id(project)
    series = args.series_id
    if (
        not SERIES.fullmatch(series)
        or not contract.visible(series)
        or safe.redact(series) != series
    ):
        raise ValueError("시리즈 ID 오류")
    folder = project / "experiments"
    if args.operation == "next-id":
        with safe.directory(project):
            try:
                with safe.directory(folder) as fd:
                    fcntl.flock(fd, fcntl.LOCK_SH)
                    return _candidate(fd, folder, series)
            except FileNotFoundError:
                return f"{series}-001"
    if (
        not PROJECT.fullmatch(args.slug)
        or len(args.slug) > 64
        or safe.redact(args.slug) != args.slug
    ):
        raise ValueError("설명은 64자 이내의 kebab-case를 사용하세요.")
    with producer._locked_parent(folder) as fd:
        reserved = _candidate(fd, folder, series)
        data = dict(
            schema_version="1.0",
            experiment_id=reserved,
            project_id=identifier,
            series_id=series,
            title=args.title,
            created_at=_time(),
            status="planned",
        )
        contract.check_schema(data, run=False)
        target = reserved + "_" + args.slug
        producer._publish(fd, target, "experiment.yaml", data)
    return target


def _revision(fd: int, name: str) -> tuple[int, int, int, int]:
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
        raise ValueError("사용자 소유의 단일 일반 파일만 갱신할 수 있습니다.")
    return info.st_ino, info.st_mtime_ns, info.st_ctime_ns, stat.S_IMODE(info.st_mode)


def _update(data: contract.Record, args: argparse.Namespace) -> None:
    """Apply only the named change to an editable declaration."""
    action = args.operation
    if data["status"] in {"completed", "failed", "cancelled", "archived"}:
        if data["status"] == "archived" or action != "set-status" or args.status != "archived":
            raise ValueError("확정된 기록입니다. 재실행에는 새 실행 ID를 사용하세요.")
    if action == "set-status" and args.status == "archived":
        data["archived_status"] = data["status"]
    if action == "add-artifact":
        artifact = {"path": args.relative}
        for key in ("kind", "title", "artifact_id"):
            if value := getattr(args, key):
                artifact[key] = value
        if safe.clean(artifact) != artifact:
            raise ValueError("결과 설명 또는 ID를 확인하세요.")
        data.setdefault("artifacts", []).append(artifact)
    elif action == "add-dataset":
        if safe.redact(args.identifier) != args.identifier:
            raise ValueError("입력 데이터 ID를 확인하세요.")
        data.setdefault("datasets", []).append(args.identifier)
    elif action == "attach-files":
        if not args.config and not args.metrics:
            raise ValueError("--config 또는 --metrics가 필요합니다.")
        for selected, field, name in (
            (args.config, "config_file", "config.yaml"),
            (args.metrics, "metrics_file", "metrics.json"),
        ):
            if selected:
                if field in data:
                    raise ValueError("이미 등록된 참조입니다.")
                data[field] = name
    elif action == "set-status":
        if args.expected and args.expected != data["status"]:
            raise ValueError("기록의 현재 상태가 예상과 다릅니다.")
        data["status"] = args.status
    data["updated_at"] = _time()


def _edit(folder: Path, args: argparse.Namespace) -> str:
    """Check the proposed full experiment under lock before atomic replacement."""
    run = folder.parent.name == "runs"
    experiment = folder.parent.parent if run else folder
    if experiment.parent.name != "experiments":
        raise ValueError("실험 또는 실행 디렉터리를 지정하세요.")
    name = "run.yaml" if run else "experiment.yaml"
    with safe.directory(experiment) as lock, safe.directory(folder) as fd:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if run and contract.read_record(experiment, "experiment.yaml").get("status") == "archived":
            raise ValueError("보관한 실험의 실행은 변경할 수 없습니다.")
        revision = _revision(fd, name)
        data = contract.read_record(folder, name)
        contract.check_schema(data, run=run)
        _update(data, args)
        result = contract.load_experiment(experiment, proposed=(folder, data))
        if run and folder.name not in {r["run_id"] for r in result["runs"]}:
            raise ValueError("실행 ID를 확인하세요.")
        # Serialize only after validating all references, including sibling runs.
        text = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
        if len(text.encode()) > contract.MAX_BYTES:
            raise ValueError("선언 파일 크기를 확인하세요.")
        temporary = ".portal-" + uuid.uuid4().hex
        output = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(output, "w", encoding="utf-8") as stream:
                stream.write(text)
                os.fchmod(output, revision[-1] & 0o777)
                stream.flush()
                os.fsync(output)
            if _revision(fd, name) != revision:
                raise ValueError("다른 작성자가 선언을 변경했습니다.")
            os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            os.unlink(temporary, dir_fd=fd)
            raise
    return f"{data['experiment_id']} {data.get('run_id', '')} · {data['status']}"


def _execute(args: argparse.Namespace) -> int:
    """Fail quietly on invalid paths without revealing their contents."""
    try:
        path = args.path.absolute()
        if any(
            part.casefold() in {"volumes", "cloudstorage", "mobile documents"}
            for part in path.parts
        ):
            raise ValueError("로컬 연구 경로를 사용하세요.")
        if args.operation in {"init-project", "init-series"}:
            answer = _init(path, args.title, args.operation == "init-series")
        elif args.operation in {"next-id", "allocate-experiment"}:
            answer = _allocate(path, args)
        else:
            answer = _edit(path, args)
        print(answer)
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except OSError as exc:
        print(f"경로 또는 권한 확인 필요 (errno {exc.errno})", file=sys.stderr)
    return 2


def add_commands(commands: argparse._SubParsersAction) -> None:
    """Expose typed producer actions without a general-purpose patch interface."""
    for name, label in (
        ("init-project", "새 프로젝트 만들기"),
        ("init-series", "새 시리즈 만들기"),
        ("next-id", "다음 번호 조회 · 예약하지 않음"),
        ("allocate-experiment", "다음 번호로 실험 생성"),
        ("set-status", "실험 또는 실행 상태 변경"),
        ("add-artifact", "결과 파일 등록"),
        ("add-dataset", "입력 데이터 ID 등록"),
        ("attach-files", "표준 설정 또는 지표 파일 등록"),
    ):
        parser = commands.add_parser(name, help=label)
        parser.set_defaults(operation=name, func=_execute)
        parser.add_argument("path", type=Path)
        if name in {"init-project", "init-series", "allocate-experiment"}:
            parser.add_argument("--title", required=True)
        if name in {"next-id", "allocate-experiment"}:
            parser.add_argument("--series-id", required=True)
        if name == "allocate-experiment":
            parser.add_argument("--slug", required=True)
        if name == "set-status":
            parser.add_argument("status", choices=STATES)
            parser.add_argument("--expected", choices=STATES)
        if name == "add-dataset":
            parser.add_argument("identifier")
        if name == "add-artifact":
            parser.add_argument("relative")
            parser.add_argument("--kind", choices=KINDS)
            parser.add_argument("--title")
            parser.add_argument("--artifact-id")
        if name == "attach-files":
            parser.add_argument("--config", action="store_true")
            parser.add_argument("--metrics", action="store_true")
