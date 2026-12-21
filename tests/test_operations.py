"""Operational controls stay tied to one private installation and generation."""

import asyncio
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI

from app import artifacts, control, operations


@pytest.mark.parametrize("jobs", [1, None, -1, False, "0"])
def test_work_barrier(jobs: object) -> None:
    entry = dict(owned=True, generation="g1", status="running", actions=["stop", "restart"])
    assert operations.confirmed_actions(entry) == []
    assert operations.confirmed_actions(dict(entry, jobs=jobs)) == []
    assert operations.confirmed_actions(dict(entry, jobs=0)) == entry["actions"]
    assert operations.confirmed_actions(dict(entry, jobs=0, owned=False)) == []


def test_original_revision(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    path = root / "out.md"
    path.write_text("paper")
    a = artifacts.describe(root, path.name)
    pins = {
        a["id"]: {"path": path.name, "revision": a["id"], "sha256": artifacts.fingerprint(root, a)}
    }
    assert operations.verified_source(root, pins, a) == (root, a)
    path.write_text("other")
    with pytest.raises(ValueError):
        operations.verified_source(root, pins, a)


def test_registered_control(tmp_path: Path) -> None:
    local = tmp_path.resolve()
    desc = dict(
        id="demo", type="web", observation="process", capabilities=[], host="127.0.0.1", port=19992
    )
    specs = {"demo": dict(port=19992, entry="live/example.py", files={})}
    live = operations.Operations(local, local, {"services": [desc]}, specs)
    app = FastAPI()
    live.mount(app)
    assert live.permits("POST", "/api/control/demo/start")
    assert not live.permits("POST", "/api/control/other/start")
    calls = []

    def fake(sid, action, generation=""):
        calls.append(action)
        return dict(generation="idle", status="stopped", actions=["start"])

    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=control.ORIGIN
        ) as client:
            headers = {
                "origin": control.ORIGIN,
                "sec-fetch-site": "same-origin",
                "x-portal-consent": "local",
            }
            auth = "/api/control/authorize"
            url = "/api/control/demo/"
            assert (await client.post(auth)).status_code == 403
            assert (await client.post(url + "start", headers=headers)).status_code == 403
            with patch("app.operations._consent", return_value=True):
                approved = await client.post(auth, headers=headers)
            headers["X-Portal-Control"] = approved.json()["capability"]
            headers["X-Portal-Generation"] = "other"
            assert (await client.post(url + "start", headers=headers)).status_code == 409
            headers["X-Portal-Generation"] = "idle"
            assert (await client.post(url + "restart", headers=headers)).status_code == 409
            assert (await client.post(url + "start", headers=headers, json={})).status_code == 403
            await live.startup()
            assert "start" not in calls
            assert (await client.post(url + "enable", headers=headers)).is_success
            await live.startup()
            assert calls.count("start") == 1
            specs["demo"]["entry"] = "live/other.py"
            assert not live.enabled("demo")
            await live.startup()
            assert calls.count("start") == 1
            assert (await client.post(url + "disable", headers=headers)).is_success

    with (
        patch.object(live, "_invoke", side_effect=fake),
        patch("app.monitor._listener", return_value=None),
    ):
        asyncio.run(check())
