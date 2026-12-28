"""Bounded metadata polling with debounced, incremental publication."""

import contextlib
import logging
import os
import re
import threading
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path
from typing import Any

from app import adapters, contract, index, safe, settings

Record = dict[str, Any]
Stamp = tuple[int, ...]
METADATA = ("view.yaml", "metrics.json", "config.yaml", "config.yml")


@contextlib.contextmanager
def _child(parent: int, name: str) -> Iterator[int]:
    """Open one plain child on the same volume, never a link or cloud mount."""
    if not contract.visible(name) or "/" in name:
        raise ValueError("Unsafe folder")
    fd = os.open(name, safe.DIRECTORY, dir_fd=parent)
    try:
        if os.fstat(fd).st_dev != os.fstat(parent).st_dev:
            raise ValueError("Different volume")
        yield fd
    finally:
        os.close(fd)


def _folders(fd: int) -> list[str]:
    with os.scandir(fd) as entries:
        return sorted(
            entry.name
            for entry in entries
            if contract.visible(entry.name) and entry.is_dir(follow_symlinks=False)
        )


def _stat(fd: int, name: str) -> Stamp:
    """Inspect metadata only. A missing file and an unsafe link are distinguishable."""
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
    except OSError as error:
        return (error.errno or -1,)


def _assets(parent: int, paths: Iterable[str]) -> tuple[Stamp, ...]:
    """Open a shared parent once for each consecutive group of declared outputs."""
    stamps: list[Stamp] = []
    for directory, group in groupby(paths, key=lambda path: path.rpartition("/")[0]):
        names = tuple(group)
        try:
            with contextlib.ExitStack() as stack:
                fd = parent
                for part in safe.parts(directory) if directory else ():
                    fd = stack.enter_context(_child(fd, part))
                stamps.extend(_stat(fd, path.rpartition("/")[2]) for path in names)
        except (OSError, ValueError):
            stamps.extend(() for _ in names)
    return tuple(stamps)


def _replaced(entry: adapters.Entry, stamps: tuple[Stamp, ...]) -> bool:
    """Reject changed revisions and declarations that became available mid-parse."""
    for before, after in zip(entry.references.values(), stamps, strict=True):
        if before is not None and before != (after if len(after) == 4 else ()):
            return True
    return False


def _fixed(path: Path, names: tuple[str, ...]) -> tuple[Stamp, ...]:
    try:
        with safe.directory(path) as fd:
            return tuple(_stat(fd, name) for name in names)
    except (OSError, ValueError):
        return ()


def _study(fd: int, name: str) -> tuple:
    """Only fixed names and explicit run directories, never generic output trees."""
    try:
        with _child(fd, name) as experiment:
            manifest = _stat(experiment, "experiment.yaml")
            if len(manifest) == 1:
                return (manifest,)
            base = (manifest, *(_stat(experiment, item) for item in METADATA))
            children = []
            with contextlib.suppress(OSError, ValueError), _child(experiment, "runs") as runs:
                for run in _folders(runs):
                    with contextlib.suppress(OSError, ValueError), _child(runs, run) as sub:
                        children.append(
                            (run, tuple(_stat(sub, item) for item in ("run.yaml", *METADATA)))
                        )
            return base, _stat(experiment, "runs"), tuple(children)
    except (OSError, ValueError):
        return ()


@dataclass
class Sample:
    """File metadata is ephemeral and never part of the public catalog."""

    records: dict[str, tuple] = field(default_factory=dict)
    assets: dict[str, tuple[Stamp, ...]] = field(default_factory=dict)
    context: dict[str, tuple] = field(default_factory=dict)

    def dirty(self, previous: "Sample") -> set[str]:
        """Invalidate single studies or descendants of a changed view scope."""
        if self.context.get("") != previous.context.get(""):
            return set(self.records)
        return {
            path
            for path in self.records
            if previous.records.get(path) != self.records[path]
            or previous.assets.get(path) != self.assets.get(path)
        }


def _project(sample: Sample, root: Path, name: str, *, overlay: bool = False) -> None:
    """Visit project and series metadata and immediate experiment folders only."""
    prefix = "projects/" + name
    directory = root / prefix
    views: list[tuple[object, ...]] = [_fixed(directory, ("view.yaml",))]
    for series in adapters.folders(directory / "series"):
        views.append((series, _fixed(directory / "series" / series, ("series.yaml", "view.yaml"))))
    if overlay:
        # This directory contains only operator-provided overrides.
        for item in adapters.folders(directory / "experiments"):
            folder = directory / "experiments" / item
            views.append((item, _fixed(folder, ("view.yaml",))))
            for run in adapters.folders(folder / "runs"):
                views.append((item, run, _fixed(folder / "runs" / run, ("view.yaml",))))
        sample.context["overlay/" + name] = tuple(views)
        return
    sample.context[prefix] = _fixed(
        directory,
        (
            "project.yaml",
            "publications.yaml",
            "experiment-reservations.json",
            "frame.md",
            "planning.yaml",
        ),
    )
    inherited = tuple(views), sample.context.get("overlay/" + name)
    sample.context[prefix + "/views"] = inherited
    with contextlib.suppress(OSError, ValueError), safe.directory(directory / "experiments") as fd:
        for experiment in _folders(fd):
            path = prefix + "/experiments/" + experiment
            sample.records[path] = inherited, _study(fd, experiment)


class Incremental:
    """Single-writer memo of parsed native declarations and resolved views.

    A change to an input reparses only affected records. The lightweight derived
    graph, diagnostic list, storage and JSON snapshot are recomputed as a unit.
    """

    def __init__(self, root: Path, cache: Path):
        self.root = root
        self.cache = cache
        self.scope: Callable[[], tuple[str, ...]] | None = None
        self.latest: Record | None = None
        self.memo: dict[str, adapters.Entry] = {}
        self.sample: Sample | None = None
        self.changed = 0
        self.indexed_at: str | None = None
        self._external: tuple[str, ...] = ()
        self._version: tuple[int, ...] = ()

    def _version_on_disk(self) -> Stamp:
        with contextlib.suppress(OSError):
            info = self.cache.lstat()
            return info.st_ino, info.st_mtime_ns, info.st_size
        return ()

    def _sample(self) -> Sample:
        sample = Sample()
        sample.context[""] = (
            _fixed(settings.PORTAL / "views", ("default.yaml",)),
            _fixed(settings.CONFIG, ("modules.json",)),
        )
        if self.root == settings.ROOT and settings.MODE == "empty":
            return sample
        if self.root == settings.ROOT and settings.PRIVATE:
            sample.context["storage"] = _fixed(settings.CONFIG, ("storage.yaml",))
        if self.root == settings.ROOT and settings.OVERLAYS is not None:
            for name in adapters.folders(settings.OVERLAYS / "projects"):
                _project(sample, settings.OVERLAYS, name, overlay=True)
        names = self.scope() if self.scope else adapters.folders(self.root / "projects")
        if self.scope:
            sample.context["scope"] = names
        for name in names:
            if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) and safe.redact(name) == name:
                _project(sample, self.root, name)
        with safe.directory(self.root) as root_fd:
            for path, entry in self.memo.items():
                if entry.references and (not self.scope or path in sample.records):
                    sample.assets[path] = _assets(
                        root_fd, (str(ref.relative_to(self.root)) for ref in entry.references)
                    )
            if self._external:
                sample.context["adapter"] = _assets(root_fd, self._external)
        return sample

    def _record_assets(self, catalog: Record, memo: dict[str, adapters.Entry]) -> None:
        """A private adapter owns its ledger. Watch only its already indexed assets."""
        self._external = tuple(
            file["path"]
            for e in catalog["experiments"]
            if e["path"] not in memo
            for result in [e, *e["runs"]]
            for file in result["artifacts"]
            if safe.allowed(file["path"])
        )

    def refresh(
        self, *, force: bool = False, settle: Callable[[], bool] | None = None
    ) -> Record | None:
        """Publish a full or incremental catalog only when required.

        Args:
            force: Explicit user refresh, bypassing every memo.
            settle: Optional debounce and cancellation callback, true to proceed.

        Returns:
            Published snapshot or None if unchanged, unstable or cancelled.
        """
        sample = self._sample()
        force = force or self.sample is None or self._version_on_disk() != self._version
        if not force and sample == self.sample:
            return None
        if settle and not settle():
            return None
        with index.writer(self.cache):
            if self._version_on_disk() != self._version:
                force = True
            dirty = (
                set(sample.records) if force or self.sample is None else sample.dirty(self.sample)
            )
            pending: set[str] = set()
            if settle and not force:
                settled = self._sample()
                if (
                    sample.context != settled.context
                    or sample.records.keys() != settled.records.keys()
                ):
                    return None
                pending = settled.dirty(sample)
                if pending:
                    # A continuously written result cannot hold unrelated experiments hostage.
                    dirty -= pending
                    # Context-only edits and removals still need a snapshot.
                    if (
                        not dirty
                        and self.sample is not None
                        and sample.context == self.sample.context
                        and not (self.sample.records.keys() - sample.records.keys())
                    ):
                        return None
            memo = {
                path: entry
                for path, entry in self.memo.items()
                if path in sample.records and path not in dirty
            }
            for path in pending:
                memo.setdefault(path, adapters.Entry(None, [], {}))
            if self.scope:
                catalog = index.build(self.root, memo=memo, selected=sample.context["scope"])
            else:
                catalog = index.build(self.root, memo=memo)
            # Never commit the memo before the on-disk publication succeeds.
            previous = self.memo, self._external
            self.memo = memo
            try:
                if not self.scope:
                    self._record_assets(catalog, memo)
                after = self._sample()
                # New references become visible only after parsing. Existing
                # metadata must remain stable throughout the transaction.
                if (
                    after.records.keys() != sample.records.keys()
                    or any(
                        v != after.records[k] for k, v in sample.records.items() if k not in pending
                    )
                    or {k: v for k, v in sample.context.items() if k != "adapter"}
                    != {k: v for k, v in after.context.items() if k != "adapter"}
                    or any(_replaced(memo[k], after.assets[k]) for k in dirty if k in after.assets)
                    or any(
                        after.assets.get(k) != v
                        for k, v in sample.assets.items()
                        if k not in dirty and k not in pending and k in memo
                    )
                ):
                    self.memo, self._external = previous
                    return None
                for path in pending:
                    after.records[path] = ()  # Force a retry, even after an edit is reverted.
                index.publish(self.cache, catalog)
            except BaseException:
                self.memo, self._external = previous
                raise
            deleted = self.sample.records.keys() - sample.records.keys() if self.sample else set()
            self.changed = len(dirty) + len(deleted)
            self.indexed_at = catalog["indexed_at"]
            self._version = self._version_on_disk()
            self.sample = after
            self.latest = catalog
            return catalog


def _config(directory: Path | None = None) -> tuple[bool, float, float, bool]:
    try:
        data = contract.read_record(directory or settings.CONFIG, "discovery.yaml")
    except FileNotFoundError:
        return True, 5.0, 0.5, True
    enabled, interval, debounce = (
        data.get("enabled", True),
        data.get("interval", 5),
        data.get("debounce", 0.5),
    )
    if (
        data.keys() - {"schema_version", "enabled", "interval", "debounce"}
        or type(data.get("schema_version")) is not int
        or data["schema_version"] != 1
        or type(enabled) is not bool
        or type(interval) not in (int, float)
        or not 1 <= interval <= 3600
        or type(debounce) not in (int, float)
        or not 0 <= debounce <= 30
    ):
        raise ValueError("Invalid discovery configuration")
    return enabled, float(interval), float(debounce), "interval" not in data


class Watcher:
    """One cancellable thread per portal server. No remote or recursive watch."""

    def __init__(self, root: Path, cache: Path):
        self.engine = Incremental(root, cache)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="catalog-discovery", daemon=True)
        self._error = None
        try:
            self.enabled, self.interval, self.debounce, self._adaptive = (
                _config() if root == settings.ROOT else (True, 5.0, 0.5, False)
            )
        except (ValueError, OSError):
            self.enabled, self.interval, self.debounce, self._adaptive = False, 5.0, 0.5, False
            self._error = "discovery.yaml 설정 오류 · 자동 갱신을 중지했습니다."
        self._configuration_error = self._error
        if settings.MODE == "empty" and root == settings.ROOT:
            self.enabled = False
        self._state = "idle" if self.enabled else "disabled"

    def start(self) -> None:
        """Start monitoring. Manual refresh remains available in disabled mode."""
        # Reconcile once from disk before serving, including when polling is disabled.
        # Never seed the memo from a previous snapshot with uncertain dependencies.
        self._refresh(startup=True)
        self._thread.start()

    def stop(self) -> None:
        """Cancel waits without signaling any other process."""
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)

    def request(self) -> None:
        """Coalesce explicit refresh requests."""
        self._wake.set()

    def status(self) -> Record:
        """Expose status codes and sanitized messages only."""
        return dict(
            enabled=self.enabled,
            state=self._state,
            indexed_at=self.engine.indexed_at,
            error=self._error,
            changed=self.engine.changed,
            interval=self.interval,
        )

    def _settle(self) -> bool:
        self._state = "pending"
        if self._stop.wait(self.debounce):
            return False
        self._state = "indexing"
        return True

    def _refresh(self, *, startup: bool = False, forced: bool = False) -> None:
        try:
            snapshot = self.engine.refresh(
                force=startup or forced, settle=None if startup else self._settle
            )
            if snapshot is None and (startup or forced):
                self._state = "pending" if self.enabled else "error"
                self._error = "입력 변경으로 발행 보류 · 쓰기가 끝난 뒤 다시 확인하세요."
                return
            if self._adaptive:
                self.interval = 20.0 if len(self.engine.memo) >= 5000 else 5.0
            self._error = self._configuration_error
            self._state = "idle" if self.enabled else "disabled"
        except Exception as exc:
            self._state = "error"
            self._error = "색인 갱신 실패 · 마지막 정상 색인을 유지합니다."
            logging.warning("event=index_refresh_failed reason=%s", type(exc).__name__)

    def _loop(self) -> None:
        while not self._stop.is_set():
            forced = self._wake.wait(self.interval if self.enabled else None)
            if self._stop.is_set():
                return
            if forced:
                self._wake.clear()
            self._refresh(forced=forced)
