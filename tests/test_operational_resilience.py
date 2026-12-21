"""Adverse timing and partial service failures for local daily operation."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI

from app import control, management, operations


def driver(root: Path) -> operations.Operations:
    (root / "supervision").mkdir(mode=0o700)
    item = dict(
        id="lab", type="web", host="127.0.0.1", port=19992, observation="process", capabilities=[]
    )
    return operations.Operations(
        root,
        root,
        dict(services=[item]),
        {"lab": dict(port=19992, entry="live/sample.py", files={})},
    )


def test_wall_clock_jump(tmp_path: Path) -> None:
    """A Mac may sleep without advancing the uptime clock."""

    async def run():
        live = driver(tmp_path.resolve())
        with patch.object(
            live, "_probe", new=AsyncMock(return_value={"status": "stopped"})
        ) as query:
            with patch("app.monitor.time.time", return_value=1_000):
                await live.snapshot()
                await live.snapshot()
                assert query.await_count == 1
            with patch("app.monitor.time.time", return_value=1_600):
                await live.snapshot()
                assert query.await_count == 2
            with patch("app.monitor.time.time", return_value=900):
                await live.snapshot()
                assert query.await_count == 3

    asyncio.run(run())


def test_old_background_poll_cannot_authorize_start(tmp_path: Path) -> None:
    """A poll started before the operator request may refer to a previous generation."""

    async def run():
        live = driver(tmp_path.resolve())
        entered = asyncio.Event()
        release = asyncio.Event()
        count = 0

        async def probe(service):
            nonlocal count
            count += 1
            if count == 1:
                entered.set()
                await release.wait()
                return {
                    "status": "stopped",
                    "management": {"actions": ["start"], "generation": "old"},
                }
            return {"status": "unknown", "management": {"actions": []}}

        with (
            patch.object(live, "_probe", side_effect=probe),
            patch.object(live, "_invoke", return_value={"status": "running"}) as invoke,
            patch.object(live, "enabled", return_value=True),
        ):
            old = asyncio.create_task(live.snapshot())
            await entered.wait()
            cmd = asyncio.create_task(live.operate("lab", "start", "old"))
            await asyncio.sleep(0)
            release.set()
            await old
            with pytest.raises(management.Denied):
                await cmd
            invoke.assert_not_called()

    asyncio.run(run())


def test_can_disable_automatic_when_identity_unavailable(tmp_path: Path) -> None:
    """Revoking startup remains possible when starting or stopping is unsafe."""

    async def run():
        live = driver(tmp_path.resolve())
        app = FastAPI()
        live.mount(app)
        key = management.issue_key(live.folder, live.root)
        management.save(
            live.folder, "lab.automatic.json", {"enabled": True, "policy": live._receipt("lab")}
        )
        headers = {
            "origin": control.ORIGIN,
            "sec-fetch-site": "same-origin",
            "x-portal-control": key,
            "x-portal-generation": "",
        }
        url = "/api/control/lab/"
        with patch.object(live, "_invoke", side_effect=management.Denied("offline")) as invoke:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=control.ORIGIN
            ) as client:
                state = await live.recheck("lab")
                assert state["status"] == "unknown" and state["management"]["automatic"]
                assert not state["management"]["actions"]
                assert (await client.post(url + "disable")).status_code == 403
                for op in ("enable", "stop", "start", "restart"):
                    assert (await client.post(url + op, headers=headers)).status_code == 409
                assert live.enabled("lab")
                assert (await client.post(url + "disable", headers=headers)).is_success
                assert not live.enabled("lab")
                assert all(call.args[1] == "status" for call in invoke.call_args_list)

    asyncio.run(run())


def test_bad_operational_history_is_not_published(tmp_path: Path) -> None:
    live = driver(tmp_path.resolve())
    live._note("lab", "STARTING")
    valid = live._history("lab")
    management.save(
        live.folder,
        "lab.events.json",
        dict(events=[None, {"event": "extra", "at": "date", "detail": "private"}, *valid]),
    )
    assert live._history("lab") == valid


def test_periodic_observations_discard_extra_fields_and_invalid_times() -> None:
    data = dict(
        phase="idle",
        at="2026-05-01T00:00:00+02:00",
        interval_seconds=30,
        outcome="ok",
        overdue=False,
    )
    expected = dict(data, at="2026-04-30T22:00:00+00:00")
    assert operations.cycle_summary(dict(data, other="internal")) == expected
    for invalid in (
        dict(interval_seconds=True),
        dict(phase="bad"),
        dict(at="missing"),
        dict(overdue=1),
        dict(at="2025-01-01"),
    ):
        assert operations.cycle_summary({**data, **invalid}) is None


@pytest.mark.parametrize(
    "flag,expected", [(None, False), ("true", False), (1, False), (True, True)]
)
def test_only_explicit_local_window_permission_is_forwarded(
    tmp_path: Path, flag: object, expected: bool
) -> None:
    entry = dict(
        id="lab",
        type="web",
        host="127.0.0.1",
        port=19992,
        observation="process",
        capabilities=[],
        allow_popups=True,
    )
    operations.Operations(
        tmp_path, tmp_path, {"services": [entry]}, {"lab": dict(port=19992, allow_popups=flag)}
    )
    assert entry["allow_popups"] is expected


def test_previous_timeout_does_not_spawn_unbounded_commands(tmp_path: Path) -> None:
    live = driver(tmp_path.resolve())
    from unittest.mock import Mock

    live._draining[("lab", True)] = Mock(poll=Mock(return_value=None))
    with pytest.raises(management.Denied, match="이전 실행기"):
        live._invoke("lab", "status")


def test_pid_birth_survives_macos_clock_adjustment(tmp_path: Path) -> None:
    """Wall-clock adjustment must not change the identity stored in a PID receipt."""
    import os
    import sys

    import psutil

    from app import monitor

    if sys.platform != "darwin" or psutil.__version__ != "7.2.2":
        pytest.skip("Specific to the Darwin process timestamp implementation")

    process = psutil.Process()
    pid_path = tmp_path.resolve() / "observer.pid"
    pid_path.write_text(str(process.pid))
    birth = process._ident[1]
    os.utime(pid_path, (birth + 0.1, birth + 0.1))
    service = {
        "identity": {
            "pid_file": pid_path.name,
            "executable": Path(process.exe()).name,
            "argument": "observer.py",
        },
        "cwd": process.cwd(),
        "capabilities": [],
    }
    with (
        patch("psutil._psosx.INIT_BOOT_TIME", psutil.boot_time() + 2),
        patch.object(monitor, "_matches_entry", return_value=True),
    ):
        assert psutil.Process().create_time() > pid_path.stat().st_mtime
        sample = monitor._identify(pid_path.parent, service)
        assert sample and sample.created == birth and sample.pid == process.pid
        os.utime(pid_path, (birth - 1, birth - 1))
        with pytest.raises(monitor._Unverified, match="PID"):
            monitor._identify(pid_path.parent, service)
