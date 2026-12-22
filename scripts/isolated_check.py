"""Exercise real lifecycle and demo checks without starting the installed portal."""

import asyncio
import shutil
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import Browser, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import api, registry, settings
from app.supervisor import Detached
from scripts import browser_check, live_services, rc2_browser, workflow_check

# The test entry point lives exclusively in a fresh synthetic installation.
# Both controller and child bind the same port and verify the exact same command.
BOOTSTRAP = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from app import api, control, service
from main import main
api.PORT = {port}
control.ORIGIN = api.URL = "http://127.0.0.1:{port}"
service.ENTRY = str(Path(__file__).resolve())
raise SystemExit(main())
"""


def demo(browser: Browser, directory: Path) -> None:
    """Run the seven original checks on real HTTP against a copied demo."""
    root = shutil.copytree(settings.DEMO, directory / "demo")
    with rc2_browser.viewer(browser, root), patch.object(browser_check, "BASE", api.URL + "/"):
        for check in (
            browser_check.empty_workspace,
            browser_check.navigation,
            browser_check.run_views,
            browser_check.files,
            browser_check.comparison,
            browser_check.graph_storage,
            browser_check.services,
        ):
            assert browser_check.check_ui(browser, check), check.__name__


def workflow(browser: Browser, directory: Path) -> None:
    """Use only the new installation and its own detached synthetic worker."""
    root = directory / "workspace"
    base = directory / "client"
    child_port = workflow_check.install(base, root)
    with socket.socket() as available:
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
        assert port >= 32768 and port != child_port
    url = f"http://127.0.0.1:{port}/"
    entry = base / "example_entry.py"
    entry.write_text(BOOTSTRAP.format(port=port))
    original = workflow_check.cli

    def cli(installation: Path, *args: str | Path) -> str:
        assert installation == base
        if args[0] not in ("start", "stop", "status"):
            return original(installation, *args)
        return subprocess.check_output(
            [sys.executable, "-I", str(entry), *args], cwd=base, text=True, timeout=60
        )

    local = base / ".local"
    service = registry.load(local / "config/services")["services"][0]
    manager = Detached(root, service, local)
    with (
        patch.object(workflow_check, "cli", cli),
        patch.object(workflow_check, "URL", url),
        patch.object(live_services, "control", lambda action: cli(base, action)),
    ):
        try:
            cli(base, "start")
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            errors = []
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if urlsplit(route.request.url).netloc
                    in {f"127.0.0.1:{port}", f"127.0.0.1:{child_port}"}
                    else route.abort()
                ),
            )
            workflow_check.research(page, base, root)
            workflow_check.service(page, base)
            assert not errors, errors
            page.context.close()
            signals = directory / "signals"
            signals.mkdir()
            checks = {}
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(asyncio.run, live_services.exercise(signals, checks)).result(timeout=50)
            assert len(checks) == 5 and set(checks.values()) == {"pass"}
            print("PASS real TCP", *checks)
        finally:
            cli(base, "stop")
            state = manager.describe({"status": "stopped"})
            if state["management"]["owned"]:
                manager.perform("stop", generation=state["management"]["generation"])
            assert not (local / "service.json").exists(), "Stopped portal still blocks updates"


def main() -> None:
    """Run from the checked out demo, never from an active personal profile."""
    if settings.MODE != "demo" or settings.PRIVATE or Path.cwd() != settings.PORTAL:
        raise SystemExit("Use a fresh demo checkout")
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            demo(browser, Path(tmp).resolve())
            workflow(browser, Path(tmp).resolve())
        finally:
            browser.close()


if __name__ == "__main__":
    main()
