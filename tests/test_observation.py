"""Read-only integration profile boundaries, without any real service or listener."""

import asyncio
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from app import api, monitor, observation, registry


def test_viewer_is_frozen_and_denies_authority(tmp_path: Path) -> None:
    """Never inherit launch permissions, even when the caller asks for a refresh."""
    root = tmp_path.resolve()
    folder = root / "services"
    shutil.copytree(registry.PORTAL / "templates/registry", folder)
    entries = registry.load(folder)["services"]
    rules = {s["id"]: {"mode": "blocked"} for s in entries}
    profile = dict(
        version=1,
        process_root=str(root),
        origin=api.URL,
        rules=rules,
        build="fixture",
        public=dict(notes={}, roles=[]),
    )
    (root / "observation.json").write_text(json.dumps(profile))
    cache = root / "pinned.json"
    catalog = dict(
        indexed_at="fixture",
        projects=[],
        experiments=[],
        issues=[],
        storage=[],
        publications=[],
        graph=dict(nodes=[], edges=[]),
    )
    with (
        patch("app.index.rebuild", side_effect=AssertionError),
        patch("app.discovery.Watcher", side_effect=AssertionError),
        patch("app.control.mount", side_effect=AssertionError),
    ):
        with pytest.raises(FileNotFoundError):
            api.create_app(root, cache, folder)
        cache.write_text(json.dumps(catalog))
        app = api.create_app(root, cache, folder)
    cache.write_text("invalid")
    sid = entries[0]["id"]

    async def check() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=api.URL) as c:
            assert (await c.get("/api/catalog")).json() == catalog
            assert (await c.get("/api/index")).json()["state"] == "frozen"
            result = (await c.get("/api/services?refresh=true")).json()
            assert result["states"] == {}
            assert all("url" not in row for row in result["services"])
            assert (await c.get("/api/health")).json()["mode"] == "observe"
            state = (await c.get(f"/api/services/{sid}/verify")).json()
            assert state["status"] == "unknown" and "jobs" not in state
            assert state["management"]["blocked"] and not state["management"]["actions"]
            assert (await c.get(f"/api/services/{sid}/log")).status_code == 403
            for route in ("/api/index/refresh", f"/api/control/{sid}/start", "/api/jobs"):
                assert (await c.post(route, headers={"Origin": api.URL})).status_code == 403
            assert (await c.get("/api/services", headers={"Origin": "null"})).status_code == 403

    with patch.object(monitor, "_identify", side_effect=AssertionError) as identify:
        asyncio.run(check())
        identify.assert_not_called()


def test_display_requires_independent_owner(tmp_path: Path) -> None:
    """A normal application URL and a listener are insufficient for opening a display."""
    roster = registry.load(registry.PORTAL / "templates/registry")
    rules = {s["id"]: {"mode": "display"} for s in roster["services"]}
    config = dict(
        version=1,
        process_root=str(tmp_path),
        origin=api.URL,
        rules=rules,
        build="fixture",
        public=dict(notes={}, roles=[]),
    )
    (tmp_path / "observation.json").write_text(json.dumps(config))
    with pytest.raises(ValueError, match="Display process"):
        observation.Profile(tmp_path.resolve(), roster, api.URL)


def test_missing_profile_cannot_activate_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lost observation file must never downgrade a frozen install to a writer."""
    root = tmp_path.resolve()
    (root / ".local").mkdir()
    (root / ".local/daily.json").write_text("{}")
    monkeypatch.setattr("app.index.PORTAL", root)
    with (
        patch("app.discovery.Watcher", side_effect=AssertionError),
        patch("app.control.mount", side_effect=AssertionError),
        pytest.raises(ValueError, match="Daily snapshot"),
    ):
        api.create_app(root, root / "cache.json", root / ".local/config/services")
