"""Offline, project-owned experiment identity reservations shared with the reader."""

import fcntl
import json
import os
import re
import stat
import uuid
from pathlib import Path

from app import contract, safe

NAME = "experiment-reservations.json"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


def initial(project_id: str) -> contract.Record:
    """Return the initial ledger for a newly created, contract-native project."""
    return {"schema_version": 1, "project_id": project_id, "series": "*", "owners": {}}


def _validated(record: contract.Record, project: str) -> contract.Record:
    """Check namespace, unique owners and the reviewed allocation scope."""
    names = record.get("series")
    claims = record.get("owners")
    if (
        record.keys() != initial(project).keys()
        or type(record.get("schema_version")) is not int
        or record["schema_version"] != 1
        or record["project_id"] != project
        or not isinstance(claims, dict)
        or names != "*"
        and (
            not isinstance(names, list)
            or not all(isinstance(s, str) and _ID.fullmatch(s) for s in names)
            or len({s.casefold() for s in names}) != len(names)
        )
    ):
        raise ValueError("프로젝트 실험 예약 원장을 확인하세요.")
    normalized = {}
    seen = set()
    for name, uid in claims.items():
        key = name.casefold()
        if (
            not _ID.fullmatch(name)
            or key in normalized
            or not isinstance(uid, str)
            or (uid and (uid in seen or not re.fullmatch(r"[0-9a-f]{32}", uid)))
        ):
            raise ValueError("예약한 실험 ID와 원본 식별자를 확인하세요.")
        normalized[key] = uid
        seen.add(uid)
    return dict(record, owners=normalized)


def owners(project: Path) -> dict[str, str]:
    """Read immutable owner UIDs once per project. Empty UIDs reserve legacy IDs."""
    try:
        record = contract.read_record(project, NAME)
    except FileNotFoundError:
        return {}
    return _validated(record, project.name)["owners"]


def verify(project: Path, record: contract.Record) -> None:
    """Reject a disconnected or substituted identity before editing a record."""
    key = record["experiment_id"].casefold()
    if owners(project).get(key, "") != record.get("experiment_uid", ""):
        raise ValueError("실험과 예약 원장의 원본 식별자가 다릅니다.")


def _folders(parent: Path, collection: str) -> list[Path]:
    """Enumerate only immediate local children of experiments or runs."""
    with safe.directory(parent) as base:
        device = os.fstat(base).st_dev
        try:
            info = os.stat(collection, dir_fd=base, follow_symlinks=False)
        except FileNotFoundError:
            return []
        if info.st_dev != device or not stat.S_ISDIR(info.st_mode):
            raise ValueError("실험 경로의 링크 또는 장치 경계를 확인하세요.")
    folder = parent / collection
    with safe.directory(folder) as fd:
        if not os.path.samestat(info, os.fstat(fd)):
            raise ValueError("발번 중 실험 경로가 변경됐습니다.")
        paths = []
        with os.scandir(fd) as entries:
            for entry in entries:
                if not contract.visible(entry.name):
                    continue
                if entry.is_symlink() or entry.stat(follow_symlinks=False).st_dev != device:
                    raise ValueError("실험 경로의 링크 또는 장치 경계를 확인하세요.")
                if entry.is_dir(follow_symlinks=False):
                    paths.append(folder / entry.name)
        return paths


def _targets(record: contract.Record, owner: str, project: str) -> set[str]:
    """Mirror graph target scoping for a single experiment or run declaration."""
    targets = set()
    if owner == project:
        targets.update(item.casefold() for item in record.get("parent_experiments", []))
    for rel in record.get("relations", []):
        if rel["target_kind"] not in {"experiment", "run"}:
            continue
        parts = rel["target_id"].casefold().split("/")
        if len(parts) == 1 and rel["target_kind"] == "experiment":
            parts.insert(0, owner)
        if len(parts) > 1 and parts[0] == project and _ID.fullmatch(parts[1]):
            targets.add(parts[1])
    return targets


def _declarations(owner: Path, project: Path, claims: dict[str, str]) -> set[str]:
    """Read only manifests, without opening artifacts or resolving configurations."""
    historical = set()
    for folder in _folders(owner, "experiments"):
        name = folder.name
        if owner == project:
            # A legacy folder can reserve a numeric ID independent of its manifest.
            match = re.match(r"^(.+?-[0-9]+)(?:_|$)", name)
            if match and _ID.fullmatch(match[1]):
                historical.add(match[1].casefold())
        try:
            record = contract.read_record(folder, "experiment.yaml")
        except FileNotFoundError:
            if owner == project:
                # Legacy names may use '_' both inside the ID and before the slug.
                for end in [i for i, char in enumerate(name) if char == "_"] + [len(name)]:
                    if _ID.fullmatch(name[:end]):
                        historical.add(name[:end].casefold())
            continue
        contract.check_schema(record, run=False)
        if owner == project:
            key = record["experiment_id"].casefold()
            if record["project_id"] != project.name or claims.get(key, "") != record.get(
                "experiment_uid", ""
            ):
                raise ValueError("기존 실험과 예약 원장의 소유 관계를 확인하세요.")
            historical.add(key)
        historical.update(_targets(record, owner.name, project.name))
        for run in _folders(folder, "runs"):
            try:
                declaration = contract.read_record(run, "run.yaml")
            except FileNotFoundError:
                continue
            contract.check_schema(declaration, run=True)
            historical.update(_targets(declaration, owner.name, project.name))
    return historical


def _collect(project: Path, claims: dict[str, str]) -> None:
    """Collect local IDs and references, including declarations in sibling projects."""
    from app import lineage

    owners = [project]
    if project.parent.name == "projects":
        with safe.directory(project.parent) as fd, os.scandir(fd) as entries:
            owners.extend(
                project.parent / entry.name
                for entry in entries
                if entry.name != project.name
                and contract.visible(entry.name)
                and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", entry.name)
                and entry.is_dir(follow_symlinks=False)
                and entry.stat(follow_symlinks=False).st_dev == os.fstat(fd).st_dev
            )
    historical = set()
    for owner in owners:
        historical.update(_declarations(owner, project, claims))
        try:
            rows = lineage.read(owner)
        except FileNotFoundError:
            continue
        for row in rows:
            for source in row["sources"]:
                identifier = source["experiment_id"]
                if source.get(
                    "project_id", owner.name
                ).casefold() == project.name and _ID.fullmatch(identifier):
                    historical.add(identifier.casefold())
    for identifier in sorted(historical):
        claims.setdefault(identifier, "")


def _empty_project(project: Path, fd: int) -> bool:
    """Recognize explicit first-use in an isolated empty CLI project only."""
    if set(os.listdir(fd)) - {"experiments"}:
        return False
    if "experiments" in os.listdir(fd):
        with safe.directory(project / "experiments") as experiments:
            if os.listdir(experiments):
                return False
    if project.parent.name == "projects":
        with safe.directory(project.parent) as projects:
            if set(os.listdir(projects)) != {project.name}:
                return False
        with safe.directory(project.parent.parent) as root:
            return set(os.listdir(root)) == {"projects"}
    return True


def _stamp(fd: int) -> os.stat_result | None:
    try:
        info = os.stat(NAME, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
        raise ValueError("사용자 소유의 일반 예약 원장만 갱신할 수 있습니다.")
    return info


def encode(project: str, ledger: contract.Record) -> bytes:
    """Check every byte of an initial or updated reservation ledger."""
    payload = json.dumps(ledger, separators=(",", ":")).encode() + b"\n"
    check = _validated(contract.parse_record(payload, NAME), project)
    if not contract.same_values(check, ledger):
        raise ValueError("예약 원장을 보존할 수 없습니다.")
    return payload


def _store(fd: int, project: str, ledger: contract.Record, previous: os.stat_result | None) -> None:
    """Commit a reservation durably before publishing any experiment folder."""
    payload = encode(project, ledger)
    temp = ".portal-" + uuid.uuid4().hex
    output = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(output, "wb") as stream:
            stream.write(payload)
            if previous:
                os.fchmod(output, previous.st_mode & 0o777)
            stream.flush()
            os.fsync(output)
        if previous is None:
            os.link(temp, NAME, src_dir_fd=fd, dst_dir_fd=fd)
            os.unlink(temp, dir_fd=fd)
        else:
            current = _stamp(fd)
            if (
                not current
                or previous.st_ino != current.st_ino
                or previous.st_ctime_ns != current.st_ctime_ns
                or previous.st_mtime_ns != current.st_mtime_ns
            ):
                raise ValueError("다른 작성자가 예약 원장을 변경했습니다.")
            os.replace(temp, NAME, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def select(project: Path, series: str, *, record: contract.Record | None = None) -> str:
    """Inspect the next ID or reserve the identity of a new declaration.

    Args:
        project: Local project folder, independent of portal installations.
        series: Requested allocation scope. All series share project-wide IDs.
        record: If present, planned declaration with an optional explicit ID.

    Returns:
        The requested or next ID. Only creation also sets the UID on the record.

    Raises:
        ValueError: Identity, history or authorization could not be established.
        OSError: The ledger or other project input was inaccessible.
    """
    with safe.directory(project) as fd:
        fcntl.flock(fd, fcntl.LOCK_SH if record is None else fcntl.LOCK_EX)
        explicit = record.get("experiment_id") if record is not None else None
        previous = _stamp(fd)
        if previous is not None:
            ledger = _validated(contract.read_record(project, NAME), project.name)
        elif explicit and _empty_project(project, fd):
            ledger = initial(project.name)
        else:
            raise ValueError("기존 발번 이력을 확인하고 experiment-reservations.json을 준비하세요.")
        scope = ledger["series"]
        if scope != "*" and (
            series not in scope
            or (
                explicit
                and not re.fullmatch(re.escape(series.casefold()) + r"-[0-9]+", explicit.casefold())
            )
        ):
            raise ValueError("이력을 확인한 시리즈에만 실험 ID를 할당할 수 있습니다.")
        claims = ledger["owners"]
        _collect(project, claims)
        match = re.compile(re.escape(series.casefold()) + r"-([0-9]+)")
        numbers = (int(found[1]) for name in claims if (found := match.fullmatch(name)))
        chosen = explicit or f"{series}-{max(numbers, default=0) + 1:03d}"
        if not _ID.fullmatch(chosen) or chosen.casefold() in claims:
            raise ValueError("예약된 번호이거나 사용 불가능한 실험 ID입니다.")
        if record is not None:
            uid = uuid.uuid4().hex
            record.update(experiment_id=chosen, experiment_uid=uid)
            contract.encode_record(record, "experiment.yaml")
            claims[chosen.casefold()] = uid
            _store(fd, project.name, ledger, previous)
        return chosen
