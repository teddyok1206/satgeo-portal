"""Control only this portal process, checking PID reuse and command identity."""

import contextlib
import fcntl
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

import psutil
import uvicorn

from app import api, index, monitor, safe

STATE = index.CACHE.parent / "service.json"
ENTRY = str(index.PORTAL / "main.py")


def command(token: str) -> list[str]:
    """Construct a unique, local service command."""
    return [sys.executable, "-I", ENTRY, "_serve", token]


def _identity() -> tuple[psutil.Process, bytes] | None:
    """Return the verified portal and the exact receipt used to identify it."""
    try:
        receipt = safe.read_bytes(STATE.parent, STATE.name, 4096)
        data = json.loads(receipt)
        proc = psutil.Process(data["pid"])
        if (
            monitor.process_birth(proc) == data["started"]
            and proc.cmdline() == command(data["token"])
            and proc.uids().effective == os.getuid()
            and proc.exe() == os.path.realpath(sys.executable)
            and proc.cwd() == str(index.PORTAL)
            and os.getsid(proc.pid) == proc.pid
        ):
            return proc, receipt
    except (OSError, ValueError, TypeError, KeyError, psutil.Error):
        pass
    return None


def process() -> psutil.Process | None:
    """Recognize only our exact command with matching creation time."""
    owner = _identity()
    return owner[0] if owner else None


def matches_profile() -> bool:
    """Return whether a verified process belongs to this workspace profile."""
    if process() is None:
        return False
    try:
        record = json.loads(safe.read_bytes(STATE.parent, STATE.name, 4096))
        return record.get("profile") == index.CACHE.name
    except (OSError, ValueError, AttributeError):
        return False


def _write_receipt(record: dict[str, object]) -> None:
    """Atomically publish the service receipt to a fresh private inode."""
    tmp_name = f".{STATE.name}.{secrets.token_hex(8)}.tmp"
    with safe.directory(STATE.parent) as parent:
        fd = os.open(
            tmp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=parent,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(record, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp_name, STATE.name, src_dir_fd=parent, dst_dir_fd=parent)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name, dir_fd=parent)
            raise


def serve(token: str) -> int:
    """Start the local web server. Publish process identity for safe shutdown."""
    proc = psutil.Process()
    _write_receipt(
        dict(
            pid=os.getpid(),
            started=monitor.process_birth(proc),
            token=token,
            profile=index.CACHE.name,
        )
    )
    try:
        uvicorn.run(
            api.create_app(),
            host=api.HOST,
            port=api.PORT,
            proxy_headers=False,
            access_log=False,
            log_level="warning",
        )
    finally:
        if (owner := process()) is not None and owner.pid == proc.pid:
            STATE.unlink(missing_ok=True)
    return 0


def _start() -> int:
    if not (api.DIST / "index.html").is_file():
        print("웹 빌드가 없습니다. web에서 npm ci 후 npm run build를 실행하세요.")
        return 1
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((api.HOST, api.PORT))
    except OSError as exc:
        print(
            f"{api.URL} 바인딩 불가 (errno {exc.errno}) · 기존 서비스는 유지합니다.",
            file=sys.stderr,
        )
        return 1
    with safe.private_output(STATE.parent / "server.log") as log:
        child = subprocess.Popen(
            command(secrets.token_hex(16)),
            cwd=index.PORTAL,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    opener = build_opener(ProxyHandler({}))
    for _ in range(900):
        if child.poll() is not None:
            break
        if (proc := process()) and proc.pid == child.pid:
            with contextlib.suppress(OSError, ValueError):
                with opener.open(api.URL + "/api/health", timeout=0.35) as result:
                    if json.load(result).get("service") == "satgeo-portal" and child.poll() is None:
                        print(f"SATGEO Research Portal  {api.URL}/  (PID {proc.pid})")
                        return 0
        time.sleep(0.1)
    if child.poll() is None:
        child.terminate()
        child.wait(timeout=10)
    print("시작 실패 · .local/server.log와 18787 포트 권한을 확인하세요.", file=sys.stderr)
    return 1


def control(action: str) -> int:
    """Serialize competing start and stop requests without probing unrelated servers."""
    STATE.parent.mkdir(exist_ok=True, mode=0o700)
    with safe.private_output(STATE.parent / "service.lock") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        owner = _identity()
        if owner is None:
            if action == "start":
                return _start()
            print("PORTAL 중지 상태")
            return 0 if action == "stop" else 1
        proc, receipt = owner
        if action == "start" and not matches_profile():
            print(
                "실행 중인 포털의 프로필이 다릅니다. ./portal stop 후 시작하세요.", file=sys.stderr
            )
            return 1
        if action == "stop":
            try:
                proc.terminate()
                proc.wait(timeout=10)
                # Uvicorn may re-raise SIGTERM before serve() reaches its finally.
                # Under service.lock, retire only the generation we just waited for.
                with contextlib.suppress(FileNotFoundError):
                    if safe.read_bytes(STATE.parent, STATE.name, 4096) == receipt:
                        STATE.unlink(missing_ok=True)
            except psutil.NoSuchProcess:
                pass
            except (OSError, ValueError, psutil.Error):
                print("정상 중지를 확인할 수 없습니다.", file=sys.stderr)
                return 1
            print("PORTAL 중지")
        else:
            try:
                ports = [
                    c.laddr.port
                    for c in proc.net_connections(kind="tcp")
                    if c.status == psutil.CONN_LISTEN and c.laddr.ip == api.HOST
                ]
            except psutil.Error:
                ports = []
            if ports != [api.PORT]:
                print(
                    f"다른 포트 또는 시작 중인 PORTAL (PID {proc.pid}) · ./portal stop 후 ./start.sh"
                )
                return 1
            print(f"PORTAL 실행 중  {api.URL}/  (PID {proc.pid})")
        return 0
