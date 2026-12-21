"""Check external modules and profile recovery in two isolated synthetic installs."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
import yaml
from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def _install(path: Path) -> None:
    """Use source and dependency locks only. Never copy .local or generated files."""
    path.mkdir()
    for item in (
        "main.py",
        "VERSION",
        "web/package.json",
        "web/package-lock.json",
        "web/tsconfig.json",
    ):
        (path / item).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / item, path / item)
    for folder in ("app", "schemas", "views", "web/src", "web/scripts"):
        shutil.copytree(
            ROOT / folder,
            path / folder,
            ignore=shutil.ignore_patterns(
                "__pycache__", ".registered", "registry.generated.ts", ".DS_Store"
            ),
        )


def _portal(path: Path, *args: str) -> str:
    """Use the caller's PORTAL Python without loading another environment."""
    return subprocess.check_output([sys.executable, "-I", "main.py", *args], cwd=path, text=True)


def _prepare(data: Path) -> None:
    """Compose four View layers without patching the portal."""
    shutil.copytree(ROOT / "demo", data)
    project = data / "projects/demo"
    (project / "view.yaml").write_text("""schema_version: 1
tabs:
  - id: summary
    title: Project
    panels:
      - id: count
        module: metric-count
        inputs: {metrics: metrics}
""")
    (project / "series/DEMO/view.yaml").write_text("""schema_version: 1
tabs:
  - id: paired
    title: Series
    panels:
      - id: match
        module: image-comparison
        inputs: {left: "artifact://curve", right: "artifact://reference.svg"}
""")
    exp = project / "experiments/DEMO-002_curve"
    (exp / "view.yaml").write_text("""schema_version: 1
tabs:
  - id: summary
    title: Experiment
    panels:
      - id: chart
        module: time-series
        inputs: {file: "artifact://values.csv"}
      - id: explorer
        module: artifact-preview
        inputs: {file: "artifact://values.csv"}
      - id: report
        module: artifact-preview
        inputs: {file: "artifact://notes.md"}
""")
    run = exp / "runs/r02"
    Image.new("L", (3200, 400)).save(run / "small.png")
    record = yaml.safe_load((run / "run.yaml").read_text())
    record["artifacts"].append({"path": "small.png", "kind": "figure"})
    (run / "run.yaml").write_text(yaml.safe_dump(record, allow_unicode=True))
    (run / "view.yaml").write_text("""schema_version: 1
tabs:
  - id: summary
    title: Run
    panels:
      - id: dimensions
        module: image-viewer
        inputs: {image: "artifact://small.png"}
        position: 0
      - id: count
        config: {title: Count}
      - id: broken
        module: metric-count
        inputs: {metrics: metrics}
        config: {title: Unavailable}
""")


def _recover(temp: Path, target: Path) -> None:
    first = temp / "first"
    _install(first)
    _install(target)
    source = shutil.copytree(ROOT / "templates/module", temp / "metric-count")
    renderer = source / "index.tsx"
    renderer.write_text(
        renderer.read_text()
        .replace(
            "{inputs}: ModuleProps) {",
            "{inputs, config, motion}: ModuleProps) {\n  if(config.title==='Unavailable') throw Error('Fixture');",
        )
        .replace("<p>", '<p data-policy={motion?.level} data-duration={motion?.duration("fast")}>')
    )
    data = temp / "samples"
    _prepare(data)
    archive = temp / "personal.zip"
    _portal(first, "configure", "--root", str(data))
    digest = _portal(first, "module-check", str(source)).split()[-1]
    _portal(first, "module-register", str(source), "--trust", digest)
    assert "metric-count" in json.loads(_portal(first, "modules"))
    _portal(first, "personal-export", str(archive))
    shutil.rmtree(source)
    relocated = temp / "relocated"
    data.rename(relocated)
    _portal(target, "personal-check", str(archive))
    args = ("personal-import", str(archive), "--root", str(relocated))
    _portal(target, *args)
    assert not (target / ".local").exists()
    _portal(target, *args, "--apply")
    assert "metric-count" not in json.loads(_portal(target, "modules"))
    _portal(target, "module-enable", "metric-count", "--trust", digest)
    effective = json.loads(_portal(target, "inspect-view", "demo/DEMO-002", "--run", "r02"))
    assert [s["scope"] for s in effective["sources"]] == [
        "portal",
        "project",
        "series",
        "experiment",
        "run",
    ]
    print("PASS export, relocated import, trust reset, explicit reactivation and five View layers")


def _browse(url: str) -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1600, height=1000))
            errors = []
            page.on("pageerror", lambda error: errors.append(type(error).__name__))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if urlsplit(route.request.url).netloc == urlsplit(url).netloc
                    else route.abort()
                ),
            )
            page.goto(url + "/#/experiments/demo/DEMO-002?run=r02&tab=view:summary")
            expect(page.locator("[data-panel=broken] [data-panel-error]")).to_be_visible()
            panel = page.locator('[data-module="metric-count"][data-panel=count]')
            expect(panel.locator("h3")).to_have_text("Count")
            expect(panel.locator("p")).to_contain_text("2개")
            expect(panel.locator("p")).to_have_attribute("data-policy", "subtle")
            expect(panel.locator("p")).to_have_attribute("data-duration", "120")
            page.goto(url + "/#/settings")
            page.locator('input[name="motion"][value="off"]').check()
            page.go_back()
            expect(panel.locator("p")).to_have_attribute("data-duration", "0")
            expect(page.locator("[data-pixels]")).to_contain_text("3200 × 400")
            page.locator("[data-viewport]").hover()
            expect(page.locator("[data-pixels]")).to_contain_text("x ")
            expect(page.locator("[data-time-value]")).to_be_visible()
            page.locator('[aria-label="시계열 측정점"]').press("End")
            expect(page.locator("[data-panel=report] article")).to_be_visible()
            expect(page.locator("[data-panel=explorer] table")).to_be_visible()
            page.goto(url + "/#/experiments/demo/DEMO-002?run=r01&tab=view:paired")
            expect(page.locator("[data-viewport]")).to_have_count(2)
            assert not errors
            print(
                "PASS Chrome external module, isolated renderer exception, raster coordinates, time series, CSV, Markdown and paired images"
            )
        finally:
            browser.close()


def _serve(target: Path) -> None:
    """Use a synthetic root and an ephemeral loopback port in this test process only."""
    sys.path.insert(0, str(target))
    from app import api, index

    assert index.ROOT == target.parent / "relocated"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        api.PORT = sock.getsockname()[1]
        api.URL = f"http://127.0.0.1:{api.PORT}"
        index.rebuild()
        server = uvicorn.Server(
            uvicorn.Config(api.create_app(), log_level="warning", access_log=False)
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            _browse(api.URL)
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def main() -> None:
    """Build only in an isolated temporary checkout using the local npm cache."""
    os.environ.pop("SATGEO_ROOT", None)
    with tempfile.TemporaryDirectory(prefix="portal-extensions-") as tmp:
        root = Path(tmp).resolve()
        target = root / "second"
        _recover(root, target)
        subprocess.run(
            [
                "npm",
                "ci",
                "--offline",
                "--ignore-scripts",
                "--no-fund",
                "--no-audit",
                "--include=dev",
            ],
            cwd=target / "web",
            check=True,
        )
        subprocess.run(["npm", "run", "build"], cwd=target / "web", check=True)
        _serve(target)


if __name__ == "__main__":
    main()
