"""Regression checks for opt-in supervision using isolated synthetic registries."""

import asyncio
import json
import os
import plistlib
import sys
import time
from pathlib import Path

import httpx
import psutil
import pytest

from app import api, control, management, registry
from app.management import Denied
from app.supervisor import Detached
from scripts.managed_check import SID, prepare, smoke


@pytest.fixture
def manager(tmp_path: Path) -> Detached:
    root = tmp_path.resolve() / "fixture"
    prepare(root)
    local = root / ".local"
    return Detached(root, registry.load(local / "config/services")["services"][0], local)


def modify(manager: Detached, **changes: object) -> None:
    path = manager.local / "config/management" / (SID + ".json")
    data = json.loads(path.read_text())
    data.update(changes)
    path.write_text(json.dumps(data))


def test_untrusted_and_disabled(manager: Detached) -> None:
    management.POLICY.check_schema(management.POLICY.schema)
    state = {"status": "stopped"}
    assert manager.describe(state) == state
    modify(manager, management_enabled=False)
    with pytest.raises(management.Disabled):
        manager.approve()
    assert not (manager.folder / manager.approval).exists()
    with pytest.raises(FileNotFoundError):
        manager.perform("start")


@pytest.mark.parametrize(
    "patch",
    [
        {"management_enabled": 1},
        {"service_id": "other"},
        {"executable": "/bin/sh"},
        {"arguments": ["-c", "false"]},
        {"arguments": ["../server.py"]},
        {"arguments": ["server.py", ";"]},
        {"arguments": ["server.py", "--host", "0.0.0.0"]},
        {"arguments": ["server.py", "--port=80"]},
        {"arguments": ["server.py", "--password=hypothetical"]},
        {"environment_variable_references": ["PYTHONPATH"]},
        {"environment": {"HOME": "bad"}},
        {"start_policy": "always_on"},
        {"restart_policy": "always"},
        {"start_policy": "run_once"},
        {"stop_policy": "kill"},
        {"permissions": ["start"]},
        {"shutdown_seconds": 0},
    ],
)
def test_unsafe_launch_descriptions(manager: Detached, patch: dict) -> None:
    modify(manager, **patch)
    with pytest.raises((ValueError, Denied, OSError)):
        manager.approve()


@pytest.mark.parametrize("target", ["script", "policy", "registry", "root"])
def test_trust_pins_all_inputs(manager: Detached, target: str) -> None:
    manager.approve()
    assert manager.describe({"status": "stopped"})["management"]["actions"] == ["start"]
    if target == "script":
        (manager.root / manager.service["cwd"] / "server.py").write_text("# changed")
    elif target == "policy":
        modify(manager, start_policy="on_demand")
    elif target == "root":
        manager.root = manager.local
    else:
        file = manager.local / "config/services" / (SID + ".yaml")
        file.write_text(file.read_text().replace("interval: 30", "interval: 20"))
    with pytest.raises((Denied, OSError)):
        manager.perform("start")
    assert not (manager.folder / manager.receipt).exists()


def test_synthetic_package(manager: Detached, monkeypatch: pytest.MonkeyPatch) -> None:
    # Only inspect the invocation. The fixture package must never be imported.
    identity = manager.service["identity"]
    identity.update(argument="fixture_package", entry_type="module")
    module = manager.root / manager.service["cwd"] / "src/fixture_package"
    module.mkdir(parents=True)
    for path in ("__init__.py", "__main__.py"):
        (module / path).write_text("raise RuntimeError")
    modify(
        manager,
        module_root="src",
        arguments=["-m", "fixture_package"],
        environment_variable_references=["APP_DATA"],
    )
    monkeypatch.setenv("APP_DATA", "fixture")
    monkeypatch.setenv("UNRELATED", "not passed")
    plan = management.plan(manager.root, manager.service, manager.local)
    env = plan.environment()
    assert env["PYTHONPATH"] == str(module.parent) and "UNRELATED" not in env
    assert env["APP_DATA"] == "fixture"
    monkeypatch.delenv("APP_DATA")
    with pytest.raises(Denied):
        plan.environment()


def test_pid_reuse_and_stale_ownership(manager: Detached) -> None:
    manager.approve()
    plan = manager.trusted()
    current = psutil.Process()
    state = {
        "digest": plan.digest,
        "pid": os.getpid(),
        "started": current.create_time() - 3600,
        "generation": "stale",
    }
    # Only inspect identity, never attempt to stop a foreign process.
    with pytest.raises(Denied):
        manager._owned(plan, state)
    management.save(manager.folder, manager.receipt, state)
    assert manager.describe({"status": "unknown"})["management"] == {"blocked": True}


def test_conflicting_controls(manager: Detached) -> None:
    manager.approve()
    with management.locked(manager.folder, SID), pytest.raises(Denied):
        manager.perform("start")


def test_operator_session_rotation(manager: Detached, monkeypatch: pytest.MonkeyPatch) -> None:
    first = management.issue_key(manager.folder, manager.root)
    assert first not in (manager.folder / "session.json").read_text()
    assert management.authorized(manager.folder, manager.root, first)
    current = management.issue_key(manager.folder, manager.root)
    assert not management.authorized(manager.folder, manager.root, first)
    assert not management.authorized(manager.folder, manager.local, current)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 305)
    assert not management.authorized(manager.folder, manager.root, current)


def test_origin_permissions_and_no_private_response(manager: Detached) -> None:
    local_capability = management.issue_key(manager.folder, manager.root)
    headers = {
        "Origin": api.URL,
        "Sec-Fetch-Site": "same-origin",
        "X-Portal-Control": local_capability,
    }
    app = api.create_app(
        manager.root, manager.local / "index.json", manager.local / "config/services"
    )
    url = f"/api/control/{SID}/start"

    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=api.URL
        ) as client:
            for patch in (
                {"Origin": "null"},
                {"Sec-Fetch-Site": "same-site"},
                {"X-Portal-Control": "invalid"},
            ):
                assert (await client.post(url, headers={**headers, **patch})).status_code == 403
            assert (
                await client.post(url, headers=headers, json={"arguments": ["other"]})
            ).status_code == 403
            assert (await client.post(url + "?run=other", headers=headers)).status_code == 403
            assert (await client.post(url, headers=headers)).status_code == 409
            manager.approve()
            assert (await client.post(url + "/invalid", headers=headers)).status_code == 404
            assert (
                await client.post(f"/api/control/{SID}/exec", headers=headers)
            ).status_code == 404
            response = await client.get("/api/services?refresh=true")
            assert response.status_code == 200
            for private in (
                sys.executable,
                local_capability,
                "environment_variable_references",
                str(manager.local),
            ):
                assert private not in response.text

    asyncio.run(check())


@pytest.mark.parametrize("policy", ["always_on", "on_login"])
def test_launch_agent_template_only(manager: Detached, policy: str) -> None:
    modify(
        manager,
        execution_backend="launchd",
        start_policy=policy,
        restart_policy="always" if policy == "always_on" else "never",
    )
    manager.approve()
    path = control._agent(manager)
    assert path.parent == manager.folder
    data = plistlib.loads(path.read_bytes())
    assert data["RunAtLoad"] and data["ProgramArguments"][-3:-1] == ["_scheduled", SID]
    assert ("StartInterval" in data) == (policy == "always_on")
    management.save(manager.folder, manager.receipt, {"paused": True})
    with pytest.raises(Denied):
        manager.perform("scheduled", generation="obsolete")
    manager.perform("scheduled", generation=data["ProgramArguments"][-1])
    assert manager._state() == {"paused": True}


def test_detached_control_lifecycle(manager: Detached) -> None:
    asyncio.run(smoke(manager.root))


def test_explicit_run_once_terminates_normally(manager: Detached) -> None:
    """Completion is preserved and never triggers a second launch."""
    modify(manager, start_policy="run_once", permissions=["start", "stop"])
    folder = manager.root / manager.service["cwd"]
    (folder / "server.py").write_text("print('discarded output')")
    manager.approve()
    manager.perform("start")
    deadline = time.monotonic() + 5
    while manager._state().get("last") != "FINISHED" and time.monotonic() < deadline:
        time.sleep(0.02)
    assert [e["event"] for e in manager.history()] == ["STARTING", "FINISHED"]
    assert manager.describe({"status": "stopped"})["status"] == "stopped"
    with pytest.raises(Denied):
        manager.perform("restart")


def test_health_log_is_bounded_and_uses_allowed_codes(manager: Detached) -> None:
    manager.approve()
    for _ in range(18):
        manager._record_health("running")
        manager._record_health("running")
        manager._record_health("a private message")
    lines = manager.health_log()
    assert len(lines) == 30
    assert all(line.endswith((" READY", " UNVERIFIED")) for line in lines)
    assert all("private" not in line for line in lines)


def test_shutdown_timeout_has_no_force_fallback(
    manager: Detached, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use a double so a process refusing SIGTERM cannot linger after a test."""
    from unittest.mock import Mock

    manager.approve()
    plan = manager.trusted()
    proc = Mock()
    proc.is_running.return_value = True
    proc.status.return_value = psutil.STATUS_RUNNING
    monkeypatch.setattr(manager, "_owned", lambda *args: proc)
    ticks = iter((1, 100))
    monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
    with pytest.raises(Denied):
        manager._stop(plan, {"generation": "current"}, "current")
    proc.terminate.assert_called_once()
    proc.kill.assert_not_called()
    assert manager._state()["last"] == "STOP_TIMEOUT"


@pytest.mark.parametrize("jobs", [1, None])
def test_uncertain_or_active_work_prevents_stop(manager: Detached, jobs: int | None) -> None:
    from unittest.mock import AsyncMock, Mock

    manager.service["capabilities"].append("jobs")
    fake = Mock(service=manager.service)
    observer = Mock(
        recheck=AsyncMock(
            return_value={"jobs": jobs, "verified": True, "management": {"owned": True}}
        )
    )
    with pytest.raises(Denied):
        asyncio.run(control._perform(fake, observer, "stop", "fixture"))
    fake.perform.assert_not_called()


def test_entry_changed_during_launch_check(
    manager: Detached, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager.approve()

    def modify_entry(service: dict) -> None:
        (manager.root / service["cwd"] / "server.py").write_text("raise RuntimeError")

    monkeypatch.setattr("app.supervisor._ensure_port", modify_entry)
    with pytest.raises(Denied):
        manager.perform("start")
    assert not (manager.folder / manager.receipt).exists()
