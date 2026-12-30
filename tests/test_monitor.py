"""Observe isolated process doubles and HTTP transports without using the host."""

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import psutil
import pytest

from app import monitor

PID = 11223
PRIVATE = "test-only-data-must-not-escape"


def _service(**changes: object) -> dict:
    return {
        "id": "lab",
        "type": "web",
        "cwd": "demo",
        "host": "127.0.0.1",
        "port": 19001,
        "identity": {"argument": "lab", "executable": "python"},
        "capabilities": ["resources", "health", "embed", "jobs"],
        "permissions": ["observe"],
        "interval": 30,
        "timeout": 1,
        "health": {"path": "/api/health", "expected_status": "ready"},
        **changes,
    }


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    root = tmp_path.resolve()
    (root / "demo").mkdir()
    proc = Mock(
        spec=["exe", "cmdline", "cwd", "create_time", "is_running", "cpu_percent", "memory_info"]
    )
    proc.exe.return_value = "/mock/bin/python3.12"
    proc.cmdline.return_value = ["python", "-m", "lab", "--hidden", PRIVATE]
    proc.cwd.return_value = str(root / "demo")
    proc.create_time.return_value = time.time() - 90
    proc.is_running.return_value = True
    proc.cpu_percent.return_value = 7.4
    proc.memory_info.return_value = SimpleNamespace(rss=12345678)
    rig = SimpleNamespace(
        root=root,
        proc=proc,
        requests=[],
        commands=[],
        http=None,
        stdout=b"p11223\n",
        stderr=b"",
        code=0,
    )

    def inspect(pid: int):
        assert pid == PID
        return proc

    def command(argv: list[str], **kwargs: object):
        assert argv[:4] == [monitor.LSOF, "-b", "-w", "-nP"]
        assert argv[4] in {"-iTCP:19001", "-iTCP:19003"}
        assert argv[5:] == ["-sTCP:LISTEN", "-Fp"]
        assert kwargs["timeout"] <= 1 and not kwargs.get("shell")
        rig.commands.append(argv)
        return subprocess.CompletedProcess(argv, rig.code, rig.stdout, rig.stderr)

    async def response(request: httpx.Request):
        assert request.method == "GET" and request.url.host == "127.0.0.1"
        assert request.url.path in {"/api/health", "/"}
        assert "Cookie" not in request.headers and "Authorization" not in request.headers
        rig.requests.append(request)
        if rig.http:
            return await rig.http(request)
        if request.url.path == "/":
            return httpx.Response(200, headers={"X-Frame-Options": "SAMEORIGIN"})
        return httpx.Response(
            200,
            json={"status": "ready", "active_job_id": PRIVATE},
            headers={"Set-Cookie": "session=" + PRIVATE},
        )

    original = httpx.AsyncClient

    def client(**kwargs: object):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return original(transport=httpx.MockTransport(response), **kwargs)

    monkeypatch.setattr(monitor.httpx, "AsyncClient", client)
    monkeypatch.setattr(monitor.psutil, "Process", inspect)
    monkeypatch.setattr(monitor.subprocess, "run", command)
    monkeypatch.setattr(monitor.psutil, "process_iter", lambda: pytest.fail("Global enumeration"))
    monkeypatch.setattr(monitor.psutil, "net_connections", lambda: pytest.fail("Global sockets"))
    monkeypatch.setattr(os, "kill", lambda *args: pytest.fail("Process control"))
    return rig


def _read(rig: SimpleNamespace, **changes: object) -> dict:
    service = _service(**changes)
    result = asyncio.run(monitor.Monitor(rig.root, [service]).snapshot())["lab"]
    encoded = json.dumps(result)
    assert PRIVATE not in encoded and str(rig.root) not in encoded
    return result


def test_healthy_identity_resources_and_frame_check(rig: SimpleNamespace) -> None:
    state = _read(rig, host="localhost")
    assert state["status"] == "running" and state["verified"] and state["responding"]
    assert state["pid"] == PID and state["cpu_percent"] == 7.4 and state["uptime_seconds"] >= 90
    assert state["memory_bytes"] == 12345678 and state["history"][0]["latency_ms"] >= 0
    assert state["embed"] == "blocked" and state["jobs"] == 1
    assert "database" not in state and "last_message_at" not in state
    assert [r.url.path for r in rig.requests] == ["/api/health", "/"]
    assert all(r.headers["host"] == "localhost:19001" for r in rig.requests)
    assert len(rig.commands) == 3


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({}, "allowed"),
        ({"X-Frame-Options": "DENY"}, "blocked"),
        ({"Content-Security-Policy": "default-src *; frame-ancestors 'self'"}, "blocked"),
        ({"Content-Security-Policy": "frame-ancestors 'none'"}, "blocked"),
        ({"Content-Security-Policy": "frame-ancestors http://127.0.0.1:18787"}, "allowed"),
        ({"Content-Security-Policy": "frame-ancestors *, frame-ancestors 'none'"}, "blocked"),
    ],
)
def test_root_headers_without_body(rig: SimpleNamespace, headers: dict, expected: str) -> None:
    class NoBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            pytest.fail("Root page content must not be consumed")
            yield b""

    async def handler(request: httpx.Request):
        return httpx.Response(200, headers=headers, stream=NoBody())

    rig.http = handler
    state = _read(rig, health={"path": "/"})
    assert state["embed"] == expected and len(rig.requests) == 1


@pytest.mark.parametrize(
    "field",
    [
        "cwd",
        "executable",
        "arg",
        "option",
        "stopped",
        "access",
        "collision",
        "garbage",
        "incomplete",
        "state",
        "pid-fail",
    ],
)
def test_unverified_process_is_never_contacted(rig: SimpleNamespace, field: str) -> None:
    if field == "cwd":
        rig.proc.cwd.return_value += "-other"
    elif field == "executable":
        rig.proc.exe.return_value = "/bin/python-unrelated"
    elif field == "arg":
        rig.proc.cmdline.return_value = ["python", "not-lab"]
    elif field == "option":
        rig.proc.cmdline.return_value = ["python", "--x=/tmp/lab"]
    elif field == "stopped":
        rig.stdout, rig.code = b"", 1
    elif field == "access":
        rig.proc.cmdline.side_effect = psutil.AccessDenied(PID, msg=PRIVATE)
    elif field == "collision":
        rig.stdout += b"p7722\n"
    elif field == "garbage":
        rig.stdout = b"invalid"
    elif field == "incomplete":
        rig.stderr = PRIVATE.encode()
    elif field == "state":
        rig.proc.is_running.return_value = False
    elif field == "pid-fail":
        rig.proc.create_time.side_effect = psutil.NoSuchProcess(PID)
    state = _read(rig)
    assert state["status"] in ("unknown", "stopped")
    assert not state["verified"] and not rig.requests and "pid" not in state


def test_pid_file_and_supervisor_only(rig: SimpleNamespace) -> None:
    service = _service(type="collector", capabilities=["resources"])
    for key in ("port", "health", "host"):
        del service[key]
    service["identity"]["pid_file"] = "demo/supervisor.pid"
    file = rig.root / "demo/supervisor.pid"
    checker = monitor.Monitor(rig.root, [service])

    def refresh():
        return asyncio.run(checker.snapshot(refresh=True))["lab"]

    assert refresh()["status"] == "stopped"
    file.write_text(f"{PID}\n")
    status = refresh()
    assert status["status"] == "running" and status["verified"]
    assert "jobs" not in status and "responding" not in status
    os.utime(file, (1, 1))
    assert refresh()["status"] == "unknown"
    file.write_text("malformed")
    assert refresh()["status"] == "unknown"
    file.rename(file.with_suffix(".txt"))
    file.symlink_to(file.with_suffix(".txt"))
    assert refresh()["status"] == "unknown"
    assert not rig.requests and not rig.commands


def test_pid_disagrees_with_listener_and_startup(rig: SimpleNamespace) -> None:
    identity = {**_service()["identity"], "pid_file": "demo/supervisor.pid"}
    pid = rig.root / "demo/supervisor.pid"
    pid.write_text("731")
    assert _read(rig, identity=identity)["status"] == "unknown"
    rig.stdout, rig.code = b"", 1
    rig.proc.create_time.return_value = time.time() - 1
    pid.write_text(str(PID))
    assert _read(rig, identity=identity)["status"] == "starting"
    rig.proc.create_time.return_value -= 30
    assert _read(rig, identity=identity)["status"] == "degraded"
    assert not rig.requests


def test_identity_changes_during_or_between_probes(rig: SimpleNamespace) -> None:
    checker = monitor.Monitor(rig.root, [_service()])
    assert asyncio.run(checker.snapshot())["lab"]["verified"]
    rig.proc.create_time.return_value += 30
    reused = asyncio.run(checker.snapshot(True))["lab"]
    assert not reused["verified"] and len(rig.requests) == 2

    async def change_owner(request: httpx.Request):
        rig.stdout = b"p9876\n"
        return httpx.Response(200, json={"status": "ready"})

    rig.http = change_owner
    during = asyncio.run(checker.snapshot(True))["lab"]
    assert during["status"] == "unknown" and not during["verified"]
    assert len(rig.requests) == 3


@pytest.mark.parametrize(
    ("code", "raw", "expected"),
    [
        (302, b"", "degraded"),
        (502, b"", "degraded"),
        (200, b"no JSON", "degraded"),
        (200, b'{"status":"starting"}', "starting"),
        (200, b'{"status":"ok"}', "degraded"),
        (200, b" " * monitor.BODY_LIMIT + b'{"status":"ready"}', "degraded"),
    ],
)
def test_http_failures_and_no_redirect(
    rig: SimpleNamespace, code: int, raw: bytes, expected: str
) -> None:
    async def handler(request: httpx.Request):
        return httpx.Response(
            code, stream=httpx.ByteStream(raw), headers={"Location": "https://invalid/" + PRIVATE}
        )

    rig.http = handler
    state = _read(rig)
    assert state["status"] == expected and state["responding"] and state["error"]
    assert len(rig.requests) == 1


def test_unsafe_target_rejected_before_request(rig: SimpleNamespace) -> None:
    assert _read(rig, host="external.invalid")["status"] == "unknown"
    assert _read(rig, health={"path": "//external.invalid/"})["status"] == "unknown"
    assert _read(rig, permissions=["execute"])["status"] == "unknown"
    assert not rig.requests


def test_parallel_deadline_and_independent_failure(rig: SimpleNamespace) -> None:
    async def scenario():
        slow = _service(timeout=0.1)
        fast = _service(
            id="api",
            port=19003,
            type="api",
            capabilities=["health"],
            health={"path": "/api/health", "expected_status": "ok"},
        )
        checker = monitor.Monitor(rig.root, [slow, fast])
        overlap = asyncio.Event()

        async def handler(request: httpx.Request):
            if request.url.port == 19001:
                overlap.set()
                await asyncio.sleep(2)
                pytest.fail("Probe timeout missing")
            await asyncio.wait_for(overlap.wait(), timeout=0.4)
            return httpx.Response(200, json={"status": "ok", "private": PRIVATE})

        rig.http = handler
        states = await asyncio.wait_for(checker.snapshot(), timeout=0.7)
        assert states["lab"]["status"] == "unreachable"
        assert states["api"]["status"] == "running"
        assert PRIVATE not in json.dumps(states)

    asyncio.run(scenario())


def test_ttl_coalescing_and_bounded_history(rig: SimpleNamespace) -> None:
    async def scenario():
        checker = monitor.Monitor(rig.root, [_service()])
        left, right = await asyncio.gather(checker.snapshot(), checker.snapshot(True))
        assert left == right and len(rig.requests) == 2
        left["lab"]["status"] = "changed"
        assert await checker.snapshot() == right and len(rig.requests) == 2
        checker._expires["lab"] = 0
        await checker.snapshot()
        assert len(rig.requests) == 4

        async def handler(request: httpx.Request):
            raise httpx.ConnectError(PRIVATE)

        rig.http = handler
        for _ in range(35):
            state = (await checker.snapshot(True))["lab"]
        assert state["status"] == "unreachable" and not state["responding"]
        assert len(state["history"]) == monitor.HISTORY_LIMIT
        assert len(state["errors"]) == monitor.ERROR_LIMIT
        assert PRIVATE not in json.dumps(state)

    asyncio.run(scenario())


def test_ambiguous_health_and_isolated_unexpected_error(
    rig: SimpleNamespace, caplog: pytest.LogCaptureFixture
) -> None:
    async def handler(request: httpx.Request):
        if request.url.port == 19001:
            raise RuntimeError(PRIVATE)
        return httpx.Response(200, content=b'{"status":"bad","status":"ready"}')

    rig.http = handler
    states = asyncio.run(
        monitor.Monitor(rig.root, [_service(), _service(id="other", port=19003)]).snapshot()
    )
    assert states["lab"]["status"] == "unknown"
    assert states["other"]["status"] == "degraded"
    assert PRIVATE not in caplog.text and PRIVATE not in json.dumps(states)


def test_process_only_and_read_only_scope(rig: SimpleNamespace) -> None:
    rig.proc.cmdline.return_value = ["python", "/mock/scripts/lab"]
    rig.proc.exe.return_value = "/mock/bin/python3.11"
    status = _read(rig, type="engine", capabilities=["resources"])
    assert status["verified"] and status["status"] == "running"
    assert "responding" not in status and not rig.requests


def test_macos_lsof_descriptors_and_owner_conflicts(rig: SimpleNamespace) -> None:
    rig.stdout = b"p11223\nf16\nf17\n"
    assert _read(rig)["verified"]
    rig.stdout += b"p55555\nf22\n"
    assert not _read(rig)["verified"]
    rig.stdout = b"f16\n"
    assert not _read(rig)["verified"]


@pytest.mark.parametrize(
    ("command", "argument"),
    [
        (["python", "-m", "other", "--input", "/tmp/lab"], "lab"),
        (["python", "-m", "other", "-m", "lab"], "lab"),
        (["python", "other.py", "/tmp/lab"], "lab"),
        (["python", "-c", "print(1)", "/tmp/lab"], "lab"),
        (["python", "-X", "/tmp/lab"], "lab"),
        (["python", "-m", "/tmp/lab"], "lab"),
        (["python", "-m", "server.py"], "server.py"),
        (["python", "./http.server"], "http.server"),
        (["python", "-m", "uvicorn", "other:app", "--foo", "api:app"], "api:app"),
        (["python", "-m", "other", "api:app"], "api:app"),
        (["python", "/tmp/api:app"], "api:app"),
        (["node", "app.js", "--input", "/tmp/server.js"], "server.js"),
        (["node", "--eval", "server.js"], "server.js"),
    ],
)
def test_argument_spoofing_does_not_trigger_http(
    rig: SimpleNamespace, command: list[str], argument: str
) -> None:
    rig.proc.exe.return_value = "/mock/bin/" + command[0]
    rig.proc.cmdline.return_value = command
    state = _read(
        rig,
        identity={
            "executable": command[0],
            "argument": argument,
            **({"entry_type": "module"} if argument == "http.server" else {}),
        },
    )
    assert state["status"] == "unknown" and not state["verified"]
    assert not rig.requests and "started_at" not in state


@pytest.mark.parametrize(
    ("command", "argument"),
    [
        (["python", "-m", "http.server", "19004", "--bind", "127.0.0.1"], "http.server"),
        (["python", "-m", "demo_service"], "demo_service"),
        (["python", "-m", "uvicorn", "api:app", "--workers", "1"], "api:app"),
        (["python", "/mock/bin/uvicorn", "api:app", "--port", "19005"], "api:app"),
        (["python", "-I", "/mock/server.py"], "server.py"),
        (["python", "-u", "/mock/demo_api.py"], "demo_api.py"),
        (["python", "-Bu", "-I", "/mock/collector.py"], "collector.py"),
        (["node", "/mock/node_modules/.bin/server.js", "dev"], "server.js"),
    ],
)
def test_registered_entry_forms(rig: SimpleNamespace, command: list[str], argument: str) -> None:
    rig.proc.exe.return_value = "/mock/bin/" + command[0]
    rig.proc.cmdline.return_value = command
    state = _read(
        rig,
        identity={
            "executable": command[0],
            "argument": argument,
            **({"entry_type": "module"} if argument == "http.server" else {}),
        },
    )
    assert state["status"] == "running" and state["verified"]
    assert state["started_at"] == rig.proc.create_time.return_value


def test_single_recheck_forces_one_service_and_coalesces(rig: SimpleNamespace) -> None:
    async def scenario():
        checker = monitor.Monitor(rig.root, [_service(), _service(id="other", port=19003)])
        first, second = await asyncio.gather(checker.recheck("lab"), checker.recheck("lab"))
        assert first == second and len(rig.requests) == 2
        assert first["started_at"] == rig.proc.create_time.return_value
        first["status"] = "mutated"
        again = await checker.recheck("lab")
        assert again["status"] == "running" and len(again["history"]) == 2
        assert len(rig.requests) == 4 and all(r.url.port == 19001 for r in rig.requests)
        with pytest.raises(KeyError):
            await checker.recheck("not-registered")
        assert len(rig.requests) == 4
        fresh, batch = await asyncio.gather(checker.recheck("lab"), checker.snapshot(True))
        assert fresh == batch["lab"]
        assert [r.url.port for r in rig.requests].count(19001) == 6
        assert [r.url.port for r in rig.requests].count(19003) == 2

    asyncio.run(scenario())
