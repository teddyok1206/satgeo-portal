"""Check bookmarks, evidence, state retention and a synthetic system on loopback."""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import uvicorn
import yaml
from playwright.sync_api import Browser, Page, expect, sync_playwright

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from app import api, index, settings  # noqa: E402
from scripts import live_services  # noqa: E402

DETAIL = "#/experiments/demo/DEMO-002?run=r02&tab=view:curves"
EXP = "projects/demo/experiments/DEMO-002_curve"


@contextmanager
def viewer(browser: Browser, root: Path, registry: Path | None = None) -> Iterator[Page]:
    """Bind a test-only socket before creating the server. Never contact user apps."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        api.PORT = sock.getsockname()[1]
        assert api.PORT >= 32768
        api.URL = f"http://127.0.0.1:{api.PORT}"
        server = uvicorn.Server(
            uvicorn.Config(
                api.create_app(root, root / "catalog.json", registry),
                log_level="error",
                access_log=False,
            )
        )
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                threading.Event().wait(0.02)
            page = browser.new_page(
                viewport={"width": 1440, "height": 900}, locale="ko-KR", service_workers="block"
            )
            page.set_default_timeout(7000)
            errors = []
            page.on("pageerror", lambda err: errors.append(type(err).__name__))
            try:
                yield page
                assert not errors, errors
            finally:
                page.context.close()
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def _refresh(page: Page) -> None:
    button = page.locator("[data-refresh-ready]")
    expect(button).to_be_visible(timeout=15000)
    with page.expect_response(api.URL + "/api/catalog"):
        button.click()
    expect(button).to_have_count(0)


def retention(browser: Browser, root: Path, count: int, bound: int = 0) -> None:
    """Reproduce workspace resets at both summary boundaries."""
    for n in range(2, count):
        f = root / "projects/lab/experiments" / f"OBS-{n:04}"
        f.mkdir(parents=True)
        (f / "experiment.yaml").write_text(
            f'schema_version: "1.0"\nproject_id: lab\nseries_id: OBS\nexperiment_id: {f.name}\ntitle: Test\nstatus: planned\n'
        )
    with viewer(browser, root) as page:
        cache = root / "catalog.json"
        if bound:
            # Pad the snapshot with valid JSON whitespace to exact wire sizes.
            data = cache.read_bytes()
            assert len(data) < bound
            cache.write_bytes(data.ljust(bound))
        data = page.request.get(
            api.URL + "/api/catalog", headers={"X-Portal-Mode": "summary"}
        ).json()
        compact = data.get("compact", False)
        assert len(data["experiments"]) == count
        assert compact == (count > 500 or bound > 1_000_000)
        page.goto(api.URL + "/" + DETAIL)
        img = page.locator("[data-module=image-viewer]")
        img.locator("[data-action=zoom-in]").click()
        vp = img.locator("[data-viewport]")
        bar = page.locator("[data-module=interactive-plot] [data-metric=mae]")
        bar.click()
        expect(vp).to_have_attribute("data-zoom", "1.5")
        expect(bar).to_have_attribute("aria-pressed", "true")
        main = page.locator("main")
        main.evaluate("m=>m.scrollTop=115")

        def state() -> tuple:
            return (
                vp.get_attribute("data-zoom"),
                bar.get_attribute("aria-pressed"),
                main.evaluate("m=>m.scrollTop"),
            )

        initial = state()
        assert initial[2] > 0
        with page.expect_response(api.URL + "/api/index", timeout=12000):
            data = json.loads(cache.read_bytes())
            data["indexed_at"] = "2030-01-01T00:00:00.000000+00:00"
            staged = root / "next.json"
            staged.write_bytes(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode().ljust(bound)
            )
            os.replace(staged, cache)
        expect(page.locator("[data-refresh-ready]")).to_be_visible(timeout=10000)
        assert state() == initial
        _refresh(page)
        if compact:
            page.wait_for_function(
                "()=>performance.getEntriesByType('resource').filter(e=>e.name.includes('/api/section?')).length>=2"
            )
        page.evaluate(
            "()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))"
        )
        after = state()
        print("retention", count, bound, compact, initial, after, flush=True)
        assert after == initial
        path = root / EXP / "runs/r02/curve.svg"
        path.write_bytes(path.read_bytes() + b" ")
        index.rebuild(root, cache)
        _refresh(page)
        expect(page.locator("[data-revision-changed]")).to_be_visible()
        print("PASS changed revision notice", flush=True)


def git_facts(browser: Browser, root: Path) -> None:
    exp = root / EXP
    manifest = exp / "experiment.yaml"
    with manifest.open("a") as out:
        out.write("git_commit: aaaa\nworking_tree_dirty: false\nenvironment: reference-env\n")
    with viewer(browser, root) as page:
        run = exp / "runs/r02/run.yaml"
        raw = run.read_text()
        for commit in ("aaaa", "bbbb"):
            for value, expected in [(None, "미기록"), (False, "변경 없음"), (True, "변경 있음")]:
                run.write_text(
                    raw
                    + f"\ngit_commit: {commit}\n"
                    + ("" if value is None else f"working_tree_dirty: {str(value).lower()}\n")
                )
                index.rebuild(root, root / "catalog.json")
                page.goto(api.URL + "/#/outputs?publication=manuscript%3Ademo%2Fexample-paper")
                page.reload()
                page.locator("[data-publications] details").first.locator(
                    "a", has_text="원본"
                ).first.click()
                expect(page.locator(".detail-header")).to_be_visible()
                props = page.locator(".right-pane")
                expect(props).to_contain_text(commit)
                expect(props).to_contain_text("실험 공통")
                expect(props.locator("[data-git-state]")).to_have_text(expected)
                page.goto(api.URL + "/#/compare?a=demo/DEMO-001&b=demo/DEMO-002&rb=r02")
                expect(page.locator("[data-run-evidence]").last).to_contain_text(expected)
                expect(page.locator("[data-run-evidence]").last).to_contain_text(commit)
        print(
            "PASS git commit and working tree 6 combinations, publication, comparison", flush=True
        )


def _study_path(root: Path, *args: str | Path) -> str:
    return subprocess.check_output(
        [sys.executable, "-I", "main.py", *args],
        env=dict(os.environ, SATGEO_ROOT=str(root)),
        text=True,
    ).strip()


def journey(browser: Browser, root: Path) -> None:
    """Publish, reorder, move, replace, restore, and follow a saved Figure bookmark."""
    project = root / "projects/trial"
    with viewer(browser, root) as page:
        page.goto(api.URL + "/#/experiments")
        _study_path(root, "init-project", project, "--title", "Trial")
        _study_path(root, "init-series", project / "series/OBS", "--title", "Series")
        folder = _study_path(
            root,
            "allocate-experiment",
            project,
            "--series-id",
            "OBS",
            "--title",
            "Night",
            "--slug",
            "night",
        )
        exp = project / "experiments" / folder
        run = exp / "runs/r01"
        _study_path(root, "init-run", run)
        path = run / "curve.svg"
        shutil.copyfile(root / EXP / "runs/r02/curve.svg", path)
        _study_path(
            root, "add-artifact", run, "curve.svg", "--artifact-id", "curve", "--kind", "figure"
        )
        uid = yaml.safe_load((exp / "experiment.yaml").read_text()).get("experiment_uid")
        ref = dict(experiment_id="OBS-001", run_id="r01", artifact_id="curve", figure="Figure 1")
        if uid:
            ref.update(
                source_id="curve-proof",
                experiment_uid=uid,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        pub = project / "publications.yaml"
        second = {
            "experiment_id": "DEMO-002",
            "project_id": "demo",
            "figure": "Fig B",
            "run_id": "r02",
            "artifact_id": "curve",
        }

        def publish(sources: list) -> None:
            pub.write_text(
                yaml.safe_dump(
                    dict(
                        schema_version=1,
                        publications=[
                            dict(id="paper", kind="manuscript", title="Trial", sources=sources)
                        ],
                    )
                )
            )

        publish([ref, second])
        expect(page.locator("table.research")).to_contain_text("OBS-001", timeout=18000)
        page.locator("table.research a code", has_text="OBS-001").click()
        expect(page.locator(".right-pane")).to_contain_text("r01")

        def node() -> str:
            data = page.request.get(api.URL + "/api/catalog").json()
            return next(
                n["id"]
                for n in data["graph"]["nodes"]
                if n["id"].startswith("figure:manuscript:trial/paper/") and n["label"] == "Figure 1"
            )

        prefix = api.URL + "/#/graph?node="
        saved = prefix + quote(node(), safe="")

        def visit(ok: bool = True) -> None:
            page.goto(saved)
            page.reload()
            if ok:
                link = page.locator(".node-heading a", has_text="상세 열기")
                expect(link).to_have_attribute("href", re.compile(".*trial/OBS-001.*"))
                link.click()
                expect(page.locator("main img").first).to_be_visible()
                assert "run=r01" in page.url
            else:
                expect(page.locator("[data-unresolved-node]")).to_be_visible()
                expect(page.locator(".node-heading")).to_have_count(0)

        visit()
        publish([second, ref])
        index.rebuild(root, root / "catalog.json")
        visit()
        publish([dict(second, figure="Intro"), second, ref])
        index.rebuild(root, root / "catalog.json")
        visit()
        exp.rename(root / "away")
        assert _study_path(root, "next-id", project, "--series-id", "OBS") == "OBS-002"
        index.rebuild(root, root / "catalog.json")
        visit(False)
        (root / "away").rename(exp)
        index.rebuild(root, root / "catalog.json")
        visit()
        initial = path.read_bytes()
        path.write_bytes(initial + b" ")
        index.rebuild(root, root / "catalog.json")
        visit(False)
        path.write_bytes(initial)
        index.rebuild(root, root / "catalog.json")
        visit()
        publish([second])
        index.rebuild(root, root / "catalog.json")
        visit(False)
        page.goto(prefix + quote("figure:manuscript:trial/paper/0", safe=""))
        expect(page.locator("[data-unresolved-node]")).to_be_visible()
        print(
            "PASS automatic discovery, run, figure, reorder, insertion, relocation, replacement, recovery, deletion and old URL",
            flush=True,
        )


def shell(browser: Browser, root: Path) -> None:
    """Exercise an inert local shell. No production application or collector is loaded."""
    reg = root / "simulated"
    reg.mkdir()
    html = """
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Test</title><main><h1>Receiver ready</h1><div>Map placeholder</div></main>")
            return
        self.send_response(200)"""
    with patch.object(
        live_services,
        "FIXTURE",
        live_services.FIXTURE.replace("        self.send_response(200)", html),
    ):
        worker, service = live_services.fixture(reg)
    try:
        with viewer(browser, root, reg) as page:
            page.goto(api.URL + "/#/systems/example-system")
            button = page.locator("[data-action=open-app]")
            expect(button).to_be_enabled()
            button.click()
            frame = page.frame_locator("iframe")
            expect(frame.locator("main h1")).to_contain_text("ready")
            assert page.frames[-1].url == service["url"]
            page.locator("[data-action=maximize]").click()
            page.locator("[data-action=restore]").click()
            page.locator("[data-action=app-refresh]").click()
            expect(frame.locator("main h1")).to_contain_text("ready")
            worker.terminate()
            worker.wait(5)
            page.locator("[data-action=retry]").first.click()
            expect(page.locator("iframe")).to_have_count(0)
            expect(button).to_be_disabled()
            expect(page.locator("[data-action=retry]").first).to_be_visible()
            print(
                "PASS synthetic system shell, maximize, restore, refresh and offline fallback",
                flush=True,
            )
    finally:
        if worker.poll() is None:
            worker.terminate()
            worker.wait(5)


def main() -> int:
    if settings.PRIVATE or settings.ADAPTER or settings.SERVICES:
        raise SystemExit("Use a fresh isolated demo checkout")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        failures = 0
        for check, params in [
            (retention, (2,)),
            (retention, (500,)),
            (retention, (501,)),
            (retention, (2, 1000000)),
            (retention, (2, 1000001)),
            (git_facts, ()),
            (journey, ()),
            (shell, ()),
        ]:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    root = shutil.copytree(settings.DEMO, Path(tmp).resolve() / "root")
                    check(browser, root, *params)
            except Exception as exc:
                failures += 1
                frame = exc.__traceback__
                while (
                    frame
                    and frame.tb_next
                    and frame.tb_next.tb_frame.f_code.co_filename == __file__
                ):
                    frame = frame.tb_next
                print(
                    "FAIL",
                    check.__name__,
                    params,
                    type(exc).__name__,
                    frame.tb_lineno if frame else 0,
                    str(exc)[:155],
                    flush=True,
                )
        browser.close()
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
