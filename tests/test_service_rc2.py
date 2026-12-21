"""Real ephemeral TCP, process and signal regressions for the control boundary."""

import hashlib
import json
import os
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import httpx
import psutil
import pytest
import uvicorn
import yaml

from app import api, control, management, monitor, registry
from app.management import Denied
from app.supervisor import Detached
from scripts.managed_check import SID, prepare

ACTION = f"/api/control/{SID}/"
VERIFY = f"/api/services/{SID}/verify"

# The synthetic service uses the same admission lock for queueing and execution.
# Files are barriers shared with the test, not guesses about execution timing.
WORKER = """
import fcntl, json, os, signal, sys, threading, time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def stop(*_):
    with open('signals', 'a') as log:
        print('interrupted' if Path('busy').exists() else 'idle', file=log)
    sys.exit(0)

@contextmanager
def ticket():
    gate = os.environ.get('PORTAL_JOB_GATE')
    if not gate:
        yield True
        return
    with open(gate, 'rb') as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield fd.read() == b''

def barrier(name):
    end = time.monotonic() + 8
    while not Path(name).exists():
        if Path('finish').exists() or time.monotonic() > end:
            raise RuntimeError('unreleased fixture')
        threading.Event().wait(0.01)

class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, code=200):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def do_POST(self):
        assert self.path == '/work'
        with ticket() as admitted:
            if not admitted:
                self.reply({},409)
                return
            Path('busy').touch()
            barrier('complete')
            Path('busy').unlink()
            Path('done').touch()
            self.reply({})

    def do_GET(self):
        assert self.path == '/api/health'
        challenge = self.headers.get('X-Portal-Drain')
        sample = 'proof' if challenge else 'idle'
        payload = {'status':'ready','active_job_id':'one' if Path('busy').exists() else None}
        if challenge:
            with ticket() as admitted:
                payload.update(drain_generation=os.environ.get('PORTAL_GENERATION'),
                               challenge=challenge, draining=not admitted)
            if Path('bad-proof').exists():
                payload.update(json.loads(Path('bad-proof').read_text()))
        if Path('unknown').exists():
            del payload['active_job_id']
        if Path('hold-'+sample).exists():
            Path(sample+'-captured').touch()
            barrier('release-'+sample)
        self.reply(payload)

signal.signal(signal.SIGTERM, stop)
server = ThreadingHTTPServer(('127.0.0.1', int(sys.argv[-1])), Handler)
server.timeout = .05
Path('ready').touch()
deadline = time.monotonic()+45
while not Path('finish').exists() and time.monotonic()<deadline:
    server.handle_request()
"""


def fixture(tmp_path: Path, *, drain: bool = False, mode: str = "web") -> Detached:
    """Create only synthetic registrations, never use the host's profile."""
    root = tmp_path.resolve() / "study"
    prepare(root)
    local = root / ".local"
    config = local / "config"
    desc = config / "services" / (SID + ".yaml")
    policy = config / "management" / (SID + ".json")
    document = yaml.safe_load(desc.read_text())
    item = document["services"][0]
    plan = json.loads(policy.read_text())
    if drain:
        plan["job_drain"] = "flock-v1"
    item.update(capabilities=["open", "health", "jobs"], timeout=2)
    if mode in {"pid", "unsupported"}:
        for field in ("port", "host", "health", "url", "application_id"):
            del item[field]
        item.update(type="collector", capabilities=[] if mode == "pid" else ["jobs"])
        item["identity"]["pid_file"] = item["cwd"] + "/worker.pid"
        document.pop("applications")
        plan["arguments"] = ["-I", "server.py"]
    if mode == "no_expected":
        item["health"].pop("expected_status")
    (root / item["cwd"] / "server.py").write_text(WORKER)
    desc.write_text(yaml.safe_dump(document))
    policy.write_text(json.dumps(plan))
    service = registry.load(config / "services")["services"][0]
    return Detached(root, service, local)


def wait_for(predicate) -> None:
    """Bounded wait for a real event or process transition."""
    until = time.monotonic() + 8
    while not predicate():
        assert time.monotonic() < until, "fixture event timeout"
        threading.Event().wait(0.01)


@contextmanager
def portal(m: Detached, monkeypatch: pytest.MonkeyPatch) -> Iterator[httpx.Client]:
    """Use a dedicated loopback socket without touching a running portal."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        monkeypatch.setattr(api, "PORT", port)
        monkeypatch.setattr(api, "URL", base)
        monkeypatch.setattr(control, "ORIGIN", base)
        app = api.create_app(m.root, m.local / "index.json", m.local / "config/services")
        config = uvicorn.Config(app, log_level="error", access_log=False, lifespan="off", ws="none")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            wait_for(lambda: server.started)
            headers = {
                "Origin": base,
                "Sec-Fetch-Site": "same-origin",
                "X-Portal-Control": management.issue_key(m.folder, m.root),
            }
            with httpx.Client(
                base_url=base, trust_env=False, headers=headers, timeout=10
            ) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


@contextmanager
def legacy_worker(m: Detached) -> Iterator[Path]:
    """Simulate an existing rc.1 child and its unmodified approval after upgrade."""
    cwd = m.root / m.service["cwd"]
    policy = json.loads((m.local / "config/management" / (SID + ".json")).read_text())
    command = [policy["executable"], *policy["arguments"]]
    info = cwd.stat()
    evidence = [
        str(cwd),
        info.st_dev,
        info.st_ino,
        policy,
        m.service,
        management._fingerprint(Path(command[0]), executable=True),
        management._fingerprint(cwd / "server.py"),
    ]
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    with management.locked(m.folder, SID):
        management.save(m.folder, m.approval, {"digest": digest})
    child = subprocess.Popen(
        command,
        cwd=cwd,
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={"HOME": str(m.root)},
    )
    try:
        wait_for((cwd / "ready").exists)
        management.save(
            m.folder,
            m.receipt,
            dict(
                last="STARTING",
                digest=digest,
                pid=child.pid,
                started=psutil.Process(child.pid).create_time(),
                generation="old",
                history=[],
            ),
        )
        yield cwd
    finally:
        (cwd / "finish").touch()
        child.wait(timeout=6)


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_old_probe_never_interrupts_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    """SV-01. Force an idle observation to overlap a newly accepted real job."""
    m = fixture(tmp_path)
    with legacy_worker(m) as cwd, portal(m, monkeypatch) as client, ThreadPoolExecutor() as pool:
        refresh = monitor.Monitor._refresh

        async def synchronized(self, sid, force):
            if force and (cwd / "idle-captured").exists():
                (cwd / "release-idle").touch()
            await refresh(self, sid, force)

        monkeypatch.setattr(monitor.Monitor, "_refresh", synchronized)
        try:
            (cwd / "hold-idle").touch()
            prior = pool.submit(client.get, VERIFY)
            wait_for((cwd / "idle-captured").exists)
            work = pool.submit(httpx.post, m.service["url"] + "work", trust_env=False, timeout=6)
            wait_for((cwd / "busy").exists)
            original = m._state()
            response = client.post(ACTION + action, headers={"X-Portal-Generation": "old"})
            (cwd / "release-idle").touch()
            observed = prior.result().json()
            signals = (
                (cwd / "signals").read_text().splitlines() if (cwd / "signals").exists() else []
            )
            alive = (
                psutil.pid_exists(original["pid"])
                and psutil.Process(original["pid"]).status() != psutil.STATUS_ZOMBIE
            )
            same = m._state().get("generation") == original["generation"]
            print(
                json.dumps(
                    dict(
                        case="SV-01",
                        action=action,
                        observed=observed.get("jobs"),
                        status=response.status_code,
                        signals=signals,
                        alive=alive,
                        same=same,
                    )
                )
            )
            assert response.status_code == 409 and not signals and same and alive
            assert observed["jobs"] == 0
            assert response.json()["detail"] == observed["management"]["reason"]
            (cwd / "complete").touch()
            assert work.result().status_code == 200 and (cwd / "done").exists()
        finally:
            for name in ("release-idle", "complete", "finish"):
                (cwd / name).touch()
            state = m._state()
            if state.get("generation") != "old" and state.get("pid"):
                wait_for(lambda: not psutil.pid_exists(state["pid"]))


@pytest.mark.parametrize("mode", ["unsupported", "no_expected", "web"])
def test_unmanageable_jobs_denied_before_approval(tmp_path: Path, mode: str) -> None:
    """SV-02. Observation remains available but unsafe delegation is refused."""
    m = fixture(tmp_path, mode=mode)
    with pytest.raises(Denied, match="jobs"):
        m.approve()
    assert not (m.folder / m.approval).exists() and not (m.folder / m.receipt).exists()


@pytest.mark.parametrize(
    "text", ["99999999", str(os.getpid()), "malformed"], ids=["absent", "reused", "invalid"]
)
def test_existing_pid_record_never_offers_start(tmp_path: Path, text: str) -> None:
    """SV-03. A dead, reused or malformed PID file requires operator resolution."""
    m = fixture(tmp_path, mode="pid")
    m.approve()
    path = m.root / m.service["identity"]["pid_file"]
    path.write_text(text)
    management.save(m.folder, m.receipt, {"last": "EXITED"})
    state = m.describe({"status": "stopped"})
    with pytest.raises(Denied):
        m.perform("start")
    assert path.read_text() == text and not state["management"]["actions"]
    assert "PID" in state["management"]["reason"]
    path.unlink()
    assert m.describe({"status": "stopped"})["management"]["actions"] == ["start"]
