"""Cooperative admission protocol tests with real loopback servers and signals."""

import asyncio
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx
import psutil
import pytest
from test_service_rc2 import ACTION, VERIFY, fixture, portal, wait_for

from app import control, management, monitor
from app.management import Denied
from app.supervisor import Detached


@contextmanager
def cooperative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[Detached, Path, httpx.Client]]:
    """Start a real worker and clean up via voluntary exit even on assertion failure."""
    m = fixture(tmp_path, drain=True)
    cwd = m.root / m.service["cwd"]
    with portal(m, monkeypatch) as client:
        m.approve()
        try:
            assert client.post(ACTION + "start").status_code == 200
            wait_for((cwd / "ready").exists)
            state = client.get(VERIFY).json()
            assert state["status"] == "running" and state["jobs"] == 0
            assert state["management"]["owned"] and "stop" in state["management"]["actions"]
            assert "challenge" not in state and "job_gate" not in json.dumps(state)
            client.headers["X-Portal-Generation"] = state["management"]["generation"]
            yield m, cwd, client
        finally:
            for name in ("release-idle", "release-proof", "complete", "finish"):
                (cwd / name).touch()
            if pid := m._state().get("pid"):
                wait_for(lambda: not psutil.pid_exists(pid))


def unchanged(m: Detached, prior: dict, cwd: Path) -> None:
    """No duplicate generation, no signal and same live worker."""
    assert not (cwd / "signals").exists()
    assert m._state() == prior
    assert m._owned(m.trusted(), prior) is not None


def test_job_holds_admission_during_concurrent_probe_and_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An in-flight stale idle GET cannot stop a queued or running job."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client), ThreadPoolExecutor() as pool:
        before = m._state()
        (cwd / "hold-idle").touch()
        prior = pool.submit(client.get, VERIFY)
        try:
            wait_for((cwd / "idle-captured").exists)
            work = pool.submit(httpx.post, m.service["url"] + "work", timeout=8, trust_env=False)
            wait_for((cwd / "busy").exists)
            stop = pool.submit(client.post, ACTION + "stop")
            restart = pool.submit(client.post, ACTION + "restart")
            assert [stop.result().status_code, restart.result().status_code] == [409, 409]
            unchanged(m, before, cwd)
            assert (cwd / "busy").is_file() and not (cwd / "done").exists()
            with pytest.raises(Denied):
                m.perform("stop", generation=before["generation"])
        finally:
            (cwd / "release-idle").touch()
            (cwd / "complete").touch()
        assert prior.result().json()["jobs"] == 0
        assert work.result().status_code == 200 and (cwd / "done").exists()
        unchanged(m, before, cwd)
        print("SV-01 TCP concurrent GET/stop/restart 409/409 signals=0 same=true completed=true")


def test_closed_admission_duplicate_reconnect_and_graceful_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The proof excludes subsequent intake, concurrent control, and stale retries."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client), ThreadPoolExecutor() as pool:
        before = m._state()
        (cwd / "hold-proof").touch()
        stop = pool.submit(client.post, ACTION + "stop")
        try:
            wait_for((cwd / "proof-captured").exists)
            assert httpx.post(m.service["url"] + "work", trust_env=False).status_code == 409
            assert not (cwd / "busy").exists()
            assert client.post(ACTION + "restart").status_code == 409
            assert client.post(ACTION + "stop").status_code == 409
            unchanged(m, before, cwd)
        finally:
            (cwd / "release-proof").touch()
        assert stop.result().status_code == 200
        assert (cwd / "signals").read_text() == "idle\n"
        assert not psutil.pid_exists(before["pid"])
        assert m.history()[-1]["event"] == "STOPPED"
        assert client.post(ACTION + "stop").status_code == 409
        assert (cwd / "signals").read_text() == "idle\n"
        print("SV-01 TCP intake=closed duplicate=409 idle_signals=1 stopped=true")


def test_new_generation_reconnect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An independent portal reconnects to an existing gate and verifies a fresh proof."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client):
        before = m._state()
        with portal(m, monkeypatch) as other:
            other.headers["X-Portal-Generation"] = before["generation"]
            assert other.get(VERIFY).json()["pid"] == before["pid"]
            (cwd / "ready").unlink()
            assert other.post(ACTION + "restart").status_code == 200
            wait_for((cwd / "ready").exists)
            current = m._state()
            assert current["pid"] != before["pid"] and current["generation"] != before["generation"]
            assert other.post(ACTION + "restart").status_code == 409
            assert other.post(ACTION + "stop").status_code == 409
            assert m._state() == current and (cwd / "signals").read_text() == "idle\n"
            other.headers["X-Portal-Generation"] = current["generation"]
            assert other.post(ACTION + "stop").status_code == 200
            assert (cwd / "signals").read_text() == "idle\nidle\n"
            print("SV-01 TCP reconnect=true restart=true stale=409 signals_per_idle_generation=1")


@pytest.mark.parametrize(
    "failure",
    ["no_job", "bad_status", "busy", "wrong_generation", "wrong_challenge", "open", "expired"],
)
def test_invalid_acknowledgment_resumes_intake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """Incomplete, expired and negative drain proofs never authorize shutdown."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client):
        before = m._state()
        if failure == "no_job":
            (cwd / "unknown").touch()
            observed = client.get(VERIFY).json()
            assert "jobs" not in observed and observed["management"]["actions"] == []
        elif failure == "expired":
            (cwd / "hold-proof").touch()
        else:
            patch = {
                "bad_status": {"status": "starting"},
                "busy": {"active_job_id": "busy"},
                "wrong_generation": {"drain_generation": "different"},
                "wrong_challenge": {"challenge": "prior"},
                "open": {"draining": False},
            }[failure]
            (cwd / "bad-proof").write_text(json.dumps(patch))
        assert client.post(ACTION + "restart").status_code == 409
        unchanged(m, before, cwd)
        if failure == "expired":
            assert (cwd / "proof-captured").is_file()
            (cwd / "release-proof").touch()
        (cwd / "complete").touch()
        assert httpx.post(m.service["url"] + "work", trust_env=False).status_code == 200
        assert (cwd / "done").is_file()
        print(f"SV-01 TCP {failure} restart=409 signals=0 same=true resumed=true")


@pytest.mark.parametrize("change", ["approval", "generation", "gate", "session"])
def test_changed_state_mid_drain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    """Control must re-check policy, generation and admission file just before signal."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client), ThreadPoolExecutor() as pool:
        before = m._state()
        (cwd / "hold-proof").touch()
        action = pool.submit(client.post, ACTION + "restart")
        try:
            wait_for((cwd / "proof-captured").exists)
            if change == "approval":
                management.save(m.folder, m.approval, {"digest": "changed"})
            elif change == "generation":
                management.save(m.folder, m.receipt, {**before, "generation": "replaced"})
            elif change == "gate":
                gate = next(m.folder.glob("*.gate"))
                gate.rename(gate.with_suffix(".saved"))
                gate.touch(mode=0o600)
            else:
                management.issue_key(m.folder, m.root)
        finally:
            (cwd / "release-proof").touch()
        assert action.result().status_code == 409
        assert m._state()["pid"] == before["pid"] and psutil.pid_exists(before["pid"])
        assert not (cwd / "signals").exists()
        print(f"SV-01 TCP changed={change} restart=409 signals=0 original_alive=true")


def test_cancelled_request_cannot_finish_in_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancel while the worker withholds proof and await the control thread's exit."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client):
        before = m._state()
        (cwd / "hold-proof").touch()

        async def cancel() -> None:
            task = asyncio.create_task(
                control._perform(
                    m, monitor.Monitor(m.root, [m.service]), "stop", before["generation"]
                )
            )
            try:
                await asyncio.to_thread(wait_for, (cwd / "proof-captured").exists)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            finally:
                (cwd / "release-proof").touch()

        asyncio.run(cancel())
        unchanged(m, before, cwd)
        (cwd / "complete").touch()
        assert httpx.post(m.service["url"] + "work", trust_env=False).status_code == 200
        print("SV-01 async cancelled=true signals=0 same=true resumed=true")


@pytest.mark.parametrize("mode", ["unsupported", "no_expected"])
def test_incomplete_jobs_policy_denied_even_when_opted_in(tmp_path: Path, mode: str) -> None:
    m = fixture(tmp_path, drain=True, mode=mode)
    with pytest.raises(Denied, match="jobs"):
        m.approve()


def test_invalid_scheduled_worker_cannot_bypass_check(tmp_path: Path) -> None:
    """Inspect the scheduler path only. No launch agent is installed or invoked."""
    m = fixture(tmp_path)
    policy = m.local / "config/management" / (m.sid + ".json")
    policy.write_text(
        json.dumps(
            {
                **json.loads(policy.read_text()),
                "execution_backend": "launchd",
                "start_policy": "always_on",
                "restart_policy": "always",
            }
        )
    )
    with pytest.raises(Denied, match="jobs"):
        m.approve()
    with pytest.raises(Denied, match="jobs"):
        m.perform("scheduled", generation="old")
    assert not (m.folder / m.receipt).exists()


def test_contract_denial_is_visible_in_api_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same safe message must reach the registrar, operator and UI model."""
    import argparse

    m = fixture(tmp_path)
    with portal(m, monkeypatch) as client:
        reason = client.get(VERIFY).json()["management"]["reason"]
        response = client.post(ACTION + "start")
        assert response.status_code == 409 and response.json()["detail"] == reason
        for field, value in {
            "PRIVATE": True,
            "SERVICES": m.local / "config/services",
            "ERROR": None,
            "ROOT": m.root,
            "LOCAL": m.local,
        }.items():
            monkeypatch.setattr(control.settings, field, value)
        code = control._cli(
            argparse.Namespace(operation="trust-service", service_id=m.sid, approve=True)
        )
        assert code == 2 and capsys.readouterr().err.strip() == reason
        assert "jobs" in reason and not (m.folder / m.receipt).exists()


def test_private_control_material_not_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Probe challenges, gate paths, operator capabilities and job IDs stay private."""
    with cooperative(tmp_path, monkeypatch) as (m, cwd, client):
        (cwd / "bad-proof").write_text(json.dumps({"active_job_id": "private-synthetic-job"}))
        response = client.post(ACTION + "stop")
        assert response.status_code == 409
        records = [
            response.text,
            client.get(VERIFY).text,
            client.get("/api/services").text,
            client.get(ACTION + "log").text,
            client.get(ACTION.rstrip("/")).text,
            (m.folder / m.receipt).read_text(),
            (m.folder / (m.sid + ".health.json")).read_text(),
        ]
        for private in (
            client.headers["X-Portal-Control"],
            str(m.root),
            "private-synthetic-job",
            "challenge",
            "X-Portal-Drain",
        ):
            assert all(private not in data for data in records)
