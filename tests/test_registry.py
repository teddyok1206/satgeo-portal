"""Registration, service API and event-log boundaries on isolated fixtures."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
import yaml

from app import api, registry

TEMPLATES = registry.PORTAL / "templates/registry"


def test_registry_and_isolated_templates() -> None:
    registry.SCHEMA.check_schema(registry.SCHEMA.schema)
    assert registry.load(None) == {"applications": [], "services": []}
    registered = registry.load(TEMPLATES)
    assert len(registered["services"]) == 3
    assert {app["kind"] for app in registered["applications"]} == {"system", "simulation"}


@pytest.mark.parametrize(
    "patch",
    [
        {"port": 18787},
        {"host": "public.invalid"},
        {"port": 19003},
        {"url": "http://localhost:19001/../"},
        {"permissions": ["start"]},
        {"cwd": "../data"},
        {"cwd": "/tmp"},
        {"command": "do not run"},
        {"dependencies": ["unregistered"]},
        {"application_id": "conflict"},
        {"health": {"path": "/admin"}},
        {"type": "api"},
        {"capabilities": ["open"]},
        {"description": "secret=abc"},
        {
            "identity": {
                "argument": "worker",
                "executable": "python",
                "pid_file": "projects/example/bad.pid",
            }
        },
    ],
)
def test_block_untrusted_registry(tmp_path: Path, patch: dict) -> None:
    data = yaml.safe_load((TEMPLATES / "system.yaml").read_text())
    data["services"][0].update(patch)
    (tmp_path / "system.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        registry.load(tmp_path.resolve())


def test_no_registration_collisions_or_links(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    for name in ("a", "b"):
        (root / (name + ".yaml")).write_text((TEMPLATES / "system.yaml").read_text())
    with pytest.raises(ValueError):
        registry.load(root)
    (root / "b.yaml").write_text(
        (TEMPLATES / "simulation.yaml").read_text().replace("19002", "19001")
    )
    with pytest.raises(ValueError):
        registry.load(root)
    (root / "b.yaml").unlink()
    (root / "b.yaml").symlink_to(TEMPLATES / "service.yaml")
    with pytest.raises(ValueError):
        registry.load(root)


def test_opt_in_events(tmp_path: Path) -> None:
    folder = tmp_path.resolve() / "service-logs"
    folder.mkdir()
    path = folder / "example-worker.txt"
    good = "2026-12-20T16:02:13Z INFO READY"
    path.write_text((good + "\n") * 30 + "password=hide\n" + good + " token=abc\n")
    service = {"id": "example-worker", "capabilities": []}
    with pytest.raises(PermissionError):
        registry.log_lines(service, folder.parent)
    service["capabilities"] = ["logs"]
    assert registry.log_lines(service, folder.parent) == [good] * 20
    path.write_bytes(b"0" * 65537)
    with pytest.raises(ValueError):
        registry.log_lines(service, folder.parent)


def test_registry_failure_isolated_and_no_control_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    (root / "bad.yaml").write_text("bad: [")

    async def snapshot(self, refresh=False):
        return {"test": {"verified": False, "refresh": refresh}}

    monkeypatch.setattr("app.monitor.Monitor.snapshot", snapshot)

    async def check(directory):
        app = api.create_app(root, root / "cache.json", directory)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=api.URL
        ) as browser:
            assert (await browser.get("/api/catalog")).status_code == 200
            assert (await browser.post("/api/services")).status_code == 405
            assert (await browser.get("/api/services/foreign/verify")).status_code == 404
            assert (await browser.get("/api/services/example-system-web/log")).status_code == 404
            assert (await browser.get("/api/services/test/start")).status_code == 404
            result = (await browser.get("/api/services?refresh=true")).json()
            assert result["states"]["test"]["refresh"]
            csp = (await browser.get("/")).headers["content-security-policy"]
            assert "frame-ancestors 'none'" in csp
            if directory == root:
                assert result["error"] and "frame-src 'none'" in csp
            else:
                assert "http://127.0.0.1:19001" in csp and ":19002" in csp and ":19003" not in csp
                assert "launch_script" not in json.dumps(result)

    asyncio.run(check(root))
    asyncio.run(check(TEMPLATES))
