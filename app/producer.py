"""Offline SATGEO producer commands and exclusive directory publication."""

import argparse
import contextlib
import ctypes
import fcntl
import os
import re
import sys
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from app import contract, reservations, safe


def _rename_exclusive(parent: int, stage: str, target: str) -> None:
    """Publish a directory atomically, including against non-cooperating writers."""
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, flag = libc.renameatx_np, 0x00000004  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        rename, flag = libc.renameat2, 1  # RENAME_NOREPLACE
    else:
        raise ValueError("배타적 디렉터리 게시를 지원하지 않는 플랫폼입니다.")
    if rename(parent, os.fsencode(stage), parent, os.fsencode(target), flag):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _publish(
    parent: int, target: str, name: str, record: contract.Record, *, guides: bool = False
) -> None:
    """Publish validated bytes without exposing a partially initialized folder."""
    files = {name: contract.encode_record(record, name)}
    if name == "project.yaml":
        files["frame.md"] = b""
        if guides:
            files["README.md"] = (
                f"# {record['title']}\n\n"
                "## 연구 계획\n\n계획 중 · 연구 목표와 개발 환경은 미정입니다.\n\n"
                "## 논문 초안\n\n[frame.md](frame.md)에 확인된 내용을 기록합니다.\n\n"
                "## 다음 단계\n\n연구 범위와 입력 자료를 확인한 뒤 실험 계획을 작성합니다.\n"
            ).encode()
            files["AGENTS.md"] = (
                "# 연구 작업 지침\n\n"
                "- 상위 지침과 연구 원본을 보존하고 미확인 목표·수치·결과를 만들지 않는다.\n"
                "- 코드와 입력 자료, 결과를 구분하고 입력 출처·버전·환경·조건을 기록한다.\n"
                "- 작업 전 frame.md를 읽고 연구가 진전되면 Abstract, Introduction, Method 중 관련 절을 갱신한다.\n"
                "- 기존 절 번호·도식·부록·인용을 보존하고 방법 변경 시 원장과 도식의 일치 여부를 확인한다.\n"
                "- 계획과 수행을 구분한다. 수치와 인용에 근거를 연결하고 미확인 내용은 비워 둔다.\n"
                "- 원고는 수정 직전에 다시 읽는다. 동시 편집을 덮어쓰거나 미공개 원고를 외부에 게시하지 않는다.\n"
                "- 논문은 literature/, 제품 문서는 datasheets/에 받고 출처·확인일·경로를 planning.yaml에 적는다. 절차는 포털 원칙의 자료실 절을 따른다.\n"
                "- Producer CLI로만 발번한다. 예약 원장을 직접 편집하거나 초기화하지 않는다.\n"
                "- experiment.yaml과 runs/<id>/run.yaml에 실패와 중단을 포함한 실행을 기록한다.\n"
                "- 지표의 단위·평가 조건과 산출물 ID·상대 경로를 등록하고 완료 전 검증한다.\n"
            ).encode()
        ledger = reservations.initial(record["project_id"])
        files[reservations.NAME] = reservations.encode(record["project_id"], ledger)
    stage = ".portal-" + uuid.uuid4().hex
    os.mkdir(stage, mode=0o700, dir_fd=parent)
    fd = os.open(stage, safe.DIRECTORY, dir_fd=parent)
    created = []
    try:
        for filename, payload in files.items():
            file_fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
            created.append(filename)
            with os.fdopen(file_fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        _rename_exclusive(parent, stage, target)
    except BaseException:
        for filename in created:
            os.unlink(filename, dir_fd=fd)
        os.rmdir(stage, dir_fd=parent)
        raise
    finally:
        os.close(fd)


@contextlib.contextmanager
def _locked_parent(path: Path, *, expected: tuple[int, int] | None = None) -> Iterator[int]:
    """Serialize ID checks with publication, leaving no lock file in the project."""
    with safe.directory(path.parent) as root:
        if expected is None:
            with contextlib.suppress(FileExistsError):
                os.mkdir(path.name, dir_fd=root)
        parent = os.open(path.name, safe.DIRECTORY, dir_fd=root)
        try:
            info = os.fstat(parent)
            if expected is not None and expected != (info.st_dev, info.st_ino):
                raise ValueError("프로젝트 상위 경로가 교체됐습니다.")
            fcntl.flock(parent, fcntl.LOCK_EX)
            yield parent
        finally:
            os.close(parent)


def _check_id(fd: int, path: Path, identifier: str, *, validating: bool = False) -> None:
    """Reserve IDs in both declared experiments and legacy ID_slug folders."""
    key = identifier.casefold()
    with os.scandir(fd) as entries:
        for entry in entries:
            if not contract.visible(entry.name) or not entry.is_dir(follow_symlinks=False):
                continue
            if validating and entry.name == path.name:
                continue
            other = entry.name.casefold()
            if other == key or other.startswith(key + "_"):
                raise ValueError("기존 실험 폴더에서 사용하는 ID입니다.")
            try:
                record = contract.read_record(path.parent / entry.name, "experiment.yaml")
            except FileNotFoundError:
                continue
            except (ValueError, OSError):
                if validating:
                    continue
                raise ValueError("다른 선언이 손상되어 ID 예약을 확인할 수 없습니다.") from None
            if str(record.get("experiment_id", "")).casefold() == key:
                raise ValueError("프로젝트에서 이미 사용하는 실험 ID입니다.")


def _validate(path: Path) -> None:
    """Check the entire experiment, even if an individual run was requested."""
    if path.name in {"experiment.yaml", "run.yaml"}:
        name = path.name
        path = path.parent
        if (name == "run.yaml") != (path.parent.name == "runs"):
            raise ValueError("선언 파일의 위치를 확인하세요.")
        safe.file_info(path, name)
    requested = None
    if path.parent.name == "runs":
        requested = path.name
        path = path.parent.parent
    data = contract.load_experiment(path)
    if requested and requested not in {run["run_id"] for run in data["runs"]}:
        raise ValueError("지정한 실행 ID가 없습니다.")
    if path.parent.name == "experiments":
        reservations.verify(path.parent.parent, data)
        with safe.directory(path.parent) as fd:
            _check_id(fd, path, data["experiment_id"], validating=True)
    print(f"OK  {data['project_id']}/{data['experiment_id']}  ·  runs {len(data['runs'])}")


def _create(path: Path, args: argparse.Namespace) -> None:
    """Create only planned manifests in a caller-specified new destination."""
    run = args.operation == "init-run"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,200}", path.name):
        raise ValueError("새 폴더명은 영문, 숫자, 하이픈과 밑줄을 사용하세요.")
    if not contract.visible(path.name) or safe.redact(path.name) != path.name:
        raise ValueError("사용할 수 없는 폴더 이름입니다.")
    record: contract.Record = {"schema_version": "1.0"}
    if run:
        experiment = path.parent.parent
        if args.run_id is not None and args.run_id != path.name:
            raise ValueError("run_id와 대상 폴더명이 다릅니다.")
        data = contract.load_experiment(experiment)
        reservations.verify(experiment.parent.parent, data)
        if data["status"] == "archived":
            raise ValueError("보관한 실험에는 실행을 추가할 수 없습니다.")
        record.update(experiment_id=data["experiment_id"], run_id=path.name)
    else:
        if (
            path.parent.name != "experiments"
            or path.parent.parent.name != args.project_id
            or not contract.visible(args.project_id)
            or safe.redact(args.project_id) != args.project_id
            or safe.redact(args.series_id) != args.series_id
        ):
            raise ValueError("대상은 <project_id>/experiments/<folder>여야 합니다.")
        record.update(
            project_id=args.project_id,
            series_id=args.series_id,
            experiment_id=args.experiment_id,
            title=args.title,
        )
    record.update(status="planned", created_at=datetime.now(UTC).isoformat(timespec="seconds"))
    contract.check_schema(record, run=run)
    if not run:
        with contextlib.suppress(FileNotFoundError), safe.directory(path.parent) as parent:
            _check_id(parent, path, args.experiment_id)
            if any(name.casefold() == path.name.casefold() for name in os.listdir(parent)):
                raise ValueError("이미 사용 중인 폴더명입니다.")
        reservations.select(path.parent.parent, args.series_id, record=record)
    with _locked_parent(path.parent) as fd:
        if any(name.casefold() == path.name.casefold() for name in os.listdir(fd)):
            raise ValueError("이미 사용 중인 폴더명입니다.")
        name = "run.yaml" if run else "experiment.yaml"
        _publish(fd, path.name, name, record)
    print(f"생성 완료  {path.name}/{name}  ·  planned")


def _execute(args: argparse.Namespace) -> int:
    """Run a producer action without printing file contents on failure."""
    try:
        path = args.path.absolute()
        if any(
            part.casefold() in {"volumes", "cloudstorage", "mobile documents"}
            for part in path.parts
        ):
            raise ValueError("로컬 연구 경로를 사용하세요.")
        if args.operation == "validate":
            _validate(path)
        elif args.operation == "init-run":
            if path.parent.name != "runs" or path.parent.parent.parent.name != "experiments":
                raise ValueError("실행 경로는 실험 폴더 아래 runs/<run_id>를 지정하세요.")
            with safe.directory(path.parent.parent) as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                _create(path, args)
        else:
            _create(path, args)
        return 0
    except FileExistsError:
        print("대상 경로가 이미 존재합니다.", file=sys.stderr)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except OSError as exc:
        print(f"경로 또는 접근 권한을 확인하세요. (errno {exc.errno})", file=sys.stderr)
    return 2


def add_commands(subparsers: argparse._SubParsersAction) -> None:
    """Attach offline commands to the portal's argument parser."""
    for operation, help_text in (
        ("init-experiment", "새 실험의 experiment.yaml 생성"),
        ("init-run", "새 실행의 run.yaml 생성"),
        ("validate", "실험과 모든 실행 검증"),
    ):
        parser = subparsers.add_parser(operation, help=help_text)
        parser.add_argument("path", type=Path)
        parser.set_defaults(operation=operation, func=_execute)
        if operation == "init-experiment":
            for flag in ("project-id", "series-id", "experiment-id", "title"):
                parser.add_argument("--" + flag, required=True)
        if operation == "init-run":
            parser.add_argument("--run-id", help="폴더명과 일치해야 하는 실행 ID")
