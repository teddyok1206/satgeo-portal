"""Prepare an isolated, operator-controlled fixture and verify the real detached process."""

import argparse
import asyncio
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
SID = "example-simulation-web"
SERVER = """
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        health = self.path == '/api/health'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json' if health else 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(b'{"status":"ready"}' if health else b'<main>Fixture ready</main>')

HTTPServer(('127.0.0.1', int(sys.argv[-1])), Handler).serve_forever()
"""


def prepare(root: Path) -> None:
    """Prepare a synthetic registry on a free loopback port under a new directory."""
    from app import safe

    with safe.directory(root.parent):
        root.mkdir(mode=0o700)
    with socket.socket() as trial:
        trial.bind(("127.0.0.1", 0))
        port = trial.getsockname()[1]
    source = BASE / "templates/registry"
    roster = yaml.safe_load((source / "simulation.yaml").read_text().replace("19002", str(port)))
    service = roster["services"][0]
    cwd = root / service["cwd"]
    cwd.mkdir(parents=True)
    (cwd / "server.py").write_text(SERVER)
    config = root / ".local/config"
    (config / "services").mkdir(parents=True)
    (config / "management").mkdir()
    (config / "services" / (SID + ".yaml")).write_text(yaml.safe_dump(roster))
    policy = json.loads((source / "management.example.json").read_text())
    policy.update(executable=str(Path(sys.executable).resolve()), management_enabled=True)
    policy["arguments"][-1] = str(port)
    (config / "management" / (SID + ".json")).write_text(json.dumps(policy))


async def smoke(root: Path) -> None:
    """Exercise real process identity, conflict, restart, history and graceful shutdown."""
    import httpx

    from app import api, management, registry
    from app.supervisor import Detached

    local = root / ".local"
    directory = local / "config/services"
    service = registry.load(directory)["services"][0]
    manager = Detached(root, service, local)
    manager.approve()

    def client() -> httpx.AsyncClient:
        app = api.create_app(root, root / "index.json", directory)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=api.URL)

    headers = {
        "Origin": api.URL,
        "Sec-Fetch-Site": "same-origin",
        "X-Portal-Control": management.issue_key(manager.folder, root),
    }
    url = f"/api/control/{SID}"

    async def state(browser: httpx.AsyncClient) -> dict:
        response = await browser.get(f"/api/services/{SID}/verify")
        return response.json()

    async def ready(browser: httpx.AsyncClient) -> dict:
        for _ in range(40):
            current = await state(browser)
            if (
                current["status"] == "running"
                and current["verified"]
                and current["management"]["owned"]
            ):
                return current
            await asyncio.sleep(0.1)
        raise AssertionError("service did not become ready")

    try:
        async with client() as first:
            assert (await first.post(url + "/start")).status_code == 403
            with socket.socket() as foreign:
                foreign.bind(("127.0.0.1", service["port"]))
                foreign.listen()
                assert (await first.post(url + "/start", headers=headers)).status_code == 409
                assert (await state(first))["status"] == "unknown"
            print("PASS foreign_listener")
            assert (await first.post(url + "/start", headers=headers)).status_code == 200
            old = await ready(first)
            assert (await first.post(url + "/start", headers=headers)).status_code == 409
            print("PASS start_and_duplicate_rejection")
        async with client() as second:
            current = await ready(second)
            assert old["pid"] == current["pid"] and old["started_at"] == current["started_at"]
            print("PASS reconnect")
            headers["X-Portal-Generation"] = old["management"]["generation"]
            assert (await second.post(url + "/restart", headers=headers)).status_code == 200
            new = await ready(second)
            assert new["pid"] != old["pid"]
            assert (await second.post(url + "/stop", headers=headers)).status_code == 409
            headers["X-Portal-Generation"] = new["management"]["generation"]
            assert (await second.post(url + "/stop", headers=headers)).status_code == 200
            assert (await state(second))["status"] == "stopped"
            events = (await second.get(url)).json()["events"]
            assert events[-1]["event"] == "STOPPED" and any(e["event"] == "RESTART" for e in events)
            lines = (await second.get(url + "/log")).json()["lines"]
            assert lines[-1].endswith(" STOPPED") and any(line.endswith(" READY") for line in lines)
            print("PASS restart_stale_action_shutdown_logs_and_history")
    finally:
        snapshot = manager.describe({"status": "stopped"})
        if snapshot["management"]["owned"]:
            manager.perform("stop", generation=snapshot["management"]["generation"])


def launchd_trial(root: Path) -> None:
    """Bootstrap only an ephemeral, isolated macOS user job. Never install a plist."""
    import httpx

    from app import monitor, registry
    from app.supervisor import Detached

    if sys.platform != "darwin" or os.getuid() == 0:
        raise RuntimeError("macOS user session required")
    local = root / ".local"
    directory = local / "config/services"
    service = registry.load(directory)["services"][0]
    manager = Detached(root, service, local)
    for name in ("app", "schemas"):
        (root / name).mkdir()
        for file in (BASE / name).glob("*.py" if name == "app" else "*.json"):
            shutil.copyfile(file, root / name / file.name)
    shutil.copyfile(BASE / "main.py", root / "main.py")
    (local / "config/portal.yaml").write_text("schema_version: 1\nmode: research\nroot: .\n")
    entry = root / service["cwd"] / "server.py"
    entry.write_text(
        SERVER.replace("HTTPServer((", "server = HTTPServer((").replace(
            ".serve_forever()",
            """
if os.path.isfile('first-completed'):
    server.serve_forever()
else:
    server.handle_request()
    with open('first-completed','x') as f:
        f.write('done')
""",
        )
    )
    policy = local / "config/management" / (SID + ".json")
    data = json.loads(policy.read_text())
    data.update(start_policy="always_on", execution_backend="launchd", restart_policy="always")
    policy.write_text(json.dumps(data))
    cli = [sys.executable, "-I", str(root / "main.py")]
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "TMPDIR")}
    subprocess.run([*cli, "trust-service", SID, "--approve"], check=True, env=env, cwd=root)
    path = Path(
        subprocess.check_output([*cli, "service-agent", SID], env=env, text=True, cwd=root).strip()
    )
    assert path.parent == manager.folder
    label = plistlib.loads(path.read_bytes())["Label"]
    domain = f"gui/{os.getuid()}"
    target = domain + "/" + label

    def job(*args: str) -> int:
        return subprocess.run(
            ["/bin/launchctl", *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode

    def probe(seconds: int, old: str = "") -> str:
        start = time.monotonic()
        while time.monotonic() - start < seconds:
            state = manager._state()
            if state.get("generation") and state["generation"] != old:
                proc = manager._owned(manager.trusted(), state)
                if proc and proc.pid == monitor._listener(service["port"], 2):
                    with httpx.Client(trust_env=False, timeout=2) as client:
                        assert client.get(service["url"] + "api/health").json() == {
                            "status": "ready"
                        }
                    return state["generation"]
            time.sleep(0.4)
        raise RuntimeError("Test job did not serve its registered loopback endpoint")

    if job("print", target) == 0:
        raise RuntimeError("Unexpected pre-existing user job")
    code = job("bootstrap", domain, str(path))
    if code:
        raise RuntimeError(f"Temporary launchd bootstrap returned {code}")
    try:
        first = probe(15)
        print("PASS launchd_user_bootstrap", flush=True)
        current = probe(90, first)
        print("PASS launchd_automatic_recovery", flush=True)
        manager.perform("stop", generation=current)
        assert job("kickstart", target) == 0
        time.sleep(3)
        assert manager._state()["paused"] and manager._state()["generation"] == current
        print("PASS launchd_manual_pause", flush=True)
    finally:
        code = job("bootout", target)
        state = manager._state()
        if manager._owned(manager.trusted(), state):
            manager.perform("stop", generation=state["generation"])
        assert code == 0 and job("print", target) != 0
        print("PASS launchd_temporary_job_removed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--prepare", type=Path)
    group.add_argument("--launchd", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare.absolute())
    else:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "fixture"
            prepare(root)
            if args.launchd:
                launchd_trial(root)
            else:
                asyncio.run(smoke(root))
