"""Measure real HTTP and DOM readiness on bounded metadata-only workspaces."""

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import api, index


def measure(root: Path, count: int) -> None:
    """Use an ephemeral loopback port, a synthetic project and empty service list."""
    cache = root / "catalog.json"
    start = time.perf_counter()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        api.PORT = sock.getsockname()[1]
        api.URL = f"http://127.0.0.1:{api.PORT}"
        application = api.create_app(root, cache, registry_dir=None)
        server = uvicorn.Server(uvicorn.Config(application, log_level="warning", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(2400):
                if server.started:
                    break
                time.sleep(0.02)
            assert server.started
            startup = time.perf_counter() - start
            data = json.loads(cache.read_bytes())
            assert len(data["experiments"]) == count and not data["issues"]
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                page = browser.new_page(viewport={"width": 1600, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(type(error).__name__))
                start = time.perf_counter()
                page.goto(api.URL + "/#/experiments")
                expect(page.locator("table.research tbody tr")).to_have_count(50, timeout=20000)
                ready = time.perf_counter()
                page.get_by_placeholder("실험 ID, 제목, 데이터셋 검색").fill(f"SIM-{count - 1:05}")
                expect(page.locator("table.research tbody tr")).to_have_count(1)
                search = time.perf_counter()
                page.locator("table.research a code").click()
                expect(page.locator(".detail-header")).to_contain_text(f"SIM-{count - 1:05}")
                page.goto(api.URL + "/#/outputs")
                page.get_by_placeholder("결과 파일, 실험 ID 검색").fill("DEMO-002")
                expect(page.locator(".file-list a").first).to_be_visible()
                page.goto(api.URL + "/#/compare?a=demo/DEMO-001&b=demo/DEMO-002")
                expect(page.locator(".pictures img")).to_have_count(2)
                t = time.perf_counter()
                page.goto(api.URL + "/#/graph?node=experiment:demo/DEMO-002")
                expect(page.locator('g[data-id="experiment:demo/DEMO-002"]')).to_be_visible(
                    timeout=15000
                )
                elapsed = time.perf_counter() - t
                shown = page.locator("g[data-id]").count()
                assert 0 < shown <= 600 and not errors
                browser.close()
            print(
                json.dumps(
                    dict(
                        count=count,
                        startup_s=round(startup, 3),
                        list_ms=round((ready - start) * 1000, 2),
                        filter_ms=round((search - ready) * 1000, 2),
                        graph_ms=round(elapsed * 1000, 2),
                        rendered_nodes=shown,
                    )
                ),
                flush=True,
            )
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


if __name__ == "__main__":
    os.nice(12)
    with tempfile.TemporaryDirectory() as directory:
        study = Path(directory).resolve() / "workspace"
        shutil.copytree(index.PORTAL / "demo", study)
        for total in (100, 1000, 10000):
            for n in range(2, total):
                slug = f"lab-{n % 30:02}"
                folder = study / "projects" / slug / "experiments" / f"SIM-{n:05}_trace"
                if not folder.exists():
                    folder.mkdir(parents=True)
                    (folder / "experiment.yaml").write_text(
                        f'schema_version: "1.0"\nproject_id: {slug}\nseries_id: SIM\nexperiment_id: SIM-{n:05}\ntitle: Synthetic sample {n}\nstatus: planned\n'
                    )
            measure(study, total)
