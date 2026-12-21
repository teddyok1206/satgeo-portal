"""Exercise real portal and managed child restarts using only an isolated install."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import psutil
from PIL import Image
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.managed_check import SID, prepare  # noqa: E402

URL = "http://127.0.0.1:18787/"


def cli(base: Path, *args: str | Path) -> str:
    """Run the same offline entrypoint as the shell wrapper using PORTAL Python."""
    return subprocess.check_output(
        [sys.executable, "-I", "main.py", *args],
        cwd=base,
        text=True,
        env={k: v for k, v in os.environ.items() if k != "SATGEO_ROOT"},
    ).strip()


def install(base: Path, root: Path) -> int:
    """Copy public source and a clean UI build to an empty test installation."""
    base.mkdir()
    for name in ("main.py", "VERSION"):
        shutil.copyfile(ROOT / name, base / name)
    for directory in ("app", "views", "schemas", "web/dist", "web/src/modules"):
        shutil.copytree(
            ROOT / directory,
            base / directory,
            ignore=shutil.ignore_patterns("__pycache__", ".registered", ".DS_Store"),
        )
    prepare(root)
    cli(base, "configure", "--root", root)
    config = base / ".local/config"
    for area in ("services", "management"):
        shutil.copytree(root / ".local/config" / area, config / area)
    (config / "discovery.yaml").write_text("schema_version: 1\ninterval: 1\ndebounce: 0.2\n")
    cli(base, "trust-service", SID, "--approve")
    return int(json.loads((config / "management" / (SID + ".json")).read_text())["arguments"][-1])


def research(page: Page, base: Path, root: Path) -> None:
    """Create a project while the catalog is open, then follow a cited result."""
    project = root / "projects/sample"
    page.goto(URL + "#/experiments")
    expect(page.get_by_placeholder("실험 ID, 제목, 데이터셋 검색")).to_be_visible()
    cli(base, "init-project", project, "--title", "Synthetic project")
    cli(base, "init-series", project / "series/OBS", "--title", "Synthetic series")
    assert cli(base, "next-id", project, "--series-id", "OBS") == "OBS-001"
    for n in (1, 2):
        name = cli(
            base,
            "allocate-experiment",
            project,
            "--series-id",
            "OBS",
            "--slug",
            "trial",
            "--title",
            f"Trial {n}",
        )
        experiment = project / "experiments" / name
        run = experiment / "runs/r01"
        cli(base, "init-run", run)
        cli(base, "set-status", run, "running")
        cli(base, "add-dataset", run, "samples-v1")
        (run / "config.yaml").write_text(f"samples: {n}\n")
        (run / "metrics.json").write_text(
            json.dumps(
                {"loss": {"value": n, "direction": "min", "unit": "m", "condition": "validation"}}
            )
        )
        Image.new("RGB", (32, 16), (n * 100, 24, 86)).save(run / "plot.png")
        cli(base, "add-artifact", run, "plot.png", "--artifact-id", "plot", "--kind", "figure")
        cli(base, "attach-files", run, "--metrics", "--config")
        cli(base, "set-status", run, "completed", "--expected", "running")
        cli(base, "set-status", experiment, "completed")
        cli(base, "validate", experiment)
    expect(page.locator("main table a code")).to_have_count(2, timeout=15000)
    expect(page.locator("table.research")).to_contain_text("OBS-002")
    # The first snapshot can contain a running experiment. Comparison intentionally
    # holds the selected snapshot, so wait for both completion publications here.
    expect(page.locator('table.research .status[data-state="completed"]')).to_have_count(
        2, timeout=15000
    )
    page.goto(URL + "#/compare?a=sample/OBS-001&b=sample/OBS-002")
    expect(page.locator(".pictures img")).to_have_count(2)
    expect(page.locator("main")).to_contain_text("악화")
    page.locator(".pictures button.figure").first.click()
    expect(page.locator("dialog:modal")).to_be_visible()
    (project / "publications.yaml").write_text("""schema_version: 1
publications:
  - id: example
    title: Comparison note
    kind: manuscript
    funded_projects: [study]
    sources:
      - {experiment_id: OBS-002, run_id: r01, artifact_id: plot, figure: Figure 1}
      - {experiment_id: OBS-001}
  - id: talk
    title: Example talk
    kind: presentation
    sources:
      - {experiment_id: OBS-002, run_id: r01, artifact_id: plot, figure: Slide 3}
""")
    expect(page.locator("[data-refresh-ready]")).to_be_attached(timeout=15000)
    expect(page.locator("dialog:modal")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("[data-refresh-ready]").click()
    page.goto(URL + "#/outputs")
    cards = page.locator("[data-publications] details")
    expect(cards).to_have_count(2)
    cards.first.locator("summary").click()
    cards.first.get_by_text("원본 · plot").click()
    expect(page.locator("main img").first).to_be_visible()
    assert "OBS-002" in page.url and "run=r01" in page.url
    page.get_by_role("button", name="즐겨찾기", exact=True).click()
    page.goto(URL + "#/experiments/sample/OBS-001")
    expect(page.locator(".open-tabs a")).to_have_count(2)
    page.reload()
    expect(page.locator('nav[aria-label="즐겨찾기"]')).to_contain_text("OBS-002")
    page.goto(URL + "#/experiments/sample/OBS-002?run=r01&tab=config")
    expect(page.locator("main")).to_contain_text("samples-v1")
    data = page.request.get(URL + "api/catalog").json()
    assert not data["issues"]
    assert (
        len(
            [
                e
                for e in data["graph"]["edges"]
                if e.get("evidence") == "publications.yaml" and e["type"] == "derived_from"
            ]
        )
        == 2
    )
    print(
        "PASS offline producer, auto-discovery, comparison, pending refresh, tabs, favorites, shared figure lineage",
        flush=True,
    )


def service(page: Page, base: Path) -> None:
    """Authenticate, start in the browser, restart the portal and reconnect."""
    endpoint = URL + "api/services/" + SID + "/verify"

    def ready(previous: int | None = None) -> dict:
        for _ in range(80):
            state = page.request.get(endpoint).json()
            if (
                state["status"] == "running"
                and state["management"]["owned"]
                and state["pid"] != previous
            ):
                return state
            time.sleep(0.15)
        raise RuntimeError("Child failed readiness")

    def action(name: str) -> None:
        with page.expect_response(
            lambda r: r.url == URL + "api/control/" + SID + "/" + name
        ) as pending:
            page.locator(f'[data-control="{name}"]').click()
        assert pending.value.ok, (name, pending.value.status)

    page.goto(URL + "#/simulations/example-simulation")
    page.locator("[data-control-key]").fill(cli(base, "control-key"))
    action("start")
    before = ready()
    expect(page.locator('[data-control="start"]')).to_have_count(0)
    page.locator('[data-action="open-app"]').click()
    expect(page.frame_locator("iframe").locator("main")).to_have_text("Fixture ready")
    page.locator('[data-action="close-app"]').click()
    page.goto("about:blank")
    cli(base, "stop")
    assert psutil.Process(before["pid"]).is_running()
    cli(base, "start")
    current = ready()
    assert (current["pid"], current["started_at"]) == (before["pid"], before["started_at"])
    page.goto(URL + "#/services/" + SID)
    page.locator("[data-control-key]").fill(cli(base, "control-key"))
    action("restart")
    newer = ready(before["pid"])
    assert newer["pid"] != before["pid"]
    expect(page.locator("[data-service-detail]")).to_contain_text(str(newer["pid"]))
    expect(page.locator('[data-control="stop"]')).to_be_enabled()
    action("stop")
    expect(page.locator('[data-control="start"]')).to_be_enabled()
    page.locator("[data-control-log]").click()
    expect(page.locator("[data-control-lines]")).to_be_visible()
    page.locator("[data-control-history]").click()
    expect(page.locator("[data-control-events]")).to_contain_text("종료 확인")
    assert page.request.get(endpoint).json()["status"] == "stopped"
    print(
        "PASS authenticated UI launch, embedded app, portal process restart, same child, restart, shutdown and history",
        flush=True,
    )


def main() -> None:
    """Refuse a busy port. Never touch a running installation or a user service."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 18787))
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        root, base = work / "study", work / "software"
        port = install(base, root)
        cli(base, "start")
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                page = browser.new_page(viewport={"width": 1600, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(type(error).__name__))
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if urlsplit(route.request.url).netloc
                        in {"127.0.0.1:18787", f"127.0.0.1:{port}"}
                        else route.abort()
                    ),
                )
                research(page, base, root)
                service(page, base)
                assert not errors, errors
                browser.close()
        finally:
            cli(base, "stop")
            from app import registry
            from app.supervisor import Detached

            local = base / ".local"
            descriptor = registry.load(local / "config/services")["services"][0]
            manager = Detached(root, descriptor, local)
            state = manager.describe({"status": "stopped"})
            if state["management"]["owned"]:
                manager.perform("stop", generation=state["management"]["generation"])


if __name__ == "__main__":
    main()
