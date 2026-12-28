"""Black-box contract, indexing, boundary and workspace checks."""

import asyncio
import shutil
from pathlib import Path
from unittest import mock

import httpx
import pytest
import yaml

from app import api, artifacts, index, safe


@pytest.fixture
def lab(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    for variant in ["minimal", "full"]:
        shutil.copytree(
            index.PORTAL / "templates" / variant, root / "projects/demo/experiments" / variant
        )
    return root


def client(root: Path) -> httpx.AsyncClient:
    """Use the fixture catalog only, with no registered services or network."""
    app = api.create_app(root, root / "portal-cache/catalog.json", registry_dir=None)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=api.URL)


def test_mock_offline_two_runs_rebuild_and_quarantine(lab: Path) -> None:
    folder = lab / "projects/demo/experiments"
    second = folder / "full/runs/r02"
    shutil.copytree(folder / "full/runs/r01", second)
    doc = second / "run.yaml"
    doc.write_text(doc.read_text().replace("r01", "r02"))
    (folder / "bad").mkdir()
    (folder / "bad/experiment.yaml").write_text("title: [")
    with mock.patch("app.index._load_adapter") as load_adapter:
        asyncio.run(_check_rebuild(lab, folder))
        load_adapter.assert_not_called()


async def _check_rebuild(lab: Path, folder: Path) -> None:
    cache = lab / "portal-cache/catalog.json"
    async with client(lab) as browser:
        first = (await browser.get("/api/catalog")).json()
        assert len(first["experiments"]) == 2 and len(first["issues"]) == 1
        full = next(x for x in first["experiments"] if x["experiment_id"] == "DEMO-002")
        assert [r["run_id"] for r in full["runs"]] == ["r01", "r02"]
        assert all(r["metrics"] for r in full["runs"])
        assert "execution_command" not in str(first)
        assert any(edge["type"] == "compares_with" for edge in first["graph"]["edges"])
        assert [d["id"] for d in first["storage"]] == ["internal"]
        cache.unlink()
        assert (await browser.get("/api/catalog")).json()["experiments"] == first["experiments"]
        shutil.copytree(folder / "minimal", folder / "duplicate")
        index.rebuild(lab, cache)
        next_catalog = (await browser.get("/api/catalog")).json()
        assert len(next_catalog["experiments"]) == 1
        assert any("중복" in msg for msg in next_catalog["issues"])
        assert next_catalog["storage"][0]["missing"]


def test_http_boundaries_and_client_build(lab: Path) -> None:
    asyncio.run(_check_http_boundaries(lab))


async def _check_http_boundaries(lab: Path) -> None:
    async with client(lab) as browser:
        response = await browser.get("/")
        assert response.status_code == 200
        assert "script-src 'self'" in response.headers["content-security-policy"]
        assert "frame-src 'none'" in response.headers["content-security-policy"]
        assert "no-store" in response.headers["cache-control"]
        for asset in ["app.js", "app.css", "mark.svg"]:
            assert (await browser.get("/assets/" + asset)).status_code == 200
        for path in [
            "/api/artifacts/not-registered",
            "/api/artifacts/%2e%2e%2fetc%2fpasswd",
            "/assets/%2e%2e%2fmain.py",
            "/assets/.env",
            "/docs",
            "/api/run",
        ]:
            assert (await browser.get(path)).status_code == 404
        assert (await browser.post("/api/catalog")).status_code == 405
        for headers in [
            {"Host": "outside.example"},
            {"Origin": "null"},
            {"Origin": "https://unregistered.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            assert (await browser.get("/api/catalog", headers=headers)).status_code == 403


def test_invalid_symlinks_hardlinks_and_metadata(lab: Path) -> None:
    path = lab / "projects/demo/experiments/full/report.md"
    outside = lab / "not-allowed.txt"
    outside.write_text("outside")
    relative = str(path.relative_to(lab))
    old = artifacts.describe(lab, relative)
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises((OSError, ValueError)):
        artifacts.preview(lab, old)
    (lab / "shortcut").symlink_to(lab / "projects", target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        safe.read_bytes(lab, "shortcut/demo/experiments/full/report.md", 1024)
    path.unlink()
    path.hardlink_to(outside)
    (lab / "not-allowed-extra.txt").hardlink_to(outside)
    with pytest.raises(ValueError):
        safe.file_info(lab, relative)
    assert len(index.build(lab)["experiments"]) == 1
    for name in [
        "/tmp/ok.txt",
        "../a.md",
        "a/.b.txt",
        "a/../b.txt",
        "api_key.csv",
        "ssh/key.txt",
        "x/config.yaml",
        "password.txt",
        "data.env",
        "secrets.json",
        "credentials.yaml",
        "%2e%2e/safe.txt",
        "a\\b.txt",
    ]:
        assert not safe.allowed(name)


def test_large_files_truncated_and_replacements_refused(lab: Path) -> None:
    path = lab / "large.tif"
    with path.open("wb") as stream:
        stream.truncate(8 * 1024**3)
    item = artifacts.describe(lab, "large.tif")
    assert item["size"] == 8 * 1024**3 and item["preview"] == "metadata"
    with mock.patch("app.artifacts.io.open", side_effect=AssertionError), pytest.raises(ValueError):
        artifacts.preview(lab, item)
    path = lab / "rows.csv"
    path.write_text("value,name\n" + "1,a\n" * 100000)
    item = artifacts.describe(lab, "rows.csv")
    result = artifacts.preview(lab, item)
    assert result["truncated"] and len(result["rows"]) == 151
    path.write_text("replaced")
    with pytest.raises(ValueError):
        artifacts.preview(lab, item)


def test_inert_preview_and_sensitive_metadata(lab: Path) -> None:
    folder = lab / "projects/demo/experiments/full"
    config = folder / "runs/r01/config.yaml"
    config.write_text("section:\n  api_key: hide-this\n  radius: 4\n")
    file = folder / "experiment.yaml"
    data = yaml.safe_load(file.read_text())
    data.update(
        viewer="https://outside.invalid", password="hide-this", key="forged", path="outside"
    )
    data["artifacts"][0].update(id="forged", preview="image")
    file.write_text(yaml.safe_dump(data))
    result = index.build(lab)
    assert not any(word in str(result) for word in ("hide-this", "outside.invalid", "forged"))
    assert "radius" in str(result)
    for name, content in [
        ("index.html", "<script>window.close()</script>"),
        ("notes.md", "<img onerror='evil()'>"),
        ("text.json", '{"api_key":"hide-this"}'),
        ("rows.csv", "password,ok\nhide-this,2\n"),
    ]:
        (lab / name).write_text(content)
        item = artifacts.describe(lab, name)
        assert item["preview"] in {"text", "csv"}
        assert "hide-this" not in str(artifacts.preview(lab, item))
    (lab / "bad.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" onload="bad()"><script>bad()</script><image href="https://outside.invalid"/><path style="fill:url(https://outside.invalid)"/></svg>'
    )
    body, mime = artifacts.preview(lab, artifacts.describe(lab, "bad.svg"))
    assert mime == "image/svg+xml" and b"outside" not in body and b"bad" not in body


def test_no_external_traversal(lab: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    real = os.open

    def trace(name, *args, **kwargs):
        assert "Volumes" not in str(name)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", trace)
    assert len(index.build(lab)["storage"]) == 1
