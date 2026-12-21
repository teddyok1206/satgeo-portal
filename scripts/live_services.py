"""Exercise a private HTTP fixture across a verified PORTAL-only restart."""

import asyncio
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
OUT = BASE / ".local/screens"
FIXTURE = """
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/status":
            time.sleep(3)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"status":"ready"}')

with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    print(server.server_port, flush=True)
    server.serve_forever()
"""


def control(command: str) -> None:
    """Use only the portal CLI, which checks identity before sending signals."""
    subprocess.run([str(BASE / "portal"), command], cwd=BASE, check=True, timeout=60)


def fixture(root: Path) -> tuple[subprocess.Popen, dict[str, Any]]:
    """Bind the fixture to a system-assigned loopback port in its own cwd."""
    from app import registry

    script = root / "server.py"
    script.write_text(FIXTURE)
    proc = subprocess.Popen(
        [sys.executable, "-I", str(script)],
        cwd=root,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        port = int(proc.stdout.readline())
        data = yaml.safe_load((BASE / "templates/registry/system.yaml").read_text())
        service = data["services"][0]
        service.update(port=port, url=f"http://127.0.0.1:{port}/", cwd=root.name)
        (root / "example.yaml").write_text(yaml.safe_dump(data))
        return proc, registry.load(root)["services"][0]
    except BaseException:
        proc.terminate()
        proc.wait(5)
        raise


async def exercise(directory: Path, results: dict[str, Any]) -> None:
    """Run each assertion without touching an existing app or operational DB."""
    from app.monitor import Monitor

    proc, entry = fixture(directory)
    sid = entry["id"]

    async def read(**overrides: Any) -> dict[str, Any]:
        instance = Monitor(directory.parent, [{**entry, **overrides}])
        return (await instance.snapshot())[sid]

    try:
        ok = await read()
        assert ok["status"] == "running" and ok["verified"] and ok["pid"] == proc.pid, ok
        assert ok.get("responding") and ok["embed"] == "allowed"
        assert ok["memory_bytes"] and "latency_ms" in ok
        results["identity_and_health"] = "pass"
        wrong = await read(identity={"executable": "python", "argument": "other.py"})
        assert wrong["status"] == "unknown" and not wrong["verified"] and "pid" not in wrong
        results["wrong_listener"] = "pass"
        slow, fast = await asyncio.gather(read(health={"path": "/status"}, timeout=1), read())
        assert slow["status"] == "unreachable" and fast["status"] == "running"
        results["timeout_and_parallel_response"] = "pass"
        control("stop")
        assert proc.poll() is None and (await read())["status"] == "running"
        results["independent_of_portal"] = "pass"
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(5)
    assert (await read())["status"] == "stopped"
    results["stopped"] = "pass"


def main() -> None:
    """Leave the local portal running even if the isolated test fails."""
    from app import api, service

    OUT.mkdir(parents=True, exist_ok=True)
    checks: dict[str, Any] = {}
    report: dict[str, Any] = {"at": datetime.now(UTC).isoformat(), "fixture": checks}
    control("status")
    if not service.matches_profile():
        raise SystemExit("실행 프로필이 일치하지 않아 재시작 검사를 중지했습니다.")
    try:
        with tempfile.TemporaryDirectory(prefix="test-service-", dir=BASE / ".local") as tmp:
            asyncio.run(exercise(Path(tmp), checks))
    except Exception as exc:
        checks["failure"] = type(exc).__name__
        control("stop")
        print("격리 서비스 검증 실패", type(exc).__name__, file=sys.stderr)
    finally:
        control("start")
    with httpx.Client(base_url=api.URL, trust_env=False, timeout=12) as client:
        response = client.get("/api/services")
        response.raise_for_status()
        report["registry"] = {
            sid: {
                k: state[k]
                for k in ("status", "verified", "responding", "embed", "error")
                if k in state
            }
            for sid, state in response.json()["states"].items()
        }
    (OUT / "service-checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(
        "격리 서비스 검증",
        sum(v == "pass" for v in checks.values()),
        "/ 5 · .local/screens/service-checks.json",
    )
    if "failure" in checks:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
