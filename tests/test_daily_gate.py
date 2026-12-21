"""Fresh and cached action safety against a synthetic cooperative TCP worker."""

from pathlib import Path

import psutil
import pytest
from test_service_rc2 import ACTION, VERIFY, fixture, portal, wait_for
from test_sv_drain import cooperative, unchanged

from app import supervisor


@pytest.mark.parametrize("fault", ["missing", "replacement", "closed", "public", "link"])
def test_unusable_gate_removes_permitted_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    """A fresh or cached GET must revoke both actions without changing admission."""
    with cooperative(tmp_path, monkeypatch) as (manager, cwd, client):
        state = manager._state()
        gate = next(manager.folder.glob("*.gate"))
        if fault in {"missing", "replacement", "link"}:
            source = gate.rename(gate.with_suffix(".previous"))
            if fault == "replacement":
                gate.touch(mode=0o600)
            elif fault == "link":
                gate.symlink_to(source.name)
        elif fault == "public":
            gate.chmod(0o644)
        else:
            gate.write_bytes(b"closed")

        def snapshot() -> dict[str, tuple[int, int, int, int]]:
            # atime may advance on read. These fields reflect changes to the gate.
            return {
                p.name: (info.st_ino, info.st_mode, info.st_mtime_ns, info.st_size)
                for p in manager.folder.glob("*.gate")
                if (info := p.lstat())
            }

        before = snapshot()
        for report in (
            client.get("/api/services").json()["states"][manager.sid],
            client.get(VERIFY).json(),
        ):
            assert report["verified"] and report["jobs"] == 0
            assert report["management"]["actions"] == []
            assert "접수 잠금" in report["management"]["reason"]
        for action in ("stop", "restart"):
            assert client.post(ACTION + action).status_code == 409
        assert snapshot() == before
        unchanged(manager, state, cwd)


def test_idle_challenge_does_not_override_missing_normal_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject an incomplete normal response even if a drain would succeed."""
    manager = fixture(tmp_path, drain=True)
    cwd = manager.root / manager.service["cwd"]
    worker = cwd / "server.py"
    source = worker.read_text().replace(
        "if Path('unknown').exists():", "if not challenge and Path('unknown').exists():"
    )
    assert source != worker.read_text()
    worker.write_text(source)
    with portal(manager, monkeypatch) as client:
        manager.approve()
        try:
            assert client.post(ACTION + "start").status_code == 200
            wait_for((cwd / "ready").exists)
            state = manager._state()
            client.headers["X-Portal-Generation"] = state["generation"]
            assert client.get(VERIFY).json()["management"]["actions"]
            (cwd / "unknown").touch()
            row = client.get(VERIFY).json()
            assert "jobs" not in row and row["management"]["actions"] == []
            for action in ("restart", "stop"):
                assert client.post(ACTION + action).status_code == 409
            unchanged(manager, state, cwd)
        finally:
            (cwd / "finish").touch()
            if pid := manager._state().get("pid"):
                wait_for(lambda: not psutil.pid_exists(pid))


def test_replaced_closed_gate_cannot_commit_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simulate a late gate replacement inside the final owner recheck."""
    with cooperative(tmp_path, monkeypatch) as (manager, cwd, client):
        state = manager._state()
        gate = next(manager.folder.glob("*.gate"))
        saved = gate.with_suffix(".prior")
        original = supervisor.Detached._owned

        def replace_after_commit(self, plan, record):
            proc = original(self, plan, record)
            if gate.read_bytes() == b"closed" and not saved.exists():
                gate.rename(saved)
                gate.write_bytes(b"closed")
                gate.chmod(0o600)
            return proc

        monkeypatch.setattr(supervisor.Detached, "_owned", replace_after_commit)
        assert client.post(ACTION + "restart").status_code == 409
        assert manager._state()["last"] == "STOP_BLOCKED"
        assert manager._state()["pid"] == state["pid"]
        assert saved.read_bytes() == b"closed"
        assert not (cwd / "signals").exists()
        assert client.get(VERIFY).json()["management"]["actions"] == []
